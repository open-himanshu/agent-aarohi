"""Sequential execution, approval gating and restart recovery tests."""
from __future__ import annotations

from aarohi.agent.executor import TaskExecutor
from aarohi.agent.runtime import AgentRuntime
from aarohi.database import connect
from aarohi.security.policy import Risk
from aarohi.tools.filesystem import build_filesystem_registry


class StaticProvider:
    def __init__(self, steps):
        self.steps = steps

    def propose(self, goal, context):
        return {"version":1, "goal":goal, "rationale":"Test-only fixed plan.", "steps":self.steps}


def _step(step_id, tool, arguments, description="Execute test action"):
    return {"step_id":step_id,"description":description,"tool_name":tool,
            "arguments":arguments,"expected_result":"Postcondition is verified."}


def _setup(tmp_path, steps):
    database = tmp_path / "aarohi.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    goal_by_tool = {
        "filesystem.list": "List files in the workspace",
        "filesystem.read": "Read a file in the workspace",
        "filesystem.search": "Search text in workspace files",
        "filesystem.create_folder": "Create a folder in the workspace",
        "filesystem.move": "Move a file in the workspace",
        "filesystem.rename": "Rename a file in the workspace",
        "filesystem.edit": "Create a text file in the workspace",
    }
    goal = goal_by_tool.get(steps[0]["tool_name"], "Capture goal")
    task_id = runtime.submit(goal)
    registry, filesystem = build_filesystem_registry(workspace)
    executor = TaskExecutor(database, workspace, registry, filesystem, StaticProvider(steps))
    return database, workspace, runtime, task_id, executor, filesystem


def test_reversible_step_waits_for_exact_approval_then_executes(tmp_path):
    steps = [_step("make-folder","filesystem.create_folder",{"path":"reports"})]
    _database, workspace, runtime, task_id, executor, _filesystem = _setup(tmp_path, steps)

    result = executor.run_task(task_id)
    assert result["status"] == "waiting_approval"
    approval_id = result["approval"]["approval_id"]
    assert not (workspace / "reports").exists()
    assert runtime.get_task(task_id)["status"] == "waiting_approval"

    executor.approvals.approve(approval_id)
    completed = executor.run_task(task_id)
    assert completed["status"] == "completed"
    assert (workspace / "reports").is_dir()
    task = runtime.get_task(task_id)
    assert task["status"] == "completed"


def test_read_only_step_runs_without_approval(tmp_path):
    steps = [_step("list-root","filesystem.list",{"path":".","limit":10})]
    _, _, runtime, task_id, executor, _ = _setup(tmp_path, steps)
    result = executor.run_task(task_id)
    assert result["status"] == "completed"
    assert runtime.get_task(task_id)["status"] == "completed"
    assert executor.approvals.list(task_id=task_id) == []


def test_rejected_action_does_not_execute_and_fails_task(tmp_path):
    steps = [_step("make-folder","filesystem.create_folder",{"path":"private"})]
    _database, workspace, runtime, task_id, executor, _ = _setup(tmp_path, steps)
    result = executor.run_task(task_id)
    executor.approvals.reject(result["approval"]["approval_id"])
    assert not (workspace / "private").exists()
    assert runtime.get_task(task_id)["status"] == "failed"


def test_deterministic_fallback_is_safe_and_persisted(tmp_path):
    database = tmp_path / "aarohi.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("A goal without a configured AI planner")
    registry, filesystem = build_filesystem_registry(tmp_path / "workspace")
    executor = TaskExecutor(database, tmp_path / "workspace", registry, filesystem)
    planned = executor.plan_task(task_id)
    assert planned["used_fallback"] is True
    assert planned["plan"]["steps"][0]["tool_name"] == "planning.capture_goal"
    assert executor.run_task(task_id)["status"] == "completed"


def test_plan_versions_preserve_previous_approval_audit(tmp_path):
    steps = [_step("make-folder","filesystem.create_folder",{"path":"reports"})]
    database, _, _runtime, task_id, executor, _ = _setup(tmp_path, steps)
    result = executor.run_task(task_id)
    approval_id = result["approval"]["approval_id"]
    executor.approvals.reject(approval_id)
    with connect(database) as db:
        before = db.execute("SELECT COUNT(*) FROM approvals WHERE id=?", (approval_id,)).fetchone()[0]
    executor.plan_task(task_id)
    with connect(database) as db:
        after = db.execute("SELECT COUNT(*) FROM approvals WHERE id=?", (approval_id,)).fetchone()[0]
        versions = [row[0] for row in db.execute(
            "SELECT DISTINCT plan_version FROM task_steps WHERE task_id=? ORDER BY plan_version",
            (task_id,),
        )]
    assert before == after == 1
    assert versions == [0, 1, 2]


