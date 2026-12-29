"""Local SkillTrace command line."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import __version__
from .analysis import load_run, safe_event, transfer
from .demo import run_demo
from .report import write_report
from .sdk import Trace


def output(value):
    print(json.dumps(value, indent=2, ensure_ascii=True))


def parser():
    cli = argparse.ArgumentParser(prog="skilltrace", description="Record and inspect local execution traces.")
    cli.add_argument("--store", type=Path, default=Path(".skilltrace"), help="Local trace directory")
    cli.add_argument("--version", action="version", version=__version__)
    subs = cli.add_subparsers(dest="action", required=True)
    for name in ("doctor", "demo", "list"):
        subs.add_parser(name)
    wrapper = subs.add_parser("run", help="Observe a subprocess and return its exit status")
    wrapper.add_argument("command", nargs=argparse.REMAINDER)
    wrapper.add_argument("--quiet-child", action="store_true", help="Discard child stdout and stderr")
    for name in ("inspect", "validate", "summarize"):
        subs.add_parser(name).add_argument("trace")
    for name, formats in (("report", ("html",)), ("export", ("jsonl", "otlp-json"))):
        sub = subs.add_parser(name)
        sub.add_argument("trace")
        sub.add_argument("--format", choices=formats, default=formats[0])
        sub.add_argument("--output", type=Path)
    ingest = subs.add_parser("import")
    ingest.add_argument("trace", type=Path)
    ingest.add_argument("--output", type=Path)
    compare = subs.add_parser("compare")
    compare.add_argument("trace_a")
    compare.add_argument("trace_b")
    return cli


def trace_path(directory, value):
    path = Path(value)
    return path if path.exists() or path.suffix.lower() == ".jsonl" or len(path.parts) != 1 else directory / f"{value}.jsonl"


def subprocess_run(args):
    command = args.command[1:] if args.command and args.command[0] == "--" else args.command
    if not command:
        raise ValueError("Supply a command after '--'")
    if os.name == "nt" and Path(command[0]).suffix.lower() in {".cmd", ".bat"}:
        raise ValueError("Use an executable or explicitly invoke a trusted shell for batch files")
    trace = Trace(args.store, name="command-wrapper")
    redirect = subprocess.DEVNULL if args.quiet_child else None
    try:
        with trace, trace.span("child-process", kind="process"):
            trace.event("process.started")
            result = subprocess.run(command, shell=False, stdout=redirect, stderr=redirect, check=False)
            trace.event("process.exited", {"exit_code": result.returncode})
            if result.returncode:
                raise subprocess.CalledProcessError(result.returncode, command)
    except subprocess.CalledProcessError as error:
        return 128 - error.returncode if error.returncode < 0 else error.returncode
    finally:
        if trace.path.exists():
            print(f"Trace: {trace.path}", file=sys.stderr)
    return 0


def compare_runs(left, right):
    a, b = left.summary(), right.summary()
    difference = {
        key: b["resources"][key] - a["resources"][key]
        if a["resources"][key] is not None and b["resources"][key] is not None else None
        for key in ("input_tokens", "output_tokens", "cached_tokens")
    }
    delta = b["duration_ns"] - a["duration_ns"] if None not in (a["duration_ns"], b["duration_ns"]) else None
    output({"a": a, "b": b, "delta_b_minus_a": {"duration_ns": delta, **difference}})


def handle(args):
    command = args.action
    if command == "doctor":
        output({"version": __version__, "python": sys.version.split()[0], "store": str(args.store.resolve()),
                "store_exists": args.store.is_dir(), "local_otlp_json": True,
                "network_export": False})
        return 0
    if command == "demo":
        output(run_demo(args.store))
        return 0
    if command == "run":
        return subprocess_run(args)
    if command == "list":
        output([{"path": str(path), **{key: value for key, value in load_run(path).summary().items()
                 if key in ("run_id", "status", "events", "diagnostics")}}
                for path in sorted(args.store.glob("*.jsonl")) if path.is_file()])
        return 0
    if command == "compare":
        compare_runs(load_run(trace_path(args.store, args.trace_a)), load_run(trace_path(args.store, args.trace_b)))
        return 0

    run = load_run(args.trace if command == "import" else trace_path(args.store, args.trace))
    summary = run.summary()
    if command in ("summarize", "validate", "inspect"):
        if command == "inspect":
            summary["records"] = [safe_event(event) for event in run.events]
        output(summary)
        return 1 if command == "validate" and run.diagnostics else 0
    if command == "report":
        target = args.output or args.store / f"{run.run_id}.html"
        write_report(run, target)
    elif command == "export" and args.format == "otlp-json":
        from .otel import export_otlp
        target = args.output or args.store / f"{run.run_id}.otlp.json"
        export_otlp(run, target)
    else:
        suffix = ".imported.jsonl" if command == "import" else ".export.jsonl"
        target = args.output or args.store / f"{run.run_id}{suffix}"
        transfer(run, target, imported=command == "import")
    output({"path": str(target), "status": run.status, "diagnostics": run.diagnostics})
    return 1 if run.fatal else 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return handle(args)
    except FileExistsError:
        print("SkillTrace: the destination already exists. Choose another output path.", file=sys.stderr)
    except FileNotFoundError:
        print("SkillTrace: the input trace, destination parent, or executable was not found.", file=sys.stderr)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"SkillTrace: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        print("SkillTrace: interrupted.", file=sys.stderr)
        return 130
    return 2
