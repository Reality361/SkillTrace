# SkillTrace

SkillTrace records what Python agent workflows actually do. It writes versioned JSONL traces, reconstructs nested and parallel work, and produces self-contained HTML reports. The command wrapper captures process boundaries. Code or adapters supply skill, model, tool, and contract evidence.

![SkillTrace report from an executed local demonstration](docs/report-preview.png)

[Open the example report](docs/demo-report.html) · [SDK](docs/api.md) · [Schema](docs/schema.md) · [Privacy](docs/privacy.md) · [Compatibility](docs/compatibility.md) · [Handoff](HANDOFF.md)

## Windows quick start

Use Python 3.10 or newer in PowerShell. The installed SDK and CLI have zero runtime dependencies.

```powershell
Set-Location 'C:\GitHub\SkillTrace'
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install .
$trace = '.\.venv\Scripts\skilltrace.exe'
& $trace doctor
$demo = & $trace demo | ConvertFrom-Json
& $trace validate $demo.success_trace
& $trace compare $demo.success_trace $demo.failed_trace
Invoke-Item -LiteralPath $demo.success_report
```

The demo runs local Python tasks with synthetic inputs, including parallel checks, an artifact write, and a separate failing execution. The report marks both runs as fixture demonstrations. Token consumption and cost are unknown in these runs. An example using the actual SkillContract runner is in [examples/skillcontract_demo.py](examples/skillcontract_demo.py).

## Instrument a workflow

```python
from skilltrace import Trace
from skilltrace.analysis import record_usage

with Trace(".skilltrace", name="prepare-release") as trace:
    with trace.span("release-workflow", kind="workflow"):
        trace.event("skill.selected", {"skill": "verify-package"})
        with trace.span("verify-package", kind="skill"):
            trace.event("skill.loaded", {"skill": "verify-package"})
            with trace.span("inspect-wheel", kind="tool"):
                trace.event("tool.called", {"tool": "wheel-inspector"})
            trace.event("contract.checked", {"status": "passed"})
        record_usage(trace, "model-request-1", source="unavailable")

print(trace.path)
```

Record selection when a router returns its choice. Record loading or execution only at a boundary you can observe. Use a span around each actual skill, model, or tool invocation. SkillTrace records callable boundaries and structured evidence. It has no access to hidden model reasoning.

## Inspect or exchange a run

```powershell
& $trace run -- $python -c "import sys; sys.exit(7)"
& $trace list
& $trace inspect $demo.failed_trace
& $trace summarize $demo.success_trace
& $trace report $demo.failed_trace --format html --output '.skilltrace\failure-review.html'
& $trace export $demo.success_trace --format jsonl --output '.skilltrace\portable.jsonl'
& $trace import '.skilltrace\portable.jsonl' --output '.skilltrace\received.jsonl'
& $trace export $demo.success_trace --format otlp-json
```

Commands prefer new output files. Use `--store <directory>` before the subcommand to change the default storage directory. Read the [CLI and architecture notes](docs/architecture.md) for exit codes and diagnostic behavior.

Prompts, model responses, exception messages, and arbitrary text are filtered by default. Subprocess output can go to your console and stays out of the trace. Reports and exports apply a fresh default filter. Trace processing stays local, including OTLP JSON generation. Review diagnostics, identifiers, and metadata before sharing an artifact. [Privacy and security](docs/privacy.md)

The [optional Agent Skill](skills/skilltrace-observability/SKILL.md) describes how to instrument and read traces. The [publication plan](PUBLICATION.md) contains owner-run commands.