def test_task_cancellation_is_persisted(tmp_path):
    _, _, runtime, task_id, executor, _ = _setup(tmp_path, [
        _step("read-root","filesystem.list",{"path":".","limit":5})
    ])
    assert executor.cancel_task(task_id)
    assert runtime.get_task(task_id)["status"] == "cancelled"


def test_mutating_step_recovers_after_crash_between_side_effect_and_result_save(tmp_path):
    from aarohi.agent.verification import capture_post_identity, checkpoint

    steps = [_step("make-folder","filesystem.create_folder",{"path":"recover"})]
    database, workspace, runtime, task_id, executor, filesystem = _setup(tmp_path, steps)
    executor.plan_task(task_id)
    waiting = executor.run_task(task_id)
    approval_id = waiting["approval"]["approval_id"]
    executor.approvals.approve(approval_id)

    with connect(database) as db:
        step = db.execute(
            "SELECT * FROM task_steps WHERE task_id=? AND plan_version=1", (task_id,)
        ).fetchone()
        step_id = step["id"]
        args = {"path":"recover"}
        saved = checkpoint(filesystem, "filesystem.create_folder", args)
    executor.approvals.consume(
        approval_id, task_id=task_id, step_id=step_id,
        tool_name="filesystem.create_folder", arguments=args, risk=Risk.REVERSIBLE,
    )
    with connect(database) as db:
        db.execute("UPDATE tasks SET status='running' WHERE id=?", (task_id,))
        db.execute("UPDATE task_steps SET status='running',checkpoint_json=? WHERE id=?",
                   (__import__("json").dumps(saved), step_id))
    filesystem.create_folder("recover")
    saved = capture_post_identity(filesystem, "filesystem.create_folder", args, saved)
    with connect(database) as db:
        db.execute("UPDATE task_steps SET checkpoint_json=? WHERE id=?",
                   (__import__("json").dumps(saved), step_id))
    # Process stops after the post-operation identity is durable but before result persistence.

    recovered = executor.run_task(task_id)
    assert recovered["status"] == "completed"
    assert runtime.get_task(task_id)["status"] == "completed"
    assert (workspace / "recover").is_dir()


def test_plan_rejects_secret_arguments_before_database_persistence(tmp_path):
    steps = [_step("create-secret","filesystem.edit",{
        "path":"notes.txt","content":"password=hunter2"
    })]
    database, _, runtime, task_id, executor, _ = _setup(tmp_path, steps)
    import pytest
    with pytest.raises(ValueError, match="sensitive arguments"):
        executor.plan_task(task_id)
    assert runtime.get_task(task_id)["status"] == "failed"
    with connect(database) as db:
        rows = db.execute("SELECT arguments_json FROM task_steps WHERE task_id=?", (task_id,)).fetchall()
    assert all("hunter2" not in row["arguments_json"] for row in rows)


def test_task_audit_records_tool_invocation_and_verification(tmp_path):
    database = tmp_path / "audit.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Capture this goal")
    registry, filesystem = build_filesystem_registry(tmp_path / "workspace")
    executor = TaskExecutor(database, tmp_path / "workspace", registry, filesystem)
    assert executor.run_task(task_id)["status"] == "completed"
    with connect(database) as db:
        events = [row[0] for row in db.execute(
            "SELECT event FROM audit_events WHERE task_id=?", (task_id,)
        )]
    assert "plan.created" in events
    assert "tool.invocation_started" in events
    assert "tool.invocation_completed" in events
    assert "step.verified" in events
    assert "task.completed" in events


def test_cancel_invalidates_pending_approval_and_prevents_resume(tmp_path):
    steps = [_step("make-folder","filesystem.create_folder",{"path":"cancelled"})]
    _database, workspace, runtime, task_id, executor, _ = _setup(tmp_path, steps)
    result = executor.run_task(task_id)
    approval_id = result["approval"]["approval_id"]
    assert executor.cancel_task(task_id)
    assert executor.approvals.get(approval_id)["status"] == "invalidated"
    assert runtime.get_task(task_id)["status"] == "cancelled"
    assert not (workspace / "cancelled").exists()


