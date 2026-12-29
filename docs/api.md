# Instrumentation API

Import `Trace` and `Redactor` from `skilltrace`. Every `Trace(directory, name=..., run_id=..., redactor=..., durable=False, attributes=...)` is a single-use context manager. The run ID can be supplied by an external execution harness. Use opaque, non-sensitive names, identifiers, and artifact references.

- `trace.span(name, kind="internal", attributes=None)` records a nested operation and yields its span ID. It records exception type and propagates the exception. The run and any enclosing spans can also record the failure as it crosses their boundaries.
- `trace.instrument(name=None, kind="internal")` wraps synchronous functions and coroutines. Wrap generator iteration directly in a span.
- `trace.event(event_type, attributes=None, origin="observed")` records a namespaced application event in the current span and returns its event ID.
- `trace.record_exception(error)` records a handled error at the current boundary. Set the terminal status explicitly with `trace.set_status("error")` or `"blocked"` when appropriate. Handled errors do not by themselves mean the overall operation failed.
- `trace.path` gives the JSONL location. Async code can use `async with Trace(...)` and a regular `with trace.span(...)` inside a coroutine.

## Resources

Use `skilltrace.analysis.record_usage(trace, usage_id, source=..., ...)` at the actual usage boundary. Use the same usage ID when reporting the same operation at multiple layers and a fresh ID for a separate invocation. Supply a single final snapshot per ID. Repeated identical measurements count once. Conflicting snapshots are excluded and reported in the resource summary.

Supply `provider_reported`, `measured`, `estimated`, or `unavailable` as the source. Values can include `input_tokens`, `output_tokens`, `cached_tokens`, `cost`, `currency`, `provider`, and `model`. Unknown metrics stay null in summaries. Token totals indicate recorded coverage and can be partial. Cached tokens may be a subset of input tokens and stay separate. Cost is totaled per currency using decimals and serialized as strings. Estimated cost requires a safe pricing source identifier, effective date, and calculation method. A subscription alone gives no per-run charge.

Durations are measured from monotonic clocks. Tool, file, artifact, retry, and human intervention counts are based on recorded evidence events. A count of zero means none were recorded.

## Evaluation correlation

Use `skilltrace.analysis.attach_result(trace, result)` to link a supplied evaluation result v1.0 by the shared `run_id`. Only case ID, condition ID, evaluation status, and artifact count are written. Keep the evaluator's metrics and trace path in the evaluator's own run result. The [run-result schema](../src/skilltrace/schemas/run-result-1.0.json) describes the expected input.
