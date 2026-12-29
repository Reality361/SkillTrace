import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from importlib.util import find_spec
from pathlib import Path

from skilltrace import Redactor, Trace
from skilltrace.adapters import import_skillflow_checkpoint, import_skillrouter, run_skillcontract
from skilltrace.analysis import attach_result, load_run, record_usage, transfer
from skilltrace.otel import otlp_payload
from skilltrace.report import h, render, write_report
from skilltrace.storage import encode_event

ROOT = Path(__file__).resolve().parents[1]


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Path(self.temp.name) / "測試 [trace files]"

    def run_cli(self, *args):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, (str(ROOT / "src"), os.getenv("PYTHONPATH")))))
        return subprocess.run([sys.executable, "-B", "-m", "skilltrace", "--store", str(self.store), *map(str, args)],
                              text=True, capture_output=True, env=env)

    def test_nested_spans_and_durations(self):
        with Trace(self.store) as trace, trace.span("parent") as parent:
            with trace.span("child") as child:
                trace.event("tool.called", {"tool": "read"})
        run = load_run(trace.path)
        self.assertEqual(run.status, "ok")
        self.assertEqual(run.spans[child].parent, parent)
        self.assertGreaterEqual(run.spans[parent].end["attributes"]["duration_ns"],
                                run.spans[child].end["attributes"]["duration_ns"])
        self.assertEqual(run.summary()["counts"]["tool.called"], 1)

    def test_async_parallel_ancestry_and_trace_isolation(self):
        async def invoke(trace):
            async with trace:
                @trace.instrument("worker")
                async def work():
                    await asyncio.sleep(0)
                    trace.event("tool.called")
                with trace.span("parent") as parent:
                    await asyncio.gather(work(), work())
            return parent

        async def main(a, b):
            return await asyncio.gather(invoke(a), invoke(b))

        a, b = Trace(self.store), Trace(self.store)
        parents = asyncio.run(main(a, b))
        for trace, parent in zip((a, b), parents):
            run = load_run(trace.path)
            self.assertFalse(run.diagnostics)
            self.assertEqual({e["parent_span_id"] for e in run.events if e["event_type"] == "tool.called"}, {parent})
            self.assertEqual(sum(span.parent == parent for span in run.spans.values()), 2)

    def test_threads_use_independent_root_spans(self):
        barrier = threading.Barrier(2, timeout=5)
        problems = []
        with Trace(self.store) as trace:
            def work():
                try:
                    with trace.span("worker"):
                        barrier.wait()
                        trace.event("tool.called")
                except Exception as error:
                    problems.append(error)
            threads = [threading.Thread(target=work) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(problems, [])
        run = load_run(trace.path)
        self.assertEqual(run.status, "ok")
        self.assertEqual(len(run.spans), 2)
        self.assertTrue(all(span.parent is None for span in run.spans.values()))

    def test_exception_and_secret_defaults(self):
        trace = Trace(self.store)
        with self.assertRaises(ValueError), trace, trace.span("fails"):
            trace.event("model.invoked", {"prompt": "secret input", "response": "private output",
                        "nested": {"access_token": "very private", "model": "openai/example"},
                        "name": "logs/private.txt", "url": "https://host.invalid/token"})
            raise ValueError("password=hiddenpass")
        raw = trace.path.read_text()
        for forbidden in ("hiddenpass", "secret input", "private output", "very private", "private.txt", "host.invalid"):
            self.assertNotIn(forbidden, raw)
        run = load_run(trace.path)
        self.assertEqual(run.status, "error")
        self.assertTrue(any(e["attributes"].get("error_type") == "ValueError" for e in run.events))
        self.assertEqual(run.events[2]["attributes"]["nested"]["model"], "openai/example")

    def test_opt_in_sanitizes_content_and_configured_patterns(self):
        policy = Redactor(capture_content=True, text_patterns=(r"ticket-123",),
                          redact_fields=frozenset({"nickname"}))
        with Trace(self.store, redactor=policy) as trace:
            trace.event("test.content", {"message": "Hello ticket-123 Bearer ABCDEF",
                        "nickname": "person", "env": {"PATH": "private"}, "nested": {"password": "pw"}})
        raw = trace.path.read_text()
        self.assertIn("Hello", raw)
        for forbidden in ("ticket-123", "ABCDEF", "person", "private", '"pw"'):
            self.assertNotIn(forbidden, raw)

    def test_interrupted_trace_and_invalid_jsonl(self):
        with Trace(self.store) as trace, trace.span("work"):
            trace.event("test.work")
        lines = trace.path.read_bytes().splitlines(keepends=True)
        trace.path.write_bytes(b"".join([lines[0], lines[1], b"{broken", b"\n"]))
        run = load_run(trace.path)
        self.assertEqual(run.status, "incomplete")
        self.assertEqual(len(run.events), 2)
        self.assertIn(3, [item["line"] for item in run.diagnostics])
        self.assertEqual(self.run_cli("validate", trace.path).returncode, 1)

    def test_missing_parent_and_recoverable_duplicate(self):
        with Trace(self.store) as trace, trace.span("child"):
            pass
        lines = trace.path.read_bytes().splitlines(keepends=True)
        trace.path.write_bytes(b"".join([lines[0], lines[1], lines[1], *lines[2:]]))
        duplicate = load_run(trace.path)
        self.assertFalse(duplicate.fatal)
        self.assertEqual(len(duplicate.events), 4)
        self.assertIn("Duplicate event", str(duplicate.diagnostics))
        events = duplicate.events
        for event in events[1:3]:
            event["parent_span_id"] = "missing"
        trace.path.write_bytes(b"".join(map(encode_event, events)))
        broken = load_run(trace.path)
        self.assertEqual(broken.status, "invalid")
        self.assertIn("Missing parent span", str(broken.diagnostics))

    def test_transfers_keep_integrity_failure(self):
        with Trace(self.store) as trace:
            trace.event("test.work")
        lines = trace.path.read_bytes().splitlines(keepends=True)
        trace.path.write_bytes(b"".join([lines[0], b"bad\n", *lines[1:]]))
        target = self.store / "recovered.jsonl"
        transfer(load_run(trace.path), target, imported=True)
        run = load_run(target)
        self.assertEqual(run.status, "invalid")
        self.assertIn("Source trace had unresolved integrity issues", str(run.diagnostics))

    def test_resource_conflicts_unknown_and_per_currency_totals(self):
        with Trace(self.store) as trace:
            record_usage(trace, "a", source="provider_reported", input_tokens=10, cost=0.1, currency="USD")
            with trace.span("repeat"):
                record_usage(trace, "a", source="provider_reported", input_tokens=10, cost=0.1, currency="USD")
            record_usage(trace, "b", source="measured", input_tokens=0, cost=0.2, currency="EUR")
            record_usage(trace, "c", source="measured", input_tokens=100)
            record_usage(trace, "c", source="measured", input_tokens=200)
            record_usage(trace, "d", source="unavailable", cost=None, output_tokens=None)
            with self.assertRaises(ValueError):
                record_usage(trace, "bad", source="estimated", cost=0.01, currency="USD")
        usage = load_run(trace.path).summary()["resources"]
        self.assertEqual(usage["input_tokens"], 10)
        self.assertIsNone(usage["output_tokens"])
        self.assertEqual(usage["cost"], {"USD": "0.1", "EUR": "0.2"})
        self.assertEqual(usage["conflicting_operations"], 1)

    def test_html_escape_and_artifact_no_overwrite(self):
        self.assertEqual(h('<script src="x">'), "&lt;script src=&quot;x&quot;&gt;")
        with Trace(self.store, name="<svg onload=alert(1)>", redactor=Redactor(capture_content=True)) as trace:
            trace.event("artifact.created", {"reference": "<script>alert(1)</script>"})
        run = load_run(trace.path)
        page = render(run)
        self.assertNotIn("<script>", page)
        self.assertNotIn("<svg", page)
        self.assertIn("default-src 'none'", page)
        path = self.store / "report.html"
        write_report(run, path)
        with self.assertRaises(FileExistsError):
            write_report(run, path)

    def test_otel_mapping_and_evaluation_link(self):
        with Trace(self.store, run_id="12345678123456781234567812345678") as trace:
            with trace.span("answer", kind="model", attributes={"model": "local-demo", "provider": "ollama",
                                                               "operation": "chat"}) as sid:
                record_usage(trace, "request", source="provider_reported", input_tokens=4, output_tokens=0)
            attach_result(trace, {"schema_version": "1.0", "run_id": trace.run_id, "case_id": "case-1",
                                  "condition_id": "condition-1", "status": "passed", "metrics": {},
                                  "artifacts": [], "trace_path": str(trace.path)})
        run = load_run(trace.path)
        spans = otlp_payload(run)["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(spans[1]["traceId"], trace.run_id)
        self.assertEqual(spans[1]["spanId"], sid)
        self.assertEqual(spans[1]["parentSpanId"], spans[0]["spanId"])
        self.assertEqual(spans[1]["name"], "chat local-demo")
        tags = {item["key"]: item["value"] for item in spans[1]["attributes"]}
        self.assertEqual(tags["gen_ai.usage.input_tokens"], {"intValue": "4"})
        self.assertEqual(run.summary()["events_by_type"]["evaluation.attached"], 1)

    def test_cli_demo_export_import_compare_and_wrapper(self):
        result = self.run_cli("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        demo = json.loads(result.stdout)
        good = Path(demo["success_trace"])
        bad = Path(demo["failed_trace"])
        self.assertEqual(load_run(good).status, "ok")
        self.assertEqual(load_run(bad).status, "error")
        self.assertTrue(Path(demo["success_report"]).exists())
        target = self.store / "portable.jsonl"
        self.assertEqual(self.run_cli("export", good, "--output", target).returncode, 0)
        imported = self.store / "imported.jsonl"
        self.assertEqual(self.run_cli("import", target, "--output", imported).returncode, 0)
        self.assertEqual(load_run(imported).events[0]["origin"], "imported")
        compare = self.run_cli("compare", good, bad)
        self.assertEqual(json.loads(compare.stdout)["b"]["status"], "error")
        wrapped = self.run_cli("run", "--", sys.executable, "-c", "import sys; sys.exit(7)")
        self.assertEqual(wrapped.returncode, 7, wrapped.stderr)
        self.assertTrue(any(load_run(path).summary()["events_by_type"].get("process.exited")
                            for path in self.store.glob("*.jsonl")))

    def test_projection_does_not_invent_execution(self):
        with Trace(self.store) as trace:
            import_skillrouter(trace, {"budget": 2500, "used_tokens": 2050,
                                      "selected": ["database-migration"], "method": "bm25"})
            import_skillflow_checkpoint(trace, {"workflow": "handoff", "steps": {
                "verify": {"status": "pending", "attempts": [], "private_output": "private"}}})
        run = load_run(trace.path)
        self.assertEqual(run.summary()["events_by_type"]["skill.selected"], 1)
        self.assertNotIn("skill.executed", run.summary()["events_by_type"])
        self.assertIsNone(run.summary()["resources"]["input_tokens"])

    @unittest.skipUnless(find_spec("skillcontract"), "Optional SkillContract source is unavailable")
    def test_real_skillcontract_call(self):
        from skillcontract import CheckResult, Contract

        with Trace(self.store) as trace:
            report = run_skillcontract(trace, Contract(skill="migration", postconditions=("completed",)), {},
                                      checks={"completed": lambda state: CheckResult(state["done"])},
                                      execute=lambda state: state.update(done=True))
        self.assertEqual(report.status, "passed")
        run = load_run(trace.path)
        self.assertEqual(run.status, "ok")
        self.assertEqual(run.summary()["events_by_type"]["contract.checked"], 1)
        self.assertEqual(run.summary()["events_by_type"]["skill.executed"], 1)
