"""Render a self-contained report from a reconstructed run."""

import json
from html import escape

from .analysis import safe_event
from .storage import write_new

STYLE = """
:root{color-scheme:light dark;--bg:#f7f7ef;--panel:#fffef8;--ink:#16342a;--muted:#4d6258;--line:#d8e2d8;--bar:#24664e}
@media(prefers-color-scheme:dark){:root{--bg:#14201b;--panel:#1c2d25;--ink:#e4f1e7;--muted:#a9c5b3;--line:#456256;--bar:#7cc5a1}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{margin:auto;max-width:1150px;padding:36px 20px 60px}h1{font-size:2rem;margin:0 0 8px}h2{font-size:1.2rem;margin:0 0 12px}
small,p{color:var(--muted)}section{padding:18px;margin:16px 0;background:var(--panel);border:1px solid var(--line);border-radius:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px;margin:18px 0}
.cards div{padding:12px;background:var(--panel);border:1px solid var(--line);border-radius:12px}.cards strong{display:block;font-size:1.4rem}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
td code,pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer}.track{position:relative;height:1.2rem;min-width:110px;background:var(--bg)}
.bar{display:block;position:absolute;top:4px;height:10px;background:var(--bar);border-radius:4px}.badge{display:inline-block;border:1px solid var(--line);border-radius:20px;padding:2px 10px}
"""

GROUPS = (
    ("Skills and workflow", ("skill.", "workflow.", "context.", "checkpoint.")),
    ("Models and tools", ("model.", "tool.")),
    ("Contracts and approvals", ("contract.", "human.")),
    ("Errors and recovery", ("error.", "retry.", "recovery.", "process.")),
    ("Artifacts and evaluations", ("artifact.", "evaluation.", "file.")),
)


def h(value):
    return escape(str(value), quote=True)


def fmt_ns(value):
    return "Unavailable" if value is None else f"{value / 1_000_000:.3f} ms" if value < 10**18 else f"{value} ns"


def dump(value):
    return h(json.dumps(value, ensure_ascii=True, indent=2))


def depth_of(spans, sid):
    depth = 0
    seen = {sid}
    parent = spans[sid].parent
    while parent in spans and parent not in seen and depth < 24:
        seen.add(parent)
        depth += 1
        parent = spans[parent].parent
    return depth


def waterfall(run):
    total = run.end["attributes"]["duration_ns"] if run.end else 0
    total = max([1, total] + [event.get("offset_ns", 0) for event in run.events])
    rows = []
    for sid, span in run.spans.items():
        start = span.start or {}
        end = span.end or {}
        name = safe_event(start)["attributes"].get("name", sid) if start else sid
        left = start.get("offset_ns")
        right = end.get("offset_ns")
        status = end.get("attributes", {}).get("status", "incomplete")
        duration = end.get("attributes", {}).get("duration_ns")
        bar = "Unavailable"
        if left is not None and right is not None and left <= right:
            bar = (f'<div class="track" aria-label="From {fmt_ns(left)} to {fmt_ns(right)}">'
                   f'<span class="bar" style="left:{left * 100 / total:.4f}%;width:{(right - left) * 100 / total:.4f}%"></span></div>')
        indent = depth_of(run.spans, sid) * 12
        rows.append(f'<tr><th scope="row" style="padding-left:{8 + indent}px">{h(name)}'
                    f'<br><small>{h(sid)} · parent {h(span.parent or "run")}</small></th>'
                    f'<td>{h(status)}</td><td>{fmt_ns(left)}</td><td>{fmt_ns(duration)}</td><td>{bar}</td></tr>')
    if not rows:
        return "<p>No spans were recorded.</p>"
    return ('<div class="scroll"><table><thead><tr><th>Span</th><th>Status</th><th>Start offset</th>'
            '<th>Duration</th><th>Timeline</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')


def events_table(events):
    events = list(events)
    if not events:
        return "<p>No matching events were recorded.</p>"
    rows = []
    for event in events:
        cleaned = safe_event(event)
        rows.append(f'<tr><td>{h(event["event_type"])}</td><td>{h(event["origin"])}</td>'
                    f'<td>{h(event["timestamp"])}</td><td>{h(event["span_id"] or "run")}</td>'
                    f'<td><details><summary>Attributes</summary><pre>{dump(cleaned["attributes"])}</pre></details></td></tr>')
    return ('<div class="scroll"><table><thead><tr><th>Type</th><th>Origin</th><th>UTC timestamp</th>'
            '<th>Span</th><th>Evidence</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')


def render(run):
    summary = run.summary()
    label = safe_event(run.start)["attributes"].get("name", "Run") if run.start else "Run"
    attrs = run.start["attributes"] if run.start else {}
    fixture = "<p>Fixture-based demonstration. The local tasks ran with synthetic inputs.</p>" if attrs.get("fixture") is True else ""
    cards = {
        "Status": summary["status"], "Duration": fmt_ns(summary["duration_ns"]),
        "Spans": summary["spans"], "Events": summary["events"], "Tools": summary["counts"]["tool.called"],
    }
    overview = "".join(f"<div><small>{h(k)}</small><strong>{h(v)}</strong></div>" for k, v in cards.items())
    messages = [
        issue["message"] if issue["line"] is None else f"Line {issue['line']}: {issue['message']}"
        for issue in summary["diagnostics"]
    ]
    diagnostics = "".join(f"<li>{h(message)}</li>" for message in messages)
    groups = "".join(
        f"<section><h2>{h(title)}</h2>{events_table(e for e in run.events if e['event_type'].startswith(prefixes))}</section>"
        for title, prefixes in GROUPS
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>SkillTrace report</title><style>{STYLE}</style></head><body><main>
<header><small>SkillTrace · Local execution report</small><h1>{h(label)}</h1><p>Run <code>{h(run.run_id)}</code></p>{fixture}</header>
<div class="cards">{overview}</div>
<section><h2>Span timeline</h2>{waterfall(run)}</section>
<section><h2>Resource accounting</h2><p>Null values indicate unavailable measurements. Coverage counts reported operations.</p><pre>{dump(summary["resources"])}</pre></section>
<section><h2>Trace integrity</h2>{f"<ul>{diagnostics}</ul>" if diagnostics else "<p>No integrity issues detected.</p>"}</section>
{groups}
<section><details><summary>Complete event log</summary>{events_table(run.events)}</details></section>
</main></body></html>
"""


def write_report(run, target):
    write_new(target, [render(run).encode("utf-8")])
