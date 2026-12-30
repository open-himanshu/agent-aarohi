"""Sequential, policy-gated task planning and execution."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aarohi.agent.planner import HybridPlanner, PlannerProvider
from aarohi.agent.state_machine import validate_step_transition, validate_task_transition
from aarohi.agent.verification import capture_post_identity, checkpoint, rollback, verify
from aarohi.database import connect, transaction
from aarohi.logging_config import redact_data
from aarohi.security.approvals import ApprovalError, ApprovalManager, action_digest
from aarohi.security.policy import Risk, authorise
from aarohi.tools.filesystem import WorkspaceFilesystem
from aarohi.tools.registry import ToolRegistry, ToolSpec


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TaskCancelledError(RuntimeError):
    """Internal signal for cooperative cancellation between tool steps."""


MAX_EXECUTION_STEPS = 20


class TaskExecutor:
    """Executes one persisted plan step at a time through registered handlers only."""

    def __init__(
        self, database_path: str | Path, workspace: str | Path,
        registry: ToolRegistry, filesystem: WorkspaceFilesystem,
        provider: PlannerProvider | None = None,
        *, max_read_retries: int = 1,
    ):
        if not 0 <= max_read_retries <= 2:
            raise ValueError("max_read_retries must be between 0 and 2")
        self.max_read_retries = max_read_retries
        self.database_path = Path(database_path)
        self.registry = registry
        self.filesystem = filesystem
        self.approvals = ApprovalManager(self.database_path)
        internal = ToolSpec(
            "planning.capture_goal", "Capture a goal for later planning",
            Risk.READ, lambda goal: {"captured": True, "goal": goal},
            {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        )
        if not any(item.name == internal.name for item in registry.list_tools()):
            registry.register(internal)
        self.planner = HybridPlanner(registry, provider)

    def _audit(self, db, task_id: str, event: str, details: dict[str, Any]) -> None:
        safe = redact_data(details)
        db.execute(
            "INSERT INTO audit_events(task_id,event,details,created_at) VALUES(?,?,?,?)",
            (task_id, event, json.dumps(safe, ensure_ascii=False, sort_keys=True), _now()),
        )

    def _task_transition(self, db, task_id: str, target: str) -> None:
        row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise ValueError("Task not found")
        current = row["status"]
        if current == target:
            return
        validate_task_transition(current, target)
        db.execute("UPDATE tasks SET status=?,updated_at=? WHERE id=?", (target, _now(), task_id))
        self._audit(db, task_id, "task.status_changed", {"from": current, "to": target})

    def _step_transition(self, db, task_id: str, step_id: int, target: str) -> None:
        row = db.execute(
            "SELECT status FROM task_steps WHERE id=? AND task_id=?", (step_id, task_id)
        ).fetchone()
        if row is None:
            raise ValueError("Task step not found")
        current = row["status"]
        if current == target:
            return
        validate_step_transition(current, target)
        db.execute("UPDATE task_steps SET status=? WHERE id=?", (target, step_id))
        self._audit(db, task_id, "task.step_status_changed",
                    {"step_id": step_id, "from": current, "to": target})

    def plan_task(self, task_id: str) -> dict[str, Any]:
        with transaction(self.database_path) as db:
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise ValueError("Task not found")
            if task["status"] not in ("planned", "failed", "planning"):
                raise ValueError(f"Task cannot be planned from status {task['status']!r}")
            if task["status"] != "planning":
                self._task_transition(db, task_id, "planning")
            latest = db.execute(
                "SELECT COALESCE(MAX(plan_version),0) FROM task_steps WHERE task_id=?",
                (task_id,),
            ).fetchone()[0]
            plan_version = int(latest) + 1
            context_row = db.execute(
                "SELECT context_json FROM task_context WHERE task_id=?", (task_id,)
            ).fetchone()
            context = json.loads(context_row["context_json"]) if context_row else []
            goal = task["goal"]
        try:
            result = self.planner.create_plan(goal, context)
        except Exception:
            with transaction(self.database_path) as db:
                self._task_transition(db, task_id, "failed")
            raise
        plan = result.plan
        if result.unsupported:
            with transaction(self.database_path) as db:
                self._task_transition(db, task_id, "failed")
                self._audit(db, task_id, "plan.unsupported", {
                    "discovered_tools": [], "reason": plan.rationale[:500],
                })
            return {
                "task_id": task_id,
                "status": "unsupported",
                "unsupported": True,
                "discovered_tools": [],
                "message": plan.rationale,
            }
        for step in plan.steps:
            arguments = dict(step.arguments)
            if redact_data(arguments) != arguments:
                with transaction(self.database_path) as db:
                    self._task_transition(db, task_id, "failed")
                raise ValueError("Plan contains sensitive arguments; secret material must not enter task storage")
        with transaction(self.database_path) as db:
            for position, step in enumerate(plan.steps, start=1):
                args_json = json.dumps(
                    dict(step.arguments), sort_keys=True, ensure_ascii=False, allow_nan=False
                )
                db.execute(
                    """INSERT INTO task_steps
                    (task_id,position,description,status,step_key,tool_name,arguments_json,
                     expected_result,risk,plan_version)
                    VALUES(?,?,?,'pending',?,?,?,?,?,?)""",
                    (task_id, position, step.description, step.step_id, step.tool_name,
                     args_json, step.expected_result, step.risk.value, plan_version),
                )
            self._task_transition(db, task_id, "ready")
            self._audit(db, task_id, "plan.created", {
                "source": plan.source, "used_fallback": result.used_fallback,
                "step_count": len(plan.steps), "version": plan.version,
                "discovered_tools": list(result.discovered_tools), "unsupported": False,
            })
        return {
            "task_id": task_id, "plan": plan.to_dict(),
            "used_fallback": result.used_fallback, "provider_error": result.provider_error,
            "discovered_tools": list(result.discovered_tools), "unsupported": False,
        }

    def _approval_for_step(self, task_id: str, step_id: int) -> dict[str, str] | None:
        with connect(self.database_path) as db:
            row = db.execute(
                "SELECT id,status FROM approvals WHERE task_id=? AND step_id=? "
                "ORDER BY created_at DESC LIMIT 1", (task_id, step_id),
            ).fetchone()
        return {"id": str(row["id"]), "status": str(row["status"])} if row else None

    def _persist_checkpoint(
        self, task_id: str, step_id: int, saved: dict[str, Any], *, stage: str = "pre",
    ) -> None:
        with transaction(self.database_path) as db:
            db.execute("UPDATE task_steps SET checkpoint_json=?,started_at=? WHERE id=? AND task_id=?",
                       (json.dumps(saved, sort_keys=True), _now(), step_id, task_id))
            self._audit(db, task_id, "step.checkpoint_persisted", {
                "step_id": step_id, "checkpoint_kind": saved["kind"], "stage": stage,
            })

    def _persist_outcome(
        self, task_id: str, step_id: int, result: object, verification: dict[str, Any],
    ) -> None:
        safe_result = redact_data(result)
        encoded = json.dumps(safe_result, ensure_ascii=False, allow_nan=False)
        with transaction(self.database_path) as db:
            db.execute(
                """UPDATE task_steps SET result_json=?,verification_json=?,completed_at=?,
                   error_text=NULL WHERE id=? AND task_id=?""",
                (encoded, json.dumps(verification, sort_keys=True), _now(), step_id, task_id),
            )
            self._step_transition(db, task_id, step_id, "completed")
            self._audit(db, task_id, "step.verified", {
                "step_id": step_id, "verified": verification["verified"],
                "method": verification["method"],
            })

    def _invocation_attempts(self, task_id: str, step_id: int) -> int:
        """Count persisted invocation starts so retry limits survive process restarts."""
        with connect(self.database_path) as db:
            rows = db.execute(
                "SELECT details FROM audit_events WHERE task_id=? AND event='tool.invocation_started'",
                (task_id,),
            ).fetchall()
        attempts = 0
        for row in rows:
            try:
                details = json.loads(row["details"])
            except (TypeError, json.JSONDecodeError):
                continue
            if details.get("step_id") == step_id:
                attempts += 1
        return attempts

    def _fail(self, task_id: str, step_id: int, error: Exception) -> None:
        safe_error = str(redact_data(f"{type(error).__name__}: {error}"))[:1000]
        with transaction(self.database_path) as db:
            row = db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()
            if row and row["status"] in ("running", "waiting_approval", "ready"):
                self._step_transition(db, task_id, step_id, "failed")
            task = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task and task["status"] in ("running", "waiting_approval", "planning"):
                self._task_transition(db, task_id, "failed")
            db.execute("UPDATE task_steps SET error_text=? WHERE id=?", (safe_error, step_id))
            self._audit(db, task_id, "step.failed", {"step_id": step_id, "error": safe_error})

    def _execute_step(self, task_id: str, step: dict[str, Any]) -> dict[str, Any]:
        step_id = int(step["id"])
        with connect(self.database_path) as db:
            task_status = db.execute(
                "SELECT status FROM tasks WHERE id=?", (task_id,)
            ).fetchone()["status"]
        if task_status == "cancelled":
            with transaction(self.database_path) as db:
                current = db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()["status"]
                if current in ("pending", "ready", "running", "waiting_approval"):
                    self._step_transition(db, task_id, step_id, "cancelled")
            raise TaskCancelledError("Task was cancelled before the tool invocation")
        tool_name = str(step["tool_name"])
        arguments = json.loads(step["arguments_json"])
        risk = Risk(step["risk"])
        spec, validated = self.registry.validate_call(tool_name, arguments)

        if spec.risk is not risk:
            raise PermissionError("Persisted step risk differs from the registered tool policy")
        if risk is Risk.DESTRUCTIVE:
            raise PermissionError("Destructive actions are denied by policy")
        decision = authorise(risk, approved=(risk is Risk.READ))
        if not decision.allowed:
            approval = self._approval_for_step(task_id, step_id)
            if approval is None:
                with transaction(self.database_path) as db:
                    current = db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()["status"]
                    if current == "ready":
                        self._step_transition(db, task_id, step_id, "running")
                    self._step_transition(db, task_id, step_id, "waiting_approval")
                    self._task_transition(db, task_id, "waiting_approval")
                request = self.approvals.request(
                    task_id=task_id, step_id=step_id, tool_name=tool_name,
                    arguments=validated, risk=risk,
                )
                return {"status": "waiting_approval", "approval_id": request["id"],
                        "step_id": step_id, "tool_name": tool_name,
                        "risk": risk.value, "arguments": validated}
            if approval["status"] == "pending":
                return {"status": "waiting_approval", "approval_id": approval["id"],
                        "step_id": step_id, "tool_name": tool_name,
                        "risk": risk.value, "arguments": validated}
            if approval["status"] == "approved":
                self.approvals.consume(
                    approval["id"], task_id=task_id, step_id=step_id,
                    tool_name=tool_name, arguments=validated, risk=risk,
                )
            elif approval["status"] != "consumed":
                raise ApprovalError(f"Approval is {approval['status']}; task must be reviewed or replanned")
            with transaction(self.database_path) as db:
                current = db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()["status"]
                if current == "waiting_approval":
                    self._step_transition(db, task_id, step_id, "running")

        if risk is Risk.READ and step["status"] == "ready":
            with transaction(self.database_path) as db:
                self._step_transition(db, task_id, step_id, "running")

        if risk is Risk.REVERSIBLE:
            saved = json.loads(step["checkpoint_json"]) if step.get("checkpoint_json") else None
            if step["status"] == "running" and saved is not None:
                recovered = verify(self.filesystem, tool_name, validated, None, saved)
                if recovered["verified"]:
                    self._persist_outcome(task_id, step_id, {"recovered_after_restart": True}, recovered)
                    with transaction(self.database_path) as db:
                        self._audit(db, task_id, "tool.invocation_recovered", {
                            "step_id": step_id, "tool_name": tool_name,
                            "action_digest": action_digest(task_id, step_id, tool_name, validated, risk),
                        })
                    return {"status": "completed", "step_id": step_id, "recovered": True}
                raise RuntimeError("Interrupted mutation has an uncertain outcome; manual review required")
            saved = checkpoint(self.filesystem, tool_name, validated)
            self._persist_checkpoint(task_id, step_id, saved)
        else:
            saved = None

        with connect(self.database_path) as db:
            task_status = db.execute(
                "SELECT status FROM tasks WHERE id=?", (task_id,)
            ).fetchone()["status"]
        if task_status == "cancelled":
            with transaction(self.database_path) as db:
                current = db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()["status"]
                if current == "running":
                    self._step_transition(db, task_id, step_id, "cancelled")
            raise TaskCancelledError("Task was cancelled before the tool invocation")

        digest = action_digest(task_id, step_id, tool_name, validated, risk)
        with transaction(self.database_path) as db:
            self._audit(db, task_id, "tool.invocation_started", {
                "step_id": step_id, "tool_name": tool_name, "risk": risk.value,
                "action_digest": digest,
            })
        try:
            result = spec.handler(**validated)
            if saved is not None:
                saved = capture_post_identity(self.filesystem, tool_name, validated, saved)
                self._persist_checkpoint(task_id, step_id, saved, stage="post")
            verification = verify(self.filesystem, tool_name, validated, result, saved)
            if not verification["verified"]:
                raise RuntimeError("Postcondition verification failed")
        except Exception as invocation_error:
            with transaction(self.database_path) as db:
                self._audit(db, task_id, "tool.invocation_failed", {
                    "step_id": step_id, "tool_name": tool_name, "risk": risk.value,
                    "action_digest": digest, "error_type": type(invocation_error).__name__,
                })
            if saved is not None:
                try:
                    if saved["kind"] in ("create_folder", "create_file") and not saved.get("created_identity"):
                        raise RuntimeError("Ownership evidence unavailable; mutation left for manual review")
                    rollback_result = rollback(self.filesystem, tool_name, validated, saved)
                    with transaction(self.database_path) as db:
                        self._audit(db, task_id, "step.rollback_completed",
                                    {"step_id": step_id, **rollback_result})
                except Exception as rollback_error:  # noqa: BLE001 - record all rollback failures and fail closed
                    with transaction(self.database_path) as db:
                        self._audit(db, task_id, "step.rollback_failed",
                                    {"step_id": step_id, "error_type": type(rollback_error).__name__})
            raise
        self._persist_outcome(task_id, step_id, result, verification)
        with transaction(self.database_path) as db:
            self._audit(db, task_id, "tool.invocation_completed", {
                "step_id": step_id, "tool_name": tool_name, "risk": risk.value,
                "action_digest": digest,
            })
        return {"status": "completed", "step_id": step_id, "result": redact_data(result)}

    def run_task(self, task_id: str) -> dict[str, Any]:
        task = None
        with connect(self.database_path) as db:
            row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
            task = dict(row) if row else None
        if task is None:
            raise ValueError("Task not found")
        if task["status"] == "planned":
            planning_result = self.plan_task(task_id)
            if planning_result.get("unsupported"):
                return {
                    "task_id": task_id,
                    "status": "unsupported",
                    "unsupported": True,
                    "message": planning_result.get("message", "No supported tool matches this goal."),
                }
            with connect(self.database_path) as db:
                planned_status = db.execute(
                    "SELECT status FROM tasks WHERE id=?", (task_id,)
                ).fetchone()["status"]
            if planned_status != "ready":
                raise RuntimeError("Task planning did not produce a ready executable plan")
            task["status"] = "ready"
        elif task["status"] == "failed":
            raise ValueError("Task failed; inspect its audit trail and explicitly create a new plan before rerunning")
        if task["status"] == "waiting_approval" or task["status"] == "ready":
            with transaction(self.database_path) as db:
                self._task_transition(db, task_id, "running")
        elif task["status"] != "running":
            if task["status"] == "completed":
                return {"task_id": task_id, "status": "completed", "already_completed": True}
            raise ValueError(f"Task cannot execute from status {task['status']!r}")

        with connect(self.database_path) as db:
            plan_version = db.execute(
                "SELECT COALESCE(MAX(plan_version),0) FROM task_steps WHERE task_id=?",
                (task_id,),
            ).fetchone()[0]
            steps = [dict(row) for row in db.execute(
                "SELECT * FROM task_steps WHERE task_id=? AND plan_version=? ORDER BY position",
                (task_id, plan_version),
            ).fetchall()]
        if len(steps) > MAX_EXECUTION_STEPS:
            error = RuntimeError("Persisted plan exceeds the maximum execution step limit")
            with transaction(self.database_path) as db:
                current = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()["status"]
                if current in ("running", "waiting_approval"):
                    self._task_transition(db, task_id, "failed")
                self._audit(db, task_id, "task.execution_limit_exceeded", {
                    "step_count": len(steps), "maximum": MAX_EXECUTION_STEPS,
                })
            raise error
        outcomes = []
        for step in steps:
            with connect(self.database_path) as db:
                current_task_status = db.execute(
                    "SELECT status FROM tasks WHERE id=?", (task_id,)
                ).fetchone()["status"]
            if current_task_status == "cancelled":
                return {"task_id": task_id, "status": "cancelled", "steps": outcomes}
            if step["status"] == "completed":
                continue
            if step["status"] in ("pending", "failed"):
                with transaction(self.database_path) as db:
                    self._step_transition(db, task_id, step["id"], "ready")
                step["status"] = "ready"
            is_read_only = Risk(step["risk"]) is Risk.READ
            max_attempts = 1 + self.max_read_retries if is_read_only else 1
            attempts_started = self._invocation_attempts(task_id, step["id"]) if is_read_only else 0
            while True:
                if is_read_only and attempts_started >= max_attempts:
                    exhausted = RuntimeError("Read-only step exhausted its persisted retry budget")
                    self._fail(task_id, step["id"], exhausted)
                    raise exhausted
                if is_read_only and attempts_started > 0:
                    with transaction(self.database_path) as db:
                        self._audit(db, task_id, "step.retry_scheduled", {
                            "step_id": step["id"], "attempt": attempts_started,
                            "max_retries": self.max_read_retries,
                            "risk": step["risk"], "reason": "resume_or_transient_read_failure",
                        })
                try:
                    outcome = self._execute_step(task_id, step)
                    break
                except TaskCancelledError:
                    return {"task_id": task_id, "status": "cancelled", "steps": outcomes}
                except Exception as exc:
                    retryable_read = (
                        is_read_only and isinstance(exc, (TimeoutError, ConnectionError))
                    )
                    if retryable_read:
                        attempts_started += 1
                        with connect(self.database_path) as db:
                            current_status = db.execute(
                                "SELECT status FROM tasks WHERE id=?", (task_id,)
                            ).fetchone()["status"]
                        if current_status == "cancelled":
                            with transaction(self.database_path) as db:
                                current_step = db.execute(
                                    "SELECT status FROM task_steps WHERE id=?", (step["id"],)
                                ).fetchone()["status"]
                                if current_step == "running":
                                    self._step_transition(db, task_id, step["id"], "cancelled")
                            return {"task_id": task_id, "status": "cancelled", "steps": outcomes}
                        if attempts_started < max_attempts:
                            step["status"] = "running"
                            continue
                    self._fail(task_id, step["id"], exc)
                    raise
            outcomes.append(outcome)
            with connect(self.database_path) as db:
                task_status = db.execute(
                    "SELECT status FROM tasks WHERE id=?", (task_id,)
                ).fetchone()["status"]
            if task_status == "cancelled":
                return {"task_id": task_id, "status": "cancelled", "steps": outcomes}
            if outcome["status"] == "waiting_approval":
                with transaction(self.database_path) as db:
                    current = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()["status"]
                    if current == "running":
                        self._task_transition(db, task_id, "waiting_approval")
                return {"task_id": task_id, "status": "waiting_approval",
                        "approval": outcome, "steps": outcomes}

        with transaction(self.database_path) as db:
            current = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()["status"]
            if current == "running":
                self._task_transition(db, task_id, "completed")
            self._audit(db, task_id, "task.completed", {"step_count": len(steps)})
        return {"task_id": task_id, "status": "completed", "steps": outcomes}

    def cancel_task(self, task_id: str) -> bool:
        with transaction(self.database_path) as db:
            row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                return False
            if row["status"] in ("completed", "cancelled", "failed"):
                return False
            self._task_transition(db, task_id, "cancelled")
            db.execute(
                "UPDATE task_steps SET status='cancelled' WHERE task_id=? "
                "AND status IN ('pending','ready','waiting_approval')", (task_id,),
            )
            db.execute(
                "UPDATE approvals SET status='invalidated',decided_at=? "
                "WHERE task_id=? AND status IN ('pending','approved')", (_now(), task_id),
            )
            db.execute(
                "UPDATE jobs SET status='failed',last_error='Task cancelled',lease_owner=NULL,"
                "lease_token=NULL,lease_expires_at=NULL,updated_at=? "
                "WHERE task_id=? AND handler='agent.execute_task' AND status='queued'",
                (_now(), task_id),
            )
            self._audit(db, task_id, "task.cancelled", {
                "in_flight_step_may_finish": row["status"] == "running"
            })
        return True
