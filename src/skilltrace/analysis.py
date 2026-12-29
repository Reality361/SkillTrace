"""Reconstruct independent runs, diagnose gaps, and aggregate usage."""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from math import isfinite
from uuid import uuid4

from .privacy import Redactor
from .storage import encode_event, nonnegative, read_records, valid_id, write_new

METRICS = ("input_tokens", "output_tokens", "cached_tokens", "cost")
SOURCES = ("provider_reported", "measured", "estimated", "unavailable")


@dataclass
class Span:
    parent: str | None
    start: dict | None = None
    end: dict | None = None


@dataclass
class Run:
    run_id: str
    events: list = field(default_factory=list)
    spans: dict = field(default_factory=dict)
    diagnostics: list = field(default_factory=list)
    start: dict | None = None
    end: dict | None = None
    fatal: bool = False

    def issue(self, line, message, fatal=True):
        self.diagnostics.append({"line": line, "message": message})
        self.fatal |= fatal

    @property
    def status(self):
        if not self.start or not self.end or any(not span.start or not span.end for span in self.spans.values()):
            return "incomplete"
        if self.fatal:
            return "invalid"
        return self.end["attributes"]["status"]

    def add(self, line, event):
        kind = event["event_type"]
        sid = event["span_id"]
        parent = event["parent_span_id"]
        if self.end is not None:
            self.issue(line, "Event appears after the run finished")
        if self.start is None and kind != "run.started":
            self.issue(line, "Event appears before the run started")
        self.events.append(event)
        if kind == "trace.integrity_issue":
            self.issue(line, "Source trace had unresolved integrity issues")
        if kind in ("run.started", "run.finished"):
            attr = "start" if kind == "run.started" else "end"
            if getattr(self, attr):
                self.issue(line, f"Repeated {kind} lifecycle boundary")
            else:
                setattr(self, attr, event)
        if sid is None:
            if parent is not None:
                self.issue(line, "Unscoped event has a parent")
            return
        span = self.spans.setdefault(sid, Span(parent))
        if parent != span.parent:
            self.issue(line, f"Inconsistent parent for span {sid}")
        if kind == "span.started":
            if span.start or span.end:
                self.issue(line, f"Unexpected start boundary for span {sid}")
            if parent is not None and (parent not in self.spans or not self.spans[parent].start or self.spans[parent].end):
                self.issue(line, f"Parent {parent} is missing or not active at span start")
            span.start = span.start or event
        elif kind == "span.finished":
            if not span.start or span.end:
                self.issue(line, f"Unexpected finish boundary for span {sid}")
            span.end = span.end or event
        elif not span.start or span.end:
            self.issue(line, f"Event is outside the lifecycle of span {sid}")

    def finish(self):
        if not self.start:
            self.issue(None, "Missing run start")
        if not self.end:
            self.issue(None, "Missing run finish")
        for sid, span in self.spans.items():
            if not span.start:
                self.issue(None, f"Missing start for span {sid}")
            if not span.end:
                self.issue(None, f"Missing finish for span {sid}")
            if span.parent is not None and span.parent not in self.spans:
                self.issue(None, f"Missing parent span {span.parent}")
            if span.parent in self.spans and span.end:
                parent_end = self.spans[span.parent].end
                if parent_end and parent_end.get("offset_ns", float("inf")) < span.end.get("offset_ns", 0):
                    self.issue(None, f"Child span {sid} outlasted its parent")
            check_duration(self, sid, span.start, span.end)
        check_duration(self, self.run_id, self.start, self.end)

    def summary(self):
        counts = Counter(event["event_type"] for event in self.events)
        return {
            "run_id": self.run_id, "status": self.status, "events": len(self.events),
            "spans": len(self.spans), "duration_ns": self.end["attributes"]["duration_ns"] if self.end else None,
            "counts": {key: counts[key] for key in ("tool.called", "artifact.created", "file.observed",
                       "retry.scheduled", "human.approved", "human.rejected", "error.recorded")},
            "events_by_type": dict(counts), "resources": aggregate(self.events),
            "diagnostics": self.diagnostics,
        }


def check_duration(run, label, start, end):
    if start and end and "offset_ns" in start and "offset_ns" in end:
        if end["offset_ns"] - start["offset_ns"] != end["attributes"]["duration_ns"]:
            run.issue(None, f"Inconsistent monotonic duration for {label}")


def load_run(path):
    run = None
    events = {}
    pending = []
    for line, event, problem in read_records(path):
        if problem:
            pending.append((line, problem, True))
        if event is None:
            continue
        if run is None:
            run = Run(event["run_id"])
        if event["run_id"] != run.run_id:
            pending.append((line, "Rejected event from another run", True))
            continue
        eid = event["event_id"]
        if eid in events:
            identical = events[eid] == event
            pending.append((line, "Duplicate event" if identical else "Conflicting duplicate event", not identical))
            continue
        events[eid] = event
        run.add(line, event)
    if run is None:
        run = Run("unknown")
    for line, reason, fatal in pending:
        run.issue(line, reason, fatal)
    run.finish()
    return run


