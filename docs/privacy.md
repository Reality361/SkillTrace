# Privacy and security

SkillTrace writes to a local directory. The SDK has no network client and the OTLP command writes a local file. Authorize any separate transfer to a collector or service in that system.

The default policy retains structured booleans, numbers, nulls, and short strings in recognized label fields. It filters credential names, environment maps, prompt and response fields, exception messages, output, and free text. Built-in text checks cover common key patterns, bearer tokens, emails, URLs, and common absolute paths. Use stable, non-sensitive labels in run and span names, event types, usage IDs, artifact references, and JSON keys. Sensitive strings can still pass through a field that expects a short label, and sensitive numbers can pass through numeric fields.

```python
from skilltrace import Redactor, Trace

policy = Redactor(
    capture_content=True,
    redact_fields=frozenset({"customer_id", "device_id"}),
    text_patterns=(r"internal-ticket-[0-9]+",),
)
with Trace(".skilltrace", redactor=policy, name="test-run") as trace:
    trace.event("example.observed", {"detail": "Synthetic detail for a test"})
```

Enable content capture only for data you are authorized to record. Known protected fields and sanitizers still apply. Redaction is best effort. It cannot guarantee complete removal of sensitive values. Caller-defined patterns run as regular expressions and should be trusted and checked on representative inputs.

The command wrapper records exit status and exception types. Child output ordinarily goes to the terminal, where the child controls what it prints. Use `--quiet-child` to discard it. The program inherits the caller's environment, which SkillTrace never serializes.

Treat imported JSONL as untrusted evidence. Parsing enforces schema, finite numbers, record bounds, and stable lifecycle checks. Import and export filter attributes again. The HTML escapes values, forbids scripts and external resources, and displays artifact references as text. Event identifiers and other structural fields must remain intact for correlation. Review them before sharing a trace. An imported event is evidence supplied by its source. SkillTrace does not authenticate trace producers or detect malicious tampering in a structurally valid file.

SDK files request owner-only permissions on POSIX. Windows files inherit directory access settings. Protect the storage directory, configure retention separately, and avoid treating trace files as an audit log with tamper resistance. Bulk import, file cardinality, process execution, and trace memory usage assume local operator control.
