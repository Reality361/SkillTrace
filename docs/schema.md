# Trace schema 1.0

The [event schema](../src/skilltrace/schemas/event-1.0.json) defines the SkillTrace interchange format. Files contain one UTF-8 JSON object per line with a final newline. An individual line can contain up to 1 MiB including its newline. Events belong to one run. The portable representation is a SkillTrace project format.

| Field | Meaning |
| --- | --- |
| `schema_version` | The literal string `1.0`. |
| `event_id` | Stable unique event identifier. |
| `run_id` | Execution correlation identifier. |
| `timestamp` | UTC RFC 3339 time ending in `Z`, to microsecond precision. |
| `event_type` | Namespaced lowercase identifier, such as `skill.loaded`. |
| `span_id` and `parent_span_id` | Span and parent identifier or null. Top-level spans have a null parent in JSONL. |
| `attributes` | JSON object containing redacted or safe caller-supplied fields. |
| `origin` | `observed`, `imported`, `estimated`, or `inferred`. |
| `offset_ns` | Optional nanoseconds since local monotonic run start. Used for timing and overlap. |

Emit `run.started` first and `run.finished` last. A span starts with `span.started` and closes with `span.finished`. Add `status` (ok, error, cancelled, or blocked) and nonnegative integer `duration_ns` to terminal lifecycle attributes. The reader derives `invalid` and `incomplete`. Terminal run status and span failures can both be valid when the workflow recovered. The reader never synthesizes duration from UTC wall-clock differences.

Suggested evidence names include `workflow.started`, `workflow.finished`, `skill.discovered`, `skill.selected`, `skill.loaded`, `skill.executed`, `context.prepared`, `model.invoked`, `tool.called`, `contract.checked`, `artifact.created`, `error.recorded`, `retry.scheduled`, `human.approved`, `human.rejected`, and `resource.measured`. Use an application namespace for extensions. Keep new metadata in `attributes`. Add a schema version when changing the envelope or lifecycle rules.

A namesake skill in model output does not constitute selection or execution evidence. Snapshot and routing adapters use `imported`. Exported traces keep identifiers and origins. Import relabels original `observed` events as `imported` and preserves `estimated` and `inferred`.