def usage_fields(attrs):
    source = attrs.get("source")
    identity = attrs.get("usage_id")
    if source not in SOURCES or not valid_id(identity):
        return None
    values = {}
    for key in METRICS:
        value = attrs.get(key)
        if value is None:
            continue
        if source == "unavailable":
            return None
        if key != "cost":
            if not nonnegative(value):
                return None
        else:
            currency = attrs.get("currency")
            if type(value) not in (float, int) or not (0 <= value <= 1e18 and isfinite(value)):
                return None
            if not isinstance(currency, str) or len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper():
                return None
            if source == "estimated":
                for detail in ("pricing_source", "pricing_effective_date", "calculation_method"):
                    if not isinstance(attrs.get(detail), str) or attrs[detail] in ("", "[redacted]"):
                        return None
        values[key] = Decimal(str(value)) if key == "cost" else value
    return identity, source, attrs.get("currency"), values


def aggregate(events):
    """Count each operation once. Conflicting snapshots are excluded."""
    accepted = {}
    conflict = set()
    rejected = 0
    for event in events:
        if event["event_type"] != "resource.measured":
            continue
        fields = usage_fields(event["attributes"])
        if fields is None:
            rejected += 1
            continue
        identity, *snapshot = fields
        if identity in accepted and accepted[identity] != snapshot:
            conflict.add(identity)
        accepted.setdefault(identity, snapshot)

    totals = {key: None for key in METRICS if key != "cost"}
    costs = {}
    by_source = {}
    coverage = {key: 0 for key in METRICS}
    for identity, (source, currency, values) in accepted.items():
        if identity in conflict:
            continue
        breakdown = by_source.setdefault(source, {})
        for key, value in values.items():
            coverage[key] += 1
            if key == "cost":
                costs[currency] = costs.get(currency, Decimal(0)) + value
                label = f"cost_{currency}"
            else:
                totals[key] = (totals[key] or 0) + value
                label = key
            breakdown[label] = breakdown.get(label, 0) + value
    for breakdown in by_source.values():
        breakdown.update({k: str(v) for k, v in breakdown.items() if isinstance(v, Decimal)})
    return {**totals, "cost": {k: str(v) for k, v in costs.items()} or None,
            "operations": len(accepted) - len(conflict), "coverage": coverage, "by_source": by_source,
            "conflicting_operations": len(conflict), "rejected_usage_events": rejected}


def record_usage(trace, usage_id, *, source, **metrics):
    attrs = dict(metrics, usage_id=usage_id, source=source)
    if usage_fields(attrs) is None:
        raise ValueError("Invalid usage snapshot, cost metadata, or usage ID")
    clean = trace.redactor.attributes(attrs)
    if usage_fields(clean) is None:
        raise ValueError("Usage metadata was filtered. Use non-sensitive identifiers")
    return trace.event("resource.measured", attrs, origin="estimated" if source == "estimated" else "observed")


def attach_result(trace, result):
    """Record the correlation identifiers of a supplied evaluation result."""
    if (not isinstance(result, dict) or result.get("schema_version") != "1.0"
            or result.get("run_id") != trace.run_id
            or not valid_id(result.get("case_id")) or not valid_id(result.get("condition_id"))
            or result.get("status") not in ("passed", "failed", "error", "blocked", "skipped")
            or not isinstance(result.get("metrics"), dict) or not isinstance(result.get("artifacts"), list)
            or not all(isinstance(item, str) for item in result["artifacts"])
            or not isinstance(result.get("trace_path"), str) or not result["trace_path"]):
        raise ValueError("Invalid run result or mismatched run_id")
    trace.event("evaluation.attached", {
        "case_id": result["case_id"], "condition_id": result["condition_id"], "status": result["status"],
        "artifact_count": len(result["artifacts"]),
    }, origin="imported")


def safe_event(event, *, imported=False, redactor=None):
    policy = redactor or Redactor()
    attrs = policy.attributes(event["attributes"])
    if event["event_type"] in ("run.finished", "span.finished"):
        attrs.update(status=event["attributes"]["status"], duration_ns=event["attributes"]["duration_ns"])
    origin = "imported" if imported and event["origin"] == "observed" else event["origin"]
    return dict(event, origin=origin, attributes=attrs)


def transfer(run, target, *, imported=False):
    if not run.events:
        raise ValueError("No recoverable records to transfer")
    def records():
        marked = any(event["event_type"] == "trace.integrity_issue" for event in run.events)
        for event in run.events:
            if run.fatal and not marked and event["event_type"] == "run.finished":
                marker = dict(event, event_id=uuid4().hex, origin="imported",
                              event_type="trace.integrity_issue", attributes={})
                yield encode_event(marker)
                marked = True
            yield encode_event(safe_event(event, imported=imported))

    write_new(target, records())
