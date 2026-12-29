"""Explicit offline OTLP/HTTP JSON export."""

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

from . import __version__
from .analysis import safe_event
from .storage import write_new

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
GEN_AI = {
    "operation": "gen_ai.operation.name", "provider": "gen_ai.provider.name",
    "model": "gen_ai.request.model", "input_tokens": "gen_ai.usage.input_tokens",
    "output_tokens": "gen_ai.usage.output_tokens",
}
STATUS_CODE = {"ok": 1, "error": 2, "cancelled": 0, "blocked": 0}


def identifier(value, size, namespace):
    if re.fullmatch(f"[0-9a-f]{{{size}}}", value) and int(value, 16):
        return value
    return uuid5(NAMESPACE_URL, f"skilltrace:{namespace}:{value}").hex[:size]


def epoch_ns(event):
    value = datetime.fromisoformat(event["timestamp"][:-1] + "+00:00") - EPOCH
    return (value.days * 86_400 + value.seconds) * 1_000_000_000 + value.microseconds * 1_000


def attributes(values):
    entries = []
    for key, value in values.items():
        if isinstance(value, str):
            encoded = {"stringValue": value}
        elif type(value) is bool:
            encoded = {"boolValue": value}
        elif type(value) is int and -(2**63) <= value < 2**63:
            encoded = {"intValue": str(value)}
        elif type(value) is float:
            encoded = {"doubleValue": value}
        else:
            continue
        entries.append({"key": key, "value": encoded})
    return entries


def otlp_payload(run):
    if run.status in ("invalid", "incomplete"):
        raise ValueError("OTLP export requires a complete trace with valid lifecycle data")
    trace_id = identifier(run.run_id, 32, "trace")
    root_id = identifier(f"run:{run.run_id}", 16, "root")
    span_ids = {sid: identifier(sid, 16, run.run_id) for sid in run.spans}
    if root_id in span_ids.values() or len(span_ids) != len(set(span_ids.values())):
        raise ValueError("OTLP identifier collision")
    observed = defaultdict(list)
    for event in run.events:
        if event["event_type"] not in ("run.started", "run.finished", "span.started", "span.finished"):
            observed[event["span_id"]].append(safe_event(event))

    base = epoch_ns(run.start)
    origin = run.start.get("offset_ns", 0)

    def start_time(event):
        if "offset_ns" in event:
            return base + event["offset_ns"] - origin
        return epoch_ns(event)

    def span_data(sid, parent, start, end):
        attrs = safe_event(start)["attributes"]
        name = attrs.get("name", "run" if sid is None else "span")
        model_span = attrs.get("kind") == "model"
        status = end["attributes"]["status"]
        started = start_time(start)
        finished = started + end["attributes"]["duration_ns"]
        if not 0 <= started <= finished < 2**64:
            raise ValueError("Span timestamps exceed the OTLP timestamp range")
        tags = {"skilltrace.run_id": run.run_id, "skilltrace.start_origin": start["origin"],
                "skilltrace.status": status, "skilltrace.span_id": sid}
        tags.update({f"skilltrace.{key}": value for key, value in attrs.items() if key != "name"})
        if model_span:
            tags.update({GEN_AI[key]: value for key, value in attrs.items()
                         if key in ("operation", "provider", "model") and value != "[redacted]"})
            if attrs.get("operation") and attrs.get("model") and "[redacted]" not in (attrs["operation"], attrs["model"]):
                name = f"{attrs['operation']} {attrs['model']}"
        events = []
        usage = [event["attributes"] for event in observed[sid] if event["event_type"] == "resource.measured"]
        if model_span and usage and usage[0].get("source") in ("provider_reported", "measured") and all(item == usage[0] for item in usage):
            for key in ("input_tokens", "output_tokens"):
                if type(usage[0].get(key)) is int and usage[0][key] >= 0:
                    tags[GEN_AI[key]] = usage[0][key]
        for event in observed[sid]:
            event_tags = {f"skilltrace.{k}": v for k, v in event["attributes"].items()}
            event_tags.update({"skilltrace.event_id": event["event_id"], "skilltrace.origin": event["origin"]})
            when = start_time(event)
            if not 0 <= when < 2**64:
                raise ValueError("Event timestamps exceed the OTLP timestamp range")
            events.append({"name": event["event_type"], "timeUnixNano": str(when),
                           "attributes": attributes(event_tags)})
        item = {"traceId": trace_id, "spanId": span_ids[sid] if sid is not None else root_id,
                "name": name, "kind": 3 if model_span else 1, "startTimeUnixNano": str(started),
                "endTimeUnixNano": str(finished), "status": {"code": STATUS_CODE[status]},
                "attributes": attributes(tags), "events": events}
        if sid is not None:
            item["parentSpanId"] = span_ids[parent] if parent is not None else root_id
        return item

    spans = [span_data(None, None, run.start, run.end)]
    spans.extend(span_data(sid, span.parent, span.start, span.end) for sid, span in run.spans.items())
    return {"resourceSpans": [{"resource": {"attributes": attributes({"service.name": "skilltrace"})},
            "scopeSpans": [{"scope": {"name": "skilltrace", "version": __version__}, "spans": spans}]}]}


def export_otlp(run, target):
    data = json.dumps(otlp_payload(run), indent=2, ensure_ascii=True, allow_nan=False) + "\n"
    write_new(target, [data.encode("ascii")])
