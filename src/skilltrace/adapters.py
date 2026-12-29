"""Non-invasive integrations for trusted callbacks and documented outputs."""

from .storage import nonnegative


def run_skillcontract(trace, contract, context, *, checks, execute):
    """Use the SkillContract Python API and record its verification evidence."""
    from skillcontract import run

    def observed_execute(state):
        with trace.span(contract.skill, kind="skill"):
            trace.event("skill.executed", {"skill": contract.skill})
            return execute(state)

    with trace.span("skillcontract", kind="contract", attributes={"skill": contract.skill}):
        report = run(contract, context, checks=checks, execute=observed_execute)
        trace.event("contract.checked", {"skill": report.skill, "status": report.status,
                                        "version": str(report.report_version),
                                        "recovery_requires_approval": report.recovery_requires_approval})
        for item in report.evidence:
            trace.event("contract.evidence", {"kind": item.phase, "name": item.check, "status": item.status})
        if report.failure_action:
            trace.event("recovery.requested", {"decision": report.failure_action,
                                               "requires_approval": report.recovery_requires_approval})
        return report


def import_skillrouter(trace, result):
    """Record vended selection output from SkillRouter route --json."""
    if not isinstance(result, dict) or not nonnegative(result.get("budget")):
        raise ValueError("Expected SkillRouter routing JSON with a nonnegative budget")
    selection = result.get("selected")
    if not isinstance(selection, list) or not all(isinstance(item, str) for item in selection):
        raise ValueError("Expected a list of selected skill IDs")
    trace.event("context.budgeted", {
        "source": "skillrouter", "budget": result["budget"], "method": result.get("method"),
        "tokens_used": result.get("used_tokens"),
    }, origin="imported")
    for name in selection:
        trace.event("skill.selected", {"skill": name, "source": "skillrouter"}, origin="imported")


def wrap_skillflow_step(trace, skill_name, handler):
    """Decorate a trusted function registered through SkillFlow's Registry."""
    def observed_step(context):
        with trace.span(skill_name, kind="skill", attributes={
            "step_id": context.step_id, "attempt": context.attempt,
        }):
            if context.attempt > 1:
                trace.event("retry.scheduled", {"step_id": context.step_id, "attempt": context.attempt})
            trace.event("skill.executed", {"skill": skill_name, "step_id": context.step_id})
            return handler(context)
    return observed_step


def record_component_result(trace, component, operation, *, status, artifact_count=None):
    """Record caller-observed AgentBridge or SkillForge boundary results."""
    types = {"agentbridge": {"handoff": "handoff.generated"},
             "skillforge": {"candidate": "candidate.generated", "review": "candidate.reviewed"}}
    event_type = types.get(component, {}).get(operation)
    if event_type is None or status not in ("ok", "error", "blocked", "cancelled"):
        raise ValueError("Unsupported component operation or status")
    if artifact_count is not None and not nonnegative(artifact_count):
        raise ValueError("Invalid artifact count")
    return trace.event(event_type, {"source": component, "status": status, "artifact_count": artifact_count})


def import_skillflow_checkpoint(trace, report):
    """Project step states from SkillFlow status --json without copying outputs."""
    if not isinstance(report, dict) or not isinstance(report.get("steps"), dict):
        raise ValueError("Expected SkillFlow checkpoint JSON")
    rows = report["steps"]
    if not all(isinstance(row, dict) and isinstance(row.get("attempts"), list)
               and isinstance(row.get("status"), str) for row in rows.values()):
        raise ValueError("Invalid SkillFlow checkpoint steps")
    trace.event("checkpoint.read", {"workflow_id": report.get("workflow"), "step_count": len(rows)},
                origin="imported")
    for step_id, row in rows.items():
        trace.event("workflow.step_checkpoint", {
            "step_id": step_id, "checkpoint_status": row["status"], "attempt_count": len(row["attempts"]),
        }, origin="imported")
