"""Schema validation and bounded JSONL I/O."""

import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.~-]{0,127}\Z")
KIND = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+\Z")
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z\Z")
ORIGINS = ("observed", "imported", "estimated", "inferred")
STATUSES = ("ok", "error", "cancelled", "blocked")
LIFECYCLE = ("run.started", "run.finished", "span.started", "span.finished")
FIELDS = {"schema_version", "event_id", "run_id", "timestamp", "event_type",
          "span_id", "parent_span_id", "attributes", "origin"}
LIMIT = 1_048_576


def valid_id(value):
    return isinstance(value, str) and bool(ID.fullmatch(value))


def nonnegative(value):
    return type(value) is int and value >= 0


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def validate_event(event):
    if not isinstance(event, dict) or not FIELDS <= event.keys() or event.keys() - FIELDS - {"offset_ns"}:
        raise ValueError("Incorrect event fields")
    if event["schema_version"] != "1.0":
        raise ValueError("Unsupported schema version")
    for key in ("event_id", "run_id", "span_id", "parent_span_id"):
        if key in ("span_id", "parent_span_id") and event[key] is None:
            continue
        if not valid_id(event[key]):
            raise ValueError(f"Invalid {key}")
    timestamp = event["timestamp"]
    if not isinstance(timestamp, str) or not UTC.fullmatch(timestamp):
        raise ValueError("Expected UTC RFC 3339 timestamp")
    datetime.fromisoformat(timestamp[:-1] + "+00:00")
    kind = event["event_type"]
    if not isinstance(kind, str) or len(kind) > 100 or not KIND.fullmatch(kind):
        raise ValueError("Invalid event type")
    if event["origin"] not in ORIGINS:
        raise ValueError("Invalid event origin")
    if "offset_ns" in event and not nonnegative(event["offset_ns"]):
        raise ValueError("Invalid monotonic offset")
    attrs = event["attributes"]
    if not isinstance(attrs, dict):
        raise ValueError("Attributes must be a JSON object")
    if kind in LIFECYCLE[:2] and (event["span_id"] is not None or event["parent_span_id"] is not None):
        raise ValueError("Run boundaries cannot reference spans")
    if kind in LIFECYCLE[2:] and event["span_id"] is None:
        raise ValueError("Span boundary requires a span ID")
    if kind in ("run.finished", "span.finished"):
        if attrs.get("status") not in STATUSES or not nonnegative(attrs.get("duration_ns")):
            raise ValueError("Invalid terminal status or duration")
    return event


def strict_json(data):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON property")
            result[key] = value
        return result

    def finite_number(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Non-finite JSON number")
        return number

    return json.loads(data, object_pairs_hook=unique_pairs, parse_float=finite_number,
                      parse_constant=finite_number)


def encode_event(event):
    validate_event(event)
    data = json.dumps(event, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    if len(data) > LIMIT:
        raise ValueError("Event exceeds the JSONL record limit")
    return data


def open_new(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    return os.fdopen(os.open(path, flags, 0o600), "wb")


def read_records(path):
    """Yield line numbers, events, and content-free diagnostic messages."""
    with Path(path).open("rb") as stream:
        number = 0
        while raw := stream.readline(LIMIT + 1):
            number += 1
            if len(raw) > LIMIT:
                while raw and not raw.endswith(b"\n"):
                    raw = stream.readline(LIMIT + 1)
                yield number, None, "Record exceeds the JSONL size limit"
                continue
            try:
                event = validate_event(strict_json(raw.decode("utf-8")))
            except (ValueError, TypeError, RecursionError, OverflowError):
                yield number, None, "Invalid UTF-8, JSON, or event envelope"
                continue
            warning = None if raw.endswith(b"\n") else "Final record is missing its newline"
            yield number, event, warning


def write_new(path, chunks):
    """Publish a complete artifact without replacing an existing destination."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("wb", dir=path.parent, prefix=".skilltrace-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            for chunk in chunks:
                stream.write(chunk)
            stream.close()
            os.link(temp, path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)
