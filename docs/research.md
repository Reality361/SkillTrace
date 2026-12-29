# Research and design decisions

The initial release targets one developer or CI job producing portable evidence locally. Centralized ingestion, inference instrumentation discovery, evaluation UI, and retention are beyond this scope.

| Source | Design decision |
| --- | --- |
| [OpenTelemetry](https://opentelemetry.io/) and [OTLP](https://opentelemetry.io/docs/specs/otlp/) | Keep spans, hierarchy, and duration compatible where possible. Provide a local OTLP JSON export so a caller can decide how to route it. |
| [GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai/tree/v0.1.0) | The tagged generative client span and mapped `gen_ai.*` attributes are Development. The tagged docs reference core semantic conventions v1.45.0, where generic `error.type` is Stable. Keep the contract for SkillTrace JSONL independent. |
| [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python/releases/tag/v1.46.2) | The release API reported v1.46.2 at research time. A local file mapping keeps the dependency path short. Collector acceptance and language SDK parity are separate checks. |
| [Arize Phoenix](https://github.com/Arize-ai/phoenix) | Phoenix combines tracing and evaluation. SkillTrace produces portable evidence and an offline report. |
| [Langfuse](https://github.com/langfuse/langfuse) | Langfuse combines OpenTelemetry-based agent observability with evaluation and prompt or skill management. SkillTrace focuses on local workflow boundaries and file-based inspection. |
| [Agent Skills specification](https://agentskills.io/specification) | A directory and `SKILL.md` describe reusable instructions. A skill definition does not attest that an agent activated it. Record selection, load, and execution where an instrumented boundary proves each event. |

JSONL favors easy recovery, inspection, and interchange. Flushing every event trades throughput for immediate local evidence. A self-contained HTML page keeps the output portable and offline. Redaction before writing reduces exposure while leaving the developer responsible for labels, retention, and authorized sharing.
