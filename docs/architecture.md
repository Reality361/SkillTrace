# Architecture

`Trace` records a run start, span boundaries, structured events, and a terminal status. The writer flushes each event to a uniquely named JSONL file. The reader rebuilds spans by ID, checks start and finish boundaries and parent relationships, and reports bad records with line numbers where possible. Analysis consumes the same reconstructed run as the CLI, HTML report, and OTLP exporter.

```mermaid
flowchart LR
    Python["Python SDK and adapters"] --> Filter["Redaction"]
    CLI["CLI process wrapper"] --> Filter
    Filter --> JSONL["One JSONL file per run"]
    JSONL --> Read["Read, validate, reconstruct"]
    Read --> Analysis["Inspect, summarize, compare"]
    Read --> HTML["Offline HTML"]
    Read --> Export["Sanitized JSONL or OTLP JSON"]
```

The package uses the standard library. A trace directory serves as the run index. A dedicated server or SQLite index would add setup and maintenance. The current design scans files on `list` and holds each reconstructed trace in memory. Large trace sets and high-rate instrumentation need workload-specific measurements before adding indexing or scalable storage.

## Concurrency and integrity

Each file has one owner, enforced by exclusive creation. One Trace serializes in-process writes with a lock. Async tasks inherit the span context when created. Separate threads start with run-level context by default. Python's `copy_context()` can propagate context explicitly. Workers must finish before their parent span and run close. Writers flush on each event. `durable=True` requests an `fsync` per event. Crash, storage failure, and power loss can still leave an incomplete or partial trace.

The bounded reader accepts a well-formed final JSON line without a newline, with a diagnostic. It skips malformed records and conflicting IDs, keeping the first occurrence for inspection. A run missing a start, finish, or span boundary is `incomplete`. A structurally complete run with fatal diagnostics is `invalid`. Exact duplicate events generate a warning. Sanitized JSONL recovery reports source diagnostics and carries a marker if removing damaged records might otherwise produce a falsely intact complete run.

Reports, exports, imports, and demo artifacts use a temporary sibling and an exclusive hard link to publish complete files. Use a filesystem with hard-link support, such as NTFS. Choose a fresh output destination to preserve existing data.

## Command behavior

| Command | Purpose |
| --- | --- |
| `doctor` | Show runtime and storage information. |
| `demo` | Execute local synthetic fixtures and emit reports. |
| `run -- PROGRAM ARGS` | Observe a real child process without capturing its internal events. |
| `list` | Scan local JSONL files. |
| `inspect TRACE` | Print sanitized event records and diagnostics. |
| `validate TRACE` | Return a failing code when integrity diagnostics exist. A correctly recorded failed operation can have valid telemetry. |
| `summarize TRACE` | Show status, observed counts, resource coverage, and issues. |
| `report TRACE` | Write an offline HTML file. |
| `export TRACE` / `import PATH` | Copy sanitized evidence or generate OTLP JSON. |
| `compare A B` | Show both summaries and differences in elapsed time and known token totals. |

Trace arguments accept a run ID or filename. CLI setup and I/O errors use exit 2. Validation uses exit 1 when diagnostics exist. Reports and transfers use exit 1 for fatal source diagnostics and can still write recoverable evidence. The subprocess wrapper returns the child exit code, maps a POSIX signal to 128 plus the signal number, and uses 130 when interrupted. By default child I/O stays attached to the terminal. Add `--quiet-child` before `--` to discard child stdout and stderr.
