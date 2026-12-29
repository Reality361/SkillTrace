"""Exercise real local instrumented tasks using synthetic inputs."""

import asyncio
import json
from pathlib import Path

from .analysis import load_run, record_usage
from .report import write_report
from .sdk import Trace
from .storage import write_new


async def workflow(trace):
    @trace.instrument("check-records", kind="skill")
    async def check_records():
        trace.event("skill.loaded", {"skill": "check-records"})
        rows = json.loads('[{"valid": true}, {"valid": true}]')
        await asyncio.sleep(0.008)
        trace.event("contract.checked", {"status": "passed", "valid": all(row["valid"] for row in rows)})
        return len(rows)

    @trace.instrument("prepare-context", kind="context")
    async def prepare_context():
        await asyncio.sleep(0.004)
        trace.event("context.prepared", {"record_count": 2})
        record_usage(trace, "demo-model", source="unavailable", input_tokens=None, cost=None)

    with trace.span("example-workflow", kind="workflow"):
        trace.event("workflow.started", {"workflow_id": "example-workflow"})
        trace.event("skill.selected", {"skill": "check-records"})
        count, _ = await asyncio.gather(check_records(), prepare_context())
        with trace.span("format-result", kind="tool"):
            trace.event("tool.called", {"tool": "json.dumps"})
            encoded = json.dumps({"records": count}).encode("ascii")
        filename = f"{trace.run_id}-record-summary.json"
        write_new(trace.path.parent / filename, [encoded])
        trace.event("artifact.created", {"reference": filename, "bytes": len(encoded)})
        trace.event("workflow.finished", {"workflow_id": "example-workflow", "status": "ok"})


def run_demo(directory):
    directory = Path(directory)
    success = Trace(directory, name="fixture-workflow", attributes={"fixture": True})
    with success:
        asyncio.run(workflow(success))
    failure = Trace(directory, name="fixture-failure", attributes={"fixture": True})
    try:
        with failure, failure.span("validate-fixture", kind="skill"):
            failure.event("contract.checked", {"status": "failed"})
            raise ValueError("Synthetic validation failure")
    except ValueError:
        pass
    report = directory / f"{success.run_id}.html"
    failure_report = directory / f"{failure.run_id}.html"
    write_report(load_run(success.path), report)
    write_report(load_run(failure.path), failure_report)
    return {"success_trace": str(success.path), "failed_trace": str(failure.path),
            "success_report": str(report), "failed_report": str(failure_report)}
