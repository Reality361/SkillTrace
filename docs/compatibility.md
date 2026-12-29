# Compatibility

| Interface | Evidence and status |
| --- | --- |
| SkillContract Python `Contract`, `run()`, `RunReport` | Verified on the sibling checkout with successful and failing real invocations on synthetic input. The adapter observes the execute callback and projects reported verdicts without copying evidence detail. |
| SkillRouter `route --json` | Verified against real BM25/greedy output. A 2,500-token budget returned `database-migration` and `sql-performance` with 2,050 catalog-estimated tokens. The adapter records selection only, plus the budget estimate. |
| SkillFlow `status --json` and `Registry` | Verified checkpoint ingestion against the real two-worker handoff example. Six step states were imported, including one waiting approval and one pending step. The Python callback wrapper matches the inspected `SkillContext` and registry protocol. End-to-end registration of that wrapper is unverified. |
| AgentBridge `handoff` | The sibling documents preview and explicit apply. The generic process wrapper works at the process boundary. Use the explicit result helper after checking the operation's outcome and artifact count. No automatic parser or end-to-end test. |
| SkillForge `extract` and `review` | The sibling has JSON file previews and human-oriented state change output. The explicit result helper records caller-confirmed candidate and review outcomes. No automatic parser or end-to-end test. |
| AgentBenchKit and AgentLab | Optional shared `run_id` and run-result schema. No sibling dependency or cross-project run was tested. |
| OpenTelemetry | The optional CLI operation writes OTLP/HTTP JSON locally. Trace and parent IDs, attributes, timing, and statuses are tested. Collector ingestion is unverified. |
| Agent Skills | Optional `skills/skilltrace-observability/SKILL.md` follows the documented frontmatter and matching directory name. Loading it in a particular agent runtime is unverified. |

## OpenTelemetry mapping

The exporter was designed against OpenTelemetry GenAI semantic conventions [v0.1.0](https://github.com/open-telemetry/semantic-conventions-genai/tree/v0.1.0), which extends core conventions v1.45.0 in its generated client span docs. The GenAI client span and the exact `gen_ai.*` fields used here are Development. The OTLP wire protocol is distinct from the semantic conventions. SkillTrace emits a limited mapping rather than declaring GenAI compliance.

Run boundaries become a root span. Parentless SDK spans are attached to that root. Native hexadecimal IDs are retained where they match OTLP width. Other portable IDs are mapped deterministically and the originals stay in `skilltrace.run_id` and `skilltrace.span_id`. Offsets, when available, anchor all span starts to the run's UTC timestamp. Span lengths use recorded monotonic durations.

A `kind="model"` span can map `operation`, `provider`, and `model` to `gen_ai.operation.name`, `gen_ai.provider.name`, and `gen_ai.request.model`. An unambiguous measured or provider-reported usage snapshot maps input and output tokens. Cached tokens, cost, and generic evidence remain project attributes. The service resource uses `service.name=skilltrace`. Other projected fields use the `skilltrace.*` namespace. Rich evidence remains available in JSONL. [OTLP specification](https://opentelemetry.io/docs/specs/otlp/) · [Tagged client conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/v0.1.0/docs/gen-ai/client-inference.md)
