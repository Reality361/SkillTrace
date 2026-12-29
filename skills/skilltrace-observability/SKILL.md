---
name: skilltrace-observability
description: Instrument Python agent workflows with SkillTrace and diagnose local JSONL traces, nested spans, contract checks, and resource measurements.
---

# SkillTrace observability

1. Check that `skilltrace doctor` works. Use `skilltrace demo` to see fixture traces.
2. Add a `Trace` around the execution and named spans around observed workflow, skill, model, and tool boundaries. Propagate the run ID to external evaluation artifacts when available.
3. Record selection, load, and execution only when you observe those boundaries. Use `origin="imported"` for evidence from a sibling tool. Use `origin="estimated"` for estimates.
4. Use `record_usage` with one stable ID per actual model operation. Leave unavailable values null. Exclude prompts, responses, credentials, and private paths from metadata.
5. Run `skilltrace validate TRACE` and `skilltrace summarize TRACE`. Check terminal status, missing spans, rejected records, and resource coverage.
6. Run `skilltrace report TRACE --format html` to inspect timings and evidence offline. Use `skilltrace compare TRACE_A TRACE_B` to compare runs. Review the artifact before sharing it.
