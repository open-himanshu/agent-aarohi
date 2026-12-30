import pytest

from aarohi.agent.planner import (
    HybridPlanner,
    PlanValidationError,
    validate_plan,
)
from aarohi.security.policy import Risk
from aarohi.tools.registry import ToolRegistry, ToolSpec


def capture_goal(*, goal: str) -> dict[str, str]:
    return {"captured_goal": goal}


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ToolSpec(
        "planning.capture_goal", "Capture a goal for later planning", Risk.READ, capture_goal,
        {"goal": str}, frozenset({"goal"}),
    ))
    return registry


def valid_plan(goal="Inspect a test folder"):
    return {
        "version": 1,
        "goal": goal,
        "rationale": "Start by identifying the bounded goal.",
        "steps": [{
            "step_id": "step-1",
            "description": "Capture the requested goal.",
            "tool_name": "planning.capture_goal",
            "arguments": {"goal": goal},
            "expected_result": "The goal is captured without changing files.",
        }],
    }


class StaticProvider:
    def __init__(self, response):
        self.response = response

    def propose(self, goal, context):
        return self.response


def test_provider_plan_is_validated_and_returned():
    goal = "Inspect a test folder"
    result = HybridPlanner(make_registry(), StaticProvider(valid_plan(goal))).create_plan(goal)

    assert not result.used_fallback
    assert result.plan.source == "provider"
    assert result.plan.steps[0].tool_name == "planning.capture_goal"
    assert result.plan.to_dict()["version"] == 1


def test_no_provider_uses_deterministic_fallback():
    result = HybridPlanner(make_registry()).create_plan("Prepare a report")

    assert result.used_fallback
    assert result.plan.source == "deterministic"
    assert result.plan.steps[0].tool_name == "planning.capture_goal"
    assert result.provider_error is None


def test_malformed_provider_output_falls_back():
    result = HybridPlanner(make_registry(), StaticProvider({"steps": "run anything"})).create_plan(
        "Prepare a report"
    )

    assert result.used_fallback
    assert "PlanValidationError" in result.provider_error
    assert result.plan.source == "deterministic"


def test_provider_exception_falls_back():
    class BrokenProvider:
        def propose(self, goal, context):
            raise TimeoutError("provider unavailable")

    result = HybridPlanner(make_registry(), BrokenProvider()).create_plan("Prepare a report")
    assert result.used_fallback
    assert result.provider_error.startswith("TimeoutError")


@pytest.mark.parametrize("mutate", [
    lambda plan: plan.update(goal="different goal"),
    lambda plan: plan.update(version=2),
    lambda plan: plan.update(extra="unexpected"),
    lambda plan: plan.update(steps=[]),
    lambda plan: plan["steps"][0].update(tool_name="shell.run"),
    lambda plan: plan["steps"][0].update(step_id="bad id"),
    lambda plan: plan["steps"][0].update(arguments={"x": object()}),
    lambda plan: plan["steps"][0].update(unexpected=True),
])
def test_invalid_plan_is_rejected(mutate):
    plan = valid_plan()
    mutate(plan)
    with pytest.raises(PlanValidationError):
        validate_plan(plan, requested_goal="Inspect a test folder", registry=make_registry())


def test_duplicate_step_ids_are_rejected():
    plan = valid_plan()
    plan["steps"].append({**plan["steps"][0]})
    with pytest.raises(PlanValidationError, match="duplicate"):
        validate_plan(plan, requested_goal=plan["goal"], registry=make_registry())


def test_step_count_limit_is_enforced():
    plan = valid_plan()
    plan["steps"] = [
        {**plan["steps"][0], "step_id": f"step-{i}"} for i in range(21)
    ]
    with pytest.raises(PlanValidationError, match="1 to 20"):
        validate_plan(plan, requested_goal=plan["goal"], registry=make_registry())


def test_context_is_forwarded_to_provider():
    class ContextProvider:
        def propose(self, goal, context):
            assert context == [{"content": "approved project fact"}]
            return valid_plan(goal)

    result = HybridPlanner(make_registry(), ContextProvider()).create_plan(
        "Inspect a test folder", [{"content": "approved project fact"}]
    )
    assert not result.used_fallback



def test_planner_enforces_registered_tool_argument_schema():
    registry = make_registry()
    plan = valid_plan()
    plan["steps"][0]["arguments"] = {"goal": plan["goal"], "unexpected": "value"}

    with pytest.raises(PlanValidationError, match="registered tool contract"):
        validate_plan(plan, requested_goal=plan["goal"], registry=registry)