def test_failed_move_is_compensated_before_task_failure(tmp_path):
    import pytest

    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "rollback.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Move a file but simulate a handler failure")
    filesystem = WorkspaceFilesystem(workspace)
    (filesystem.root / "before.txt").write_text("original", encoding="utf-8")

    def move_then_fail(source, destination):
        filesystem.move(source, destination)
        raise RuntimeError("simulated failure after filesystem side effect")

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.move", "Test-only move handler", Risk.REVERSIBLE,
        move_then_fail, {"source":str,"destination":str}, frozenset({"source","destination"}),
    ))
    provider = StaticProvider([
        _step("move-file","filesystem.move",{"source":"before.txt","destination":"after.txt"})
    ])
    executor = TaskExecutor(database, workspace, registry, filesystem, provider)
    waiting = executor.run_task(task_id)
    executor.approvals.approve(waiting["approval"]["approval_id"])
    with pytest.raises(RuntimeError, match="simulated failure"):
        executor.run_task(task_id)
    assert (workspace / "before.txt").read_text(encoding="utf-8") == "original"
    assert not (workspace / "after.txt").exists()
    assert runtime.get_task(task_id)["status"] == "failed"
    with connect(database) as db:
        events = [row[0] for row in db.execute(
            "SELECT event FROM audit_events WHERE task_id=?", (task_id,)
        )]
    assert "step.rollback_completed" in events


def test_uncertain_interrupted_mutation_fails_closed_without_retry(tmp_path):
    import pytest

    from aarohi.agent.verification import checkpoint

    steps = [_step("make-folder","filesystem.create_folder",{"path":"not-created"})]
    database, workspace, runtime, task_id, executor, filesystem = _setup(tmp_path, steps)
    executor.plan_task(task_id)
    waiting = executor.run_task(task_id)
    approval_id = waiting["approval"]["approval_id"]
    executor.approvals.approve(approval_id)
    with connect(database) as db:
        step_id = db.execute(
            "SELECT id FROM task_steps WHERE task_id=? AND plan_version=1", (task_id,)
        ).fetchone()[0]
    executor.approvals.consume(
        approval_id, task_id=task_id, step_id=step_id,
        tool_name="filesystem.create_folder", arguments={"path":"not-created"},
        risk=Risk.REVERSIBLE,
    )
    saved = checkpoint(filesystem, "filesystem.create_folder", {"path":"not-created"})
    with connect(database) as db:
        db.execute("UPDATE tasks SET status='running' WHERE id=?", (task_id,))
        db.execute("UPDATE task_steps SET status='running',checkpoint_json=? WHERE id=?",
                   (__import__("json").dumps(saved), step_id))
    filesystem.create_folder("not-created")  # Side effect exists, but ownership evidence was not persisted.
    with pytest.raises(RuntimeError, match="uncertain outcome"):
        executor.run_task(task_id)
    assert (workspace / "not-created").is_dir()
    assert runtime.get_task(task_id)["status"] == "failed"


def test_failed_folder_handler_leaves_uncertain_directory_for_manual_review(tmp_path):
    import pytest

    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "uncertain-folder.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Simulate uncertain folder creation")
    filesystem = WorkspaceFilesystem(workspace)

    def create_then_fail(path):
        filesystem.create_folder(path)
        raise RuntimeError("handler stopped before ownership evidence was saved")

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.create_folder", "Test-only folder handler", Risk.REVERSIBLE,
        create_then_fail, {"path":str}, frozenset({"path"}),
    ))
    executor = TaskExecutor(
        database, workspace, registry, filesystem,
        StaticProvider([_step("folder","filesystem.create_folder",{"path":"manual-review"})]),
    )
    waiting = executor.run_task(task_id)
    executor.approvals.approve(waiting["approval"]["approval_id"])
    with pytest.raises(RuntimeError, match="handler stopped"):
        executor.run_task(task_id)
    assert (workspace / "manual-review").is_dir()
    assert runtime.get_task(task_id)["status"] == "failed"
    with connect(database) as db:
        events = [row[0] for row in db.execute(
            "SELECT event FROM audit_events WHERE task_id=?", (task_id,)
        )]
    assert "step.rollback_failed" in events


def test_cancellation_during_sync_handler_finishes_only_current_step(tmp_path):
    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "cancel-running.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Cancel while a synchronous read handler is running")
    filesystem = WorkspaceFilesystem(workspace)
    executor_ref = {}

    def cancel_during_read(path, limit):
        assert executor_ref["executor"].cancel_task(task_id)
        return []

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "Test-only cancellable read", Risk.READ,
        cancel_during_read, {"path":str,"limit":int}, frozenset({"path"}),
    ))
    executor = TaskExecutor(
        database, workspace, registry, filesystem,
        StaticProvider([
            _step("read","filesystem.list",{"path":".","limit":5}),
            _step("should-not-run","filesystem.list",{"path":".","limit":5}),
        ]),
    )
    executor_ref["executor"] = executor
    result = executor.run_task(task_id)
    assert result["status"] == "cancelled"
    task = runtime.get_task(task_id)
    assert task["status"] == "cancelled"
    current = [step for step in task["steps"] if step["plan_version"] == 1]
    assert current[0]["status"] == "completed"
    assert current[1]["status"] == "cancelled"


