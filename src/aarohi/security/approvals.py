"""Exact-action, expiring, one-time user approvals."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from aarohi.database import connect, initialise, transaction
from aarohi.logging_config import redact_data
from aarohi.security.policy import Risk


class ApprovalError(ValueError):
    """Raised when an approval is missing, stale, altered or unusable."""


def _now() -> datetime:
    return datetime.now(UTC)


def _stamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Approval timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat()


def action_digest(
    task_id: str, step_id: int, tool_name: str, arguments: dict[str, object], risk: Risk,
) -> str:
    canonical = json.dumps(
        {
            "task_id": task_id,
            "step_id": step_id,
            "tool_name": tool_name,
            "arguments": arguments,
            "risk": risk.value,
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalManager:
    """Persists approval decisions bound to one exact, immutable action."""

    def __init__(self, database_path: str | Path, *, default_ttl_seconds: int = 900):
        if not 30 <= default_ttl_seconds <= 86_400:
            raise ValueError("default_ttl_seconds must be between 30 and 86400")
        self.database_path = Path(database_path)
        self.default_ttl_seconds = default_ttl_seconds
        initialise(self.database_path)

    def request(
        self, *, task_id: str, step_id: int, tool_name: str,
        arguments: dict[str, object], risk: Risk, ttl_seconds: int | None = None,
    ) -> dict[str, object]:
        if risk not in (Risk.REVERSIBLE, Risk.EXTERNAL):
            raise ApprovalError("Only reversible or external actions can request approval")
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        if not 30 <= ttl <= 86_400:
            raise ValueError("ttl_seconds must be between 30 and 86400")
        encoded = json.dumps(arguments, sort_keys=True, ensure_ascii=False, allow_nan=False)
        digest = action_digest(task_id, step_id, tool_name, arguments, risk)
        approval_id = str(uuid4())
        now = _now()
        expires = now + timedelta(seconds=ttl)
        safe_arguments = redact_data(arguments)
        if safe_arguments != arguments:
            raise ApprovalError("Sensitive arguments cannot be stored in an approval request")
        with transaction(self.database_path) as db:
            step = db.execute(
                "SELECT task_id, status, tool_name, arguments_json, risk FROM task_steps WHERE id=?",
                (step_id,),
            ).fetchone()
            if step is None or step["task_id"] != task_id:
                raise ApprovalError("Approval step does not belong to the requested task")
            if step["tool_name"] != tool_name or step["risk"] != risk.value:
                raise ApprovalError("Approval does not match the persisted task step")
            if step["arguments_json"] != encoded:
                raise ApprovalError("Approval arguments differ from the persisted task step")
            if step["status"] != "waiting_approval":
                raise ApprovalError("Task step is not waiting for approval")
            db.execute(
                """INSERT INTO approvals
                (id, task_id, step_id, tool_name, arguments_json, risk, action_digest,
                 status, created_at, expires_at, decided_at, consumed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, NULL, NULL)""",
                (approval_id, task_id, step_id, tool_name, encoded, risk.value,
                 digest, _stamp(now), _stamp(expires)),
            )
            db.execute(
                "INSERT INTO audit_events(task_id,event,details,created_at) VALUES(?,?,?,?)",
                (task_id, "approval.requested",
                 json.dumps({"approval_id": approval_id, "step_id": step_id,
                             "tool_name": tool_name, "risk": risk.value,
                             "action_digest": digest}), _stamp(now)),
            )
        return self.get(approval_id)  # type: ignore[return-value]

    def get(self, approval_id: str) -> dict[str, object] | None:
        with connect(self.database_path) as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["arguments"] = json.loads(item.pop("arguments_json"))
        return item

    def list(self, *, task_id: str | None = None, limit: int = 100) -> list[dict[str, object]]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        query = "SELECT id,task_id,step_id,tool_name,risk,status,created_at,expires_at,decided_at,consumed_at FROM approvals"
        params: tuple[object, ...] = ()
        if task_id is not None:
            query += " WHERE task_id=?"
            params = (task_id,)
        query += " ORDER BY created_at DESC LIMIT ?"
        params += (limit,)
        with connect(self.database_path) as db:
            return [dict(row) for row in db.execute(query, params).fetchall()]

    def _decide(self, approval_id: str, status: str) -> bool:
        now = _stamp(_now())
        failure: str | None = None
        with transaction(self.database_path) as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if row is None:
                raise ApprovalError("Approval request not found")
            if row["status"] != "pending":
                raise ApprovalError("Approval request is no longer pending")
            if row["expires_at"] <= now:
                db.execute("UPDATE approvals SET status='expired', decided_at=? WHERE id=?",
                           (now, approval_id))
                db.execute("UPDATE task_steps SET status='failed',error_text='Approval expired' "
                           "WHERE id=? AND status='waiting_approval'", (row["step_id"],))
                db.execute("UPDATE tasks SET status='failed',updated_at=? "
                           "WHERE id=? AND status='waiting_approval'", (now, row["task_id"]))
                failure = "Approval request has expired"
            else:
                step = db.execute(
                    "SELECT tool_name,arguments_json,risk,status FROM task_steps WHERE id=? AND task_id=?",
                    (row["step_id"], row["task_id"]),
                ).fetchone()
                expected_digest = action_digest(
                    row["task_id"], row["step_id"], row["tool_name"],
                    json.loads(row["arguments_json"]), Risk(row["risk"]),
                )
                if (
                    step is None or step["status"] != "waiting_approval"
                    or step["tool_name"] != row["tool_name"]
                    or step["arguments_json"] != row["arguments_json"]
                    or step["risk"] != row["risk"]
                    or expected_digest != row["action_digest"]
                ):
                    db.execute("UPDATE approvals SET status='invalidated', decided_at=? WHERE id=?",
                               (now, approval_id))
                    db.execute("UPDATE task_steps SET status='failed',error_text='Approval invalidated' "
                               "WHERE id=? AND status='waiting_approval'", (row["step_id"],))
                    db.execute("UPDATE tasks SET status='failed',updated_at=? "
                               "WHERE id=? AND status='waiting_approval'", (now, row["task_id"]))
                    failure = "Approval action changed; request invalidated"
                else:
                    db.execute("UPDATE approvals SET status=?, decided_at=? WHERE id=?",
                               (status, now, approval_id))
                    if status == "rejected":
                        db.execute("UPDATE task_steps SET status='failed',error_text='User rejected approval' "
                                   "WHERE id=? AND status='waiting_approval'", (row["step_id"],))
                        db.execute("UPDATE tasks SET status='failed',updated_at=? "
                                   "WHERE id=? AND status='waiting_approval'", (now, row["task_id"]))
                    db.execute(
                        "INSERT INTO audit_events(task_id,event,details,created_at) VALUES(?,?,?,?)",
                        (row["task_id"], f"approval.{status}",
                         json.dumps({"approval_id": approval_id, "step_id": row["step_id"],
                                     "action_digest": expected_digest}), now),
                    )
        if failure:
            raise ApprovalError(failure)
        return True

    def approve(self, approval_id: str) -> bool:
        return self._decide(approval_id, "approved")

    def reject(self, approval_id: str) -> bool:
        return self._decide(approval_id, "rejected")

    def consume(
        self, approval_id: str, *, task_id: str, step_id: int, tool_name: str,
        arguments: dict[str, object], risk: Risk,
    ) -> bool:
        now = _stamp(_now())
        digest = action_digest(task_id, step_id, tool_name, arguments, risk)
        expired = False
        with transaction(self.database_path) as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if row is None or row["status"] != "approved":
                raise ApprovalError("A valid approved request is required")
            if row["expires_at"] <= now:
                db.execute("UPDATE approvals SET status='expired' WHERE id=?", (approval_id,))
                db.execute("UPDATE task_steps SET status='failed',error_text='Approval expired' "
                           "WHERE id=? AND status='waiting_approval'", (row["step_id"],))
                db.execute("UPDATE tasks SET status='failed',updated_at=? "
                           "WHERE id=? AND status='waiting_approval'", (now, row["task_id"]))
                expired = True
            else:
                if (
                    row["task_id"] != task_id or row["step_id"] != step_id
                    or row["tool_name"] != tool_name or row["risk"] != risk.value
                    or row["arguments_json"] != json.dumps(
                        arguments, sort_keys=True, ensure_ascii=False, allow_nan=False
                    )
                    or row["action_digest"] != digest
                ):
                    raise ApprovalError("Approval does not match this exact action")
                step = db.execute(
                    "SELECT status,tool_name,arguments_json,risk FROM task_steps WHERE id=? AND task_id=?",
                    (step_id, task_id),
                ).fetchone()
                if (
                    step is None or step["status"] != "waiting_approval"
                    or step["tool_name"] != tool_name or step["arguments_json"] != row["arguments_json"]
                    or step["risk"] != risk.value
                ):
                    raise ApprovalError("Persisted task step no longer matches approval")
                cursor = db.execute(
                    "UPDATE approvals SET status='consumed',consumed_at=? WHERE id=? AND status='approved'",
                    (now, approval_id),
                )
                if cursor.rowcount != 1:
                    raise ApprovalError("Approval was already consumed")
                db.execute(
                    "INSERT INTO audit_events(task_id,event,details,created_at) VALUES(?,?,?,?)",
                    (task_id, "approval.consumed",
                     json.dumps({"approval_id": approval_id, "step_id": step_id,
                                 "action_digest": digest}), now),
                )
        if expired:
            raise ApprovalError("Approval request has expired")
        return True
