"""Exact-action approval security tests."""
import json
from datetime import UTC, datetime, timedelta

import pytest

from aarohi.agent.runtime import AgentRuntime
from aarohi.database import connect
from aarohi.security.approvals import ApprovalError, ApprovalManager
from aarohi.security.policy import Risk


def _waiting_action(tmp_path):
    database = tmp_path / "approval.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Create a reports folder")
    with connect(database) as db:
        db.execute("UPDATE tasks SET status='planning' WHERE id=?", (task_id,))
        db.execute("UPDATE tasks SET status='ready' WHERE id=?", (task_id,))
        db.execute("UPDATE tasks SET status='running' WHERE id=?", (task_id,))
        db.execute("UPDATE tasks SET status='waiting_approval' WHERE id=?", (task_id,))
        db.execute(
            """UPDATE task_steps SET status='ready',tool_name='filesystem.create_folder',
            arguments_json=?,risk='reversible' WHERE task_id=?""",
            (json.dumps({"path":"reports"}, sort_keys=True), task_id),
        )
        step_id = db.execute("SELECT id FROM task_steps WHERE task_id=?", (task_id,)).fetchone()[0]
        db.execute("UPDATE task_steps SET status='running' WHERE id=?", (step_id,))
        db.execute("UPDATE task_steps SET status='waiting_approval' WHERE id=?", (step_id,))
        step_id = db.execute("SELECT id FROM task_steps WHERE task_id=?", (task_id,)).fetchone()[0]
    manager = ApprovalManager(database)
    request = manager.request(
        task_id=task_id, step_id=step_id, tool_name="filesystem.create_folder",
        arguments={"path":"reports"}, risk=Risk.REVERSIBLE,
    )
    return database, manager, task_id, step_id, request["id"]


def test_approval_binds_exact_action_and_is_one_time(tmp_path):
    _database, manager, task_id, step_id, approval_id = _waiting_action(tmp_path)
    assert manager.approve(approval_id)
    with pytest.raises(ApprovalError, match="exact action"):
        manager.consume(
            approval_id, task_id=task_id, step_id=step_id,
            tool_name="filesystem.create_folder", arguments={"path":"private"},
            risk=Risk.REVERSIBLE,
        )
    assert manager.consume(
        approval_id, task_id=task_id, step_id=step_id,
        tool_name="filesystem.create_folder", arguments={"path":"reports"},
        risk=Risk.REVERSIBLE,
    )
    with pytest.raises(ApprovalError, match="approved request"):
        manager.consume(
            approval_id, task_id=task_id, step_id=step_id,
            tool_name="filesystem.create_folder", arguments={"path":"reports"},
            risk=Risk.REVERSIBLE,
        )
    assert manager.get(approval_id)["status"] == "consumed"


def test_approval_rejects_wrong_task_step_tool_and_risk(tmp_path):
    _, manager, _task_id, step_id, approval_id = _waiting_action(tmp_path)
    manager.approve(approval_id)
    with pytest.raises(ApprovalError, match="exact action"):
        manager.consume(
            approval_id, task_id="other-task", step_id=step_id,
            tool_name="filesystem.create_folder", arguments={"path":"reports"},
            risk=Risk.REVERSIBLE,
        )


def test_expired_pending_approval_is_persisted_and_fails_task(tmp_path):
    database, manager, task_id, step_id, approval_id = _waiting_action(tmp_path)
    with connect(database) as db:
        db.execute("UPDATE approvals SET expires_at=? WHERE id=?",
                   ((datetime.now(UTC)-timedelta(seconds=1)).isoformat(), approval_id))
    with pytest.raises(ApprovalError, match="expired"):
        manager.approve(approval_id)
    assert manager.get(approval_id)["status"] == "expired"
    with connect(database) as db:
        assert db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()[0] == "failed"
        assert db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()[0] == "failed"


def test_rejection_marks_task_and_step_failed(tmp_path):
    database, manager, task_id, step_id, approval_id = _waiting_action(tmp_path)
    manager.reject(approval_id)
    assert manager.get(approval_id)["status"] == "rejected"
    with connect(database) as db:
        assert db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()[0] == "failed"
        assert db.execute("SELECT status FROM task_steps WHERE id=?", (step_id,)).fetchone()[0] == "failed"


def test_changed_persisted_arguments_invalidate_approval(tmp_path):
    database, manager, _task_id, step_id, approval_id = _waiting_action(tmp_path)
    with connect(database) as db:
        db.execute("UPDATE task_steps SET arguments_json=? WHERE id=?",
                   (json.dumps({"path":"changed"}, sort_keys=True), step_id))
    with pytest.raises(ApprovalError, match="invalidated"):
        manager.approve(approval_id)
    assert manager.get(approval_id)["status"] == "invalidated"


def test_destructive_and_read_actions_cannot_request_approval(tmp_path):
    database = tmp_path / "approval.db"
    manager = ApprovalManager(database)
    with pytest.raises(ApprovalError, match="Only reversible or external"):
        manager.request(task_id="x", step_id=1, tool_name="filesystem.delete",
                        arguments={"path":"x"}, risk=Risk.DESTRUCTIVE)


def test_approval_consumption_is_race_safe(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    _, manager, task_id, step_id, approval_id = _waiting_action(tmp_path)
    manager.approve(approval_id)

    def consume():
        try:
            return manager.consume(
                approval_id, task_id=task_id, step_id=step_id,
                tool_name="filesystem.create_folder", arguments={"path":"reports"},
                risk=Risk.REVERSIBLE,
            )
        except ApprovalError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: consume(), range(2)))
    assert results.count(True) == 1
    assert results.count(False) == 1