def test_hybrid_planner_retries_once_with_validation_feedback():
    goal = "Inspect a test folder"

    class CorrectingProvider:
        def __init__(self):
            self.calls = []

        def propose(self, requested_goal, context):
            self.calls.append(list(context))
            if len(self.calls) == 1:
                return {**valid_plan(requested_goal), "unexpected": "field"}
            assert context[-1]["type"] == "deterministic_validation_feedback"
            assert "Correct the rejected plan" in context[-1]["instruction"]
            return valid_plan(requested_goal)

    provider = CorrectingProvider()
    result = HybridPlanner(make_registry(), provider).create_plan(goal)
    assert not result.used_fallback
    assert result.plan.source == "provider"
    assert len(provider.calls) == 2


def test_hybrid_planner_stops_after_two_invalid_proposals():
    class AlwaysInvalidProvider:
        def __init__(self):
            self.calls = 0

        def propose(self, goal, context):
            self.calls += 1
            return {"not": "a plan"}

    provider = AlwaysInvalidProvider()
    result = HybridPlanner(make_registry(), provider).create_plan("Prepare a report")
    assert result.used_fallback
    assert provider.calls == 2
    assert result.plan.source == "deterministic"


def test_filesystem_plan_rejects_type_placeholder_path_and_accepts_root_default(tmp_path):
    from aarohi.tools.filesystem import build_filesystem_registry

    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    goal = "List files in the workspace"
    raw = {
        "version": 1,
        "goal": goal,
        "rationale": "Inspect the configured workspace.",
        "steps": [{
            "step_id": "list",
            "description": "List workspace entries.",
            "tool_name": "filesystem.list",
            "arguments": {"path": "str"},
            "expected_result": "Workspace entries are returned.",
        }],
    }
    with pytest.raises(PlanValidationError, match="registered tool contract"):
        validate_plan(raw, requested_goal=goal, registry=registry)

    raw["steps"][0]["arguments"] = {}
    validated = validate_plan(raw, requested_goal=goal, registry=registry)
    assert validated.steps[0].arguments == {"path": ".", "limit": 100}


def _filesystem_registry_with_capture_goal(tmp_path):
    from aarohi.tools.filesystem import build_filesystem_registry

    registry, _ = build_filesystem_registry(tmp_path / "workspace")
    registry.register(ToolSpec(
        "planning.capture_goal", "Capture a goal for later planning", Risk.READ,
        capture_goal, {"goal": str}, frozenset({"goal"}),
        capabilities=frozenset({"capture goal", "record request"}),
    ))
    return registry


def test_hybrid_planner_reports_unsupported_without_calling_provider(tmp_path):
    class MustNotRun:
        def propose(self, goal, context):
            raise AssertionError("Unsupported goal must not call the model")

    registry = _filesystem_registry_with_capture_goal(tmp_path)
    result = HybridPlanner(registry, MustNotRun()).create_plan("Book a flight to London")
    assert result.unsupported
    assert result.used_fallback
    assert result.discovered_tools == ()
    assert "No registered" in result.plan.rationale


def test_hybrid_planner_passes_only_goal_matched_tool_candidates(tmp_path):
    goal = "List files in the configured workspace"

    class CandidateAwareProvider:
        def __init__(self):
            self.candidates = None

        def propose(self, requested_goal, context):
            marker = next(item for item in context if item.get("aarohi_internal") == "tool_candidates_v1")
            self.candidates = set(marker["tool_names"])
            return {
                "version": 1,
                "goal": requested_goal,
                "rationale": "List the configured workspace.",
                "steps": [{
                    "step_id": "list",
                    "description": "List workspace entries.",
                    "tool_name": "filesystem.list",
                    "arguments": {},
                    "expected_result": "Workspace entries are listed.",
                }],
            }

    registry = _filesystem_registry_with_capture_goal(tmp_path)
    provider = CandidateAwareProvider()
    result = HybridPlanner(registry, provider).create_plan(goal)
    assert not result.used_fallback
    assert "filesystem.list" in provider.candidates
    assert "filesystem.delete" not in provider.candidates
    assert result.discovered_tools[0] == "filesystem.list"


def test_hybrid_planner_rejects_registered_but_unmatched_tool(tmp_path):
    goal = "List files in the configured workspace"

    class WrongToolProvider:
        def propose(self, requested_goal, context):
            return {
                "version": 1,
                "goal": requested_goal,
                "rationale": "Read a file.",
                "steps": [{
                    "step_id": "read",
                    "description": "Read a file.",
                    "tool_name": "filesystem.read",
                    "arguments": {"path": "notes.txt"},
                    "expected_result": "File contents are read.",
                }],
            }

    registry = _filesystem_registry_with_capture_goal(tmp_path)
    result = HybridPlanner(registry, WrongToolProvider()).create_plan(goal)
    assert result.used_fallback
    assert result.provider_error == "PlanValidationError"
