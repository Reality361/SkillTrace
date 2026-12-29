# SkillTrace v0.1.0 handoff

The repository is `C:\GitHub\SkillTrace`. SkillTrace provides a dependency-free Python SDK, resumable inspection of incomplete evidence, structured resource accounting, a CLI, portable JSONL, and offline HTML and OTLP JSON output. Start with the [README](README.md), [API](docs/api.md), [schema](docs/schema.md), and [privacy policy](docs/privacy.md).

## Verified Windows execution

The Windows Python 3.12.1 suite passed 14 tests including the real SkillContract callback. The cases cover hierarchy, parallel async and thread isolation, exceptions, partial records, duplicate events, missing parents, resource deduplication and unknowns, HTML safety, portable paths, transfers, comparison, and subprocess handling. The wheel builds with no runtime dependency. The HTML preview was generated from a real local run on synthetic input.

- The published preview run `d65d2e5f011b4764817d314eaeb8ae1a` recorded 19 events and four spans. It observed one tool call and wrote one artifact. The measured 31 ms is from that fixture execution only. [Offline demo report](docs/demo-report.html)
- Its companion run `7ed3a17a716a4c10915b85dc20bd96c9` recorded seven events, one span, and a terminal error. Two error events describe the exception at the span and run boundaries. Comparison retained the two statuses and null usage.
- The SkillContract adapter executed real passing and failing checks. The SkillFlow checkpoint adapter imported six step states from a real two-worker example paused at review. The SkillRouter adapter imported two actual selections with 2,050 catalog-estimated context tokens under a 2,500-token budget. The model usage stayed unknown. [Integration matrix](docs/compatibility.md)

Local artifacts are under `.skilltrace/verification-e645b057/`. Recreate or inspect them with these commands after installation.

```powershell
Set-Location -LiteralPath 'C:\GitHub\SkillTrace'
$demo = skilltrace demo | ConvertFrom-Json
skilltrace validate $demo.success_trace
skilltrace inspect $demo.failed_trace
skilltrace compare $demo.success_trace $demo.failed_trace
skilltrace export $demo.success_trace --format otlp-json
Invoke-Item -LiteralPath $demo.success_report

$env:PYTHONPATH = 'C:\GitHub\SkillContract\src'
python -B examples/skillcontract_demo.py
python -B examples/skillcontract_demo.py --fail
```

The last two commands assume SkillContract dependencies are present. Remove the example-specific `PYTHONPATH` or restore its prior value when finished.

## Interface decisions and open checks

One Trace owns one file and uses monotonic duration and UTC correlation. The SDK filters metadata before writing. Consumers filter again and treat imported trace records as untrusted. The process wrapper sees lifecycle and exit status. An integration or explicit instrumentation supplies activity inside the child. The shared run ID links external evaluation outcomes without adding a grading dependency. OTLP is an explicit file export using the tagged GenAI v0.1.0 Development attributes.

Collector ingestion, the runtime loading of the optional Skill, end-to-end registration of the SkillFlow Python wrapper, AgentBridge and SkillForge live integration, and hosted CI matrix execution remain unverified. The reader and renderer retain a run in memory, file listing scans storage, and a flush per event adds overhead. No throughput or storage benchmarks were run. Redaction is best effort and evidence can be edited. HTML generation and safe artifact publication require a filesystem with hard links.

The local `main` branch has no commits or configured remote. The owner can stage, check, and publish the four batches using [PUBLICATION.md](PUBLICATION.md).
