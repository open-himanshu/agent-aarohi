"""CLI integration tests for task planning, approvals and audit inspection."""
import json

from aarohi.cli import main
from aarohi.database import connect
from aarohi.queue import JobQueue


def test_cli_run_uses_restricted_queue_and_safe_fallback(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    task_id = "not-yet-created"
    # An unrelated application job must remain queued when Aarohi runs a task.
    queue = JobQueue(tmp_path / "storage" / "aarohi.db")
    unrelated = queue.enqueue("other.application.handler", {"x":1})
    assert main(["submit","Inspect the goal safely"]) == 0
    submitted = capsys.readouterr().out.strip()
    task_id = submitted.split(": ",1)[1]

    assert main(["run",task_id]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["worker"]["status"] == "succeeded"
    with connect(tmp_path / "storage" / "aarohi.db") as db:
        assert db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()[0] == "completed"
        assert db.execute("SELECT status FROM jobs WHERE id=?", (queue.list_jobs()[0]["id"],)).fetchone()[0] == "succeeded"
        assert db.execute("SELECT status FROM jobs WHERE id=?", (unrelated,)).fetchone()[0] == "queued"


def test_cli_tools_and_audit_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    assert main(["tools"]) == 0
    tools = json.loads(capsys.readouterr().out)
    assert any(item["name"] == "filesystem.delete" and item["risk"] == "destructive" for item in tools)
    assert main(["submit","Audit me"]) == 0
    task_id = capsys.readouterr().out.strip().split(": ",1)[1]
    assert main(["audit",task_id]) == 0
    events = json.loads(capsys.readouterr().out)
    assert events[0]["event"] == "task.submitted"


def test_cli_approval_commands_list_and_reject_unknown(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    assert main(["approvals","list"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert main(["approvals","approve","missing"]) == 2
    assert "not found" in capsys.readouterr().err.lower()


def test_cli_executor_passes_internal_tool_to_local_provider(tmp_path, monkeypatch):
    from aarohi.cli import _task_executor
    from aarohi.config import load_settings

    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("AAROHI_OLLAMA_MODEL", "mistral:latest")
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    executor = _task_executor(settings)
    catalogue = {item["name"] for item in executor.planner.provider.tools}
    assert "planning.capture_goal" in catalogue
    assert "filesystem.list" in catalogue


def test_cli_understand_reports_clarification_without_creating_task(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    assert main(["understand", "Clean", "my", "laptop"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["requires_clarification"] is True
    assert "ambiguous_scope_or_reference" in result["risk_flags"]
    assert "possibly_out_of_scope_physical_action" in result["risk_flags"]
    assert result["clarification_question"]
    assert main(["tasks"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_cli_discover_reports_supported_and_unsupported_goals(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    assert main(["discover", "List", "files", "in", "workspace"]) == 0
    supported = json.loads(capsys.readouterr().out)
    assert supported["supported"] is True
    assert supported["tools"][0]["name"] == "filesystem.list"

    assert main(["discover", "Book", "a", "flight", "to", "London"]) == 0
    unsupported = json.loads(capsys.readouterr().out)
    assert unsupported["supported"] is False
    assert unsupported["tools"] == []


def test_cli_plan_marks_unsupported_goal_failed_not_completed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    assert main(["submit", "Book", "a", "flight", "to", "London"]) == 0
    task_id = capsys.readouterr().out.strip().split(": ", 1)[1]
    assert main(["plan", task_id]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "unsupported"
    assert result["unsupported"] is True
    assert main(["show", task_id]) == 0
    task = json.loads(capsys.readouterr().out)
    assert task["status"] == "failed"


def test_cli_do_clarifies_before_creating_a_task(tmp_path, monkeypatch, capsys):
    from aarohi.agent.runtime import AgentRuntime

    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    monkeypatch.setattr("aarohi.cli._task_executor", lambda settings: (_ for _ in ()).throw(
        AssertionError("Executor must not be built before clarification")
    ))
    assert main(["do", "Clean", "my", "laptop", "--run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "needs_clarification"
    assert AgentRuntime(tmp_path / "storage" / "aarohi.db").list_tasks() == []


def test_cli_do_previews_plan_without_executing_it(tmp_path, monkeypatch, capsys):
    from aarohi.agent.executor import TaskExecutor
    from aarohi.agent.understanding import HybridGoalUnderstander
    from aarohi.security.policy import Risk
    from aarohi.tools.filesystem import build_filesystem_registry
    from aarohi.tools.registry import ToolSpec

    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    monkeypatch.setattr("aarohi.cli._goal_understander", lambda settings: HybridGoalUnderstander())

    def build_executor(settings):
        registry, filesystem = build_filesystem_registry(settings.workspace)
        registry.register(ToolSpec(
            "planning.capture_goal", "Capture a goal", Risk.READ,
            lambda goal: {"captured": True}, {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        ))

        class Provider:
            def propose(self, goal, context):
                return {
                    "version": 1, "goal": goal, "rationale": "Create the requested folder.",
                    "steps": [{
                        "step_id": "create", "description": "Create reports folder.",
                        "tool_name": "filesystem.create_folder", "arguments": {"path": "reports"},
                        "expected_result": "The reports folder exists.",
                    }],
                }

        return TaskExecutor(settings.database_path, settings.workspace, registry, filesystem, Provider())

    monkeypatch.setattr("aarohi.cli._task_executor", build_executor)
    assert main(["do", "Create", "a", "folder", "in", "the", "workspace"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "previewed"
    assert result["execution_started"] is False
    assert not (tmp_path / "workspace" / "reports").exists()


def test_cli_do_runs_after_preview_and_requests_inline_sensitive_approval(tmp_path, monkeypatch, capsys):
    from aarohi.agent.executor import TaskExecutor
    from aarohi.agent.understanding import HybridGoalUnderstander
    from aarohi.security.policy import Risk
    from aarohi.tools.filesystem import build_filesystem_registry
    from aarohi.tools.registry import ToolSpec

    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    monkeypatch.setattr("aarohi.cli._goal_understander", lambda settings: HybridGoalUnderstander())
    monkeypatch.setattr("builtins.input", lambda prompt: "APPROVE")

    def build_executor(settings):
        registry, filesystem = build_filesystem_registry(settings.workspace)
        registry.register(ToolSpec(
            "planning.capture_goal", "Capture a goal", Risk.READ,
            lambda goal: {"captured": True}, {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        ))

        class Provider:
            def propose(self, goal, context):
                return {
                    "version": 1, "goal": goal, "rationale": "Create the requested folder.",
                    "steps": [{
                        "step_id": "create", "description": "Create reports folder.",
                        "tool_name": "filesystem.create_folder", "arguments": {"path": "reports"},
                        "expected_result": "The reports folder exists.",
                    }],
                }

        return TaskExecutor(settings.database_path, settings.workspace, registry, filesystem, Provider())

    monkeypatch.setattr("aarohi.cli._task_executor", build_executor)
    assert main(["do", "Create", "a", "folder", "in", "the", "workspace", "--run"]) == 0
    output = capsys.readouterr().out
    result = json.loads(output[output.rfind("{\n  \"task_id\""):])
    assert result["status"] == "completed"
    assert result["execution_started"] is True
    assert (tmp_path / "workspace" / "reports").is_dir()
    assert "Sensitive action requires your approval" in output


def test_cli_do_executes_read_only_plan_when_run_is_requested(tmp_path, monkeypatch, capsys):
    from aarohi.agent.executor import TaskExecutor
    from aarohi.agent.understanding import HybridGoalUnderstander
    from aarohi.security.policy import Risk
    from aarohi.tools.filesystem import build_filesystem_registry
    from aarohi.tools.registry import ToolSpec

    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    monkeypatch.setenv("AAROHI_LOG_LEVEL", "CRITICAL")
    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    monkeypatch.setattr("aarohi.cli._goal_understander", lambda settings: HybridGoalUnderstander())

    def build_executor(settings):
        registry, filesystem = build_filesystem_registry(settings.workspace)
        registry.register(ToolSpec(
            "planning.capture_goal", "Capture a goal", Risk.READ,
            lambda goal: {"captured": True}, {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        ))

        class Provider:
            def propose(self, goal, context):
                return {
                    "version": 1, "goal": goal, "rationale": "List workspace entries.",
                    "steps": [{
                        "step_id": "list", "description": "List workspace entries.",
                        "tool_name": "filesystem.list", "arguments": {"path": ".", "limit": 5},
                        "expected_result": "Workspace entries are returned.",
                    }],
                }

        return TaskExecutor(settings.database_path, settings.workspace, registry, filesystem, Provider())

    monkeypatch.setattr("aarohi.cli._task_executor", build_executor)
    assert main(["do", "List", "files", "in", "workspace", "--run"]) == 0
    output = capsys.readouterr().out
    result = json.loads(output[output.rfind("{\n  \"task_id\""):])
    assert result["status"] == "completed"
    assert result["execution"]["steps"][0]["status"] == "completed"
