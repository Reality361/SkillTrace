"""Instrument a real SkillContract invocation using synthetic inputs."""

import argparse
import json

from skillcontract import CheckResult, Contract

from skilltrace import Trace
from skilltrace.adapters import run_skillcontract


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", default=".skilltrace")
    parser.add_argument("--fail", action="store_true")
    args = parser.parse_args()
    trace = Trace(args.store, name="skillcontract-verification", attributes={"fixture": True})
    context = {"complete": False}

    def execute(state):
        state["complete"] = not args.fail

    def completed(state):
        return CheckResult(state["complete"])

    with trace:
        report = run_skillcontract(trace, Contract(skill="example-skill", postconditions=("completed",)),
                                   context, checks={"completed": completed}, execute=execute)
        if report.status == "failed":
            trace.set_status("error")
    print(json.dumps({"trace": str(trace.path), "status": report.status}))
    return int(report.status != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