def test_read_only_timeout_is_retried_once_then_verified(tmp_path):
    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "read-retry.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Read a file in the workspace")
    filesystem = WorkspaceFilesystem(workspace)
    calls = 0

    def flaky_list(path, limit):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutError("temporary read timeout")
        return []

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "Test-only read handler", Risk.READ,
        flaky_list, {"path": str, "limit": int}, frozenset({"path", "limit"}),
    ))
    executor = TaskExecutor(
        database, workspace, registry, filesystem,
        StaticProvider([_step("list", "filesystem.list", {"path": ".", "limit": 10})]),
    )
    result = executor.run_task(task_id)
    assert result["status"] == "completed"
    assert calls == 2
    with connect(database) as db:
        events = [row["event"] for row in db.execute(
            "SELECT event FROM audit_events WHERE task_id=?", (task_id,)
        )]
    assert events.count("step.retry_scheduled") == 1


def test_repeated_read_timeout_stops_task_and_does_not_run_later_steps(tmp_path):
    import pytest

    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "read-retry-fail.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Read a file in the workspace")
    filesystem = WorkspaceFilesystem(workspace)
    calls = 0
    later_calls = 0

    def always_timeout(path, limit):
        nonlocal calls
        calls += 1
        raise TimeoutError("temporary read timeout")

    def later_read(path, limit):
        nonlocal later_calls
        later_calls += 1
        return []

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "Test-only read handler", Risk.READ,
        always_timeout, {"path": str, "limit": int}, frozenset({"path", "limit"}),
    ))
    registry.register(ToolSpec(
        "filesystem.read", "Test-only later read handler", Risk.READ,
        later_read, {"path": str}, frozenset({"path"}),
    ))
    executor = TaskExecutor(
        database, workspace, registry, filesystem,
        StaticProvider([
            _step("first", "filesystem.list", {"path": ".", "limit": 10}),
            _step("second", "filesystem.read", {"path": "notes.txt"}),
        ]),
    )
    with pytest.raises(TimeoutError):
        executor.run_task(task_id)
    assert calls == 2
    assert later_calls == 0
    assert runtime.get_task(task_id)["status"] == "failed"


def test_run_task_returns_unsupported_instead_of_attempting_execution(tmp_path):
    database = tmp_path / "unsupported-run.db"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Book a flight to London")
    registry, filesystem = build_filesystem_registry(tmp_path / "workspace")
    executor = TaskExecutor(database, tmp_path / "workspace", registry, filesystem)
    result = executor.run_task(task_id)
    assert result["status"] == "unsupported"
    assert result["unsupported"] is True
    assert runtime.get_task(task_id)["status"] == "failed"


def test_read_retry_budget_survives_restart_and_prevents_third_invocation(tmp_path):
    import json

    import pytest

    from aarohi.tools.filesystem import WorkspaceFilesystem
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    database = tmp_path / "read-retry-resume.db"
    workspace = tmp_path / "workspace"
    runtime = AgentRuntime(database)
    task_id = runtime.submit("Read a file in the workspace")
    filesystem = WorkspaceFilesystem(workspace)
    calls = 0

    def should_not_run(path, limit):
        nonlocal calls
        calls += 1
        raise TimeoutError("must not exceed persisted attempt budget")

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "Test-only read handler", Risk.READ,
        should_not_run, {"path": str, "limit": int}, frozenset({"path", "limit"}),
    ))
    executor = TaskExecutor(
        database, workspace, registry, filesystem,
        StaticProvider([_step("list", "filesystem.list", {"path": ".", "limit": 10})]),
    )
    executor.plan_task(task_id)
    with connect(database) as db:
        step = db.execute(
            "SELECT id FROM task_steps WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,)
        ).fetchone()
        step_id = step["id"]
    from aarohi.database import transaction
    with transaction(database) as transaction_db:
        executor._task_transition(transaction_db, task_id, "running")
        executor._step_transition(transaction_db, task_id, step_id, "ready")
        executor._step_transition(transaction_db, task_id, step_id, "running")
        for _ in range(2):
            transaction_db.execute(
                "INSERT INTO audit_events(task_id,event,details,created_at) VALUES(?,?,?,?)",
                (task_id, "tool.invocation_started",
                 json.dumps({"step_id": step_id, "tool_name": "filesystem.list"}), "2026-11-21T00:00:00+00:00"),
            )
    with pytest.raises(RuntimeError, match="exhausted its persisted retry budget"):
        executor.run_task(task_id)
    assert calls == 0
    assert runtime.get_task(task_id)["status"] == "failed"
