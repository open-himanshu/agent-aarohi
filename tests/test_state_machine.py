import sqlite3

import pytest

from aarohi.agent.runtime import AgentRuntime
from aarohi.agent.state_machine import InvalidTransitionError
from aarohi.database import connect, initialise


def test_task_lifecycle_and_audit_are_persistent(tmp_path):
    database = tmp_path / "tasks.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Organise a test workspace")

    assert runtime.transition_task(task_id, "planning")["status"] == "planning"
    assert runtime.transition_task(
        task_id, "ready", expected_status="planning"
    )["status"] == "ready"
    assert runtime.transition_task(task_id, "running")["status"] == "running"
    assert runtime.transition_task(task_id, "completed")["status"] == "completed"
    assert AgentRuntime(database).get_task(task_id)["status"] == "completed"

    with connect(database) as db:
        events = db.execute(
            "SELECT event FROM audit_events WHERE task_id=? ORDER BY id", (task_id,)
        ).fetchall()
    assert [row["event"] for row in events][-4:] == [
        "task.status_changed", "task.status_changed", "task.status_changed",
        "task.status_changed",
    ]


def test_invalid_task_transition_is_rejected_without_mutation(tmp_path):
    runtime = AgentRuntime(tmp_path / "tasks.db")
    task_id = runtime.submit("Do not skip planning")

    with pytest.raises(InvalidTransitionError, match="not allowed"):
        runtime.transition_task(task_id, "completed")

    assert runtime.get_task(task_id)["status"] == "planned"


def test_expected_status_prevents_stale_transition(tmp_path):
    runtime = AgentRuntime(tmp_path / "tasks.db")
    task_id = runtime.submit("Check optimistic transition")
    runtime.transition_task(task_id, "planning")

    with pytest.raises(ValueError, match="status changed"):
        runtime.transition_task(task_id, "ready", expected_status="planned")

    assert runtime.get_task(task_id)["status"] == "planning"


def test_step_lifecycle_is_validated_and_persisted(tmp_path):
    database = tmp_path / "steps.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Run one bounded step")
    step_id = runtime.get_task(task_id)["steps"][0]["id"]

    runtime.transition_step(task_id, step_id, "ready")
    runtime.transition_step(task_id, step_id, "running")
    runtime.transition_step(task_id, step_id, "completed")
    assert AgentRuntime(database).get_task(task_id)["steps"][0]["status"] == "completed"

    with pytest.raises(InvalidTransitionError):
        runtime.transition_step(task_id, step_id, "running")


def test_database_triggers_reject_invalid_status_and_transition(tmp_path):
    database = tmp_path / "guards.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Database-level lifecycle guard")
    step_id = runtime.get_task(task_id)["steps"][0]["id"]

    with connect(database) as db:
        with pytest.raises(sqlite3.IntegrityError, match="invalid task status"):
            db.execute("UPDATE tasks SET status='unknown' WHERE id=?", (task_id,))
        with pytest.raises(sqlite3.IntegrityError, match="invalid task status transition"):
            db.execute("UPDATE tasks SET status='completed' WHERE id=?", (task_id,))
        with pytest.raises(sqlite3.IntegrityError, match="invalid task step status"):
            db.execute("UPDATE task_steps SET status='unknown' WHERE id=?", (step_id,))
        with pytest.raises(sqlite3.IntegrityError, match="invalid task step status transition"):
            db.execute("UPDATE task_steps SET status='completed' WHERE id=?", (step_id,))


def test_task_and_step_terminal_states_cannot_be_reopened(tmp_path):
    runtime = AgentRuntime(tmp_path / "terminal.db")
    task_id = runtime.submit("Terminal state")
    step_id = runtime.get_task(task_id)["steps"][0]["id"]
    runtime.transition_task(task_id, "cancelled")
    runtime.transition_step(task_id, step_id, "cancelled")

    with pytest.raises(InvalidTransitionError):
        runtime.transition_task(task_id, "planning")
    with pytest.raises(InvalidTransitionError):
        runtime.transition_step(task_id, step_id, "ready")


def test_migration_v5_installs_guards_and_preserves_existing_records(tmp_path):
    database = tmp_path / "migration.db"
    initialise(database)
    with connect(database) as db:
        db.execute(
            "INSERT INTO tasks (id,goal,status,created_at,updated_at) VALUES ('legacy', 'Existing task', 'planned', 't0', 't0')"
        )
        db.execute(
            "INSERT INTO task_steps(task_id, position, description, status) "
            "VALUES ('legacy', 1, 'Existing step', 'pending')"
        )
        db.execute("PRAGMA user_version = 4")

    initialise(database)
    with connect(database) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] >= 6
        assert db.execute("SELECT goal FROM tasks WHERE id='legacy'").fetchone()[0] == "Existing task"
        assert db.execute("SELECT status FROM task_steps WHERE task_id='legacy'").fetchone()[0] == "pending"
        assert db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_%_status_%'"
        ).fetchone()[0] == 4
