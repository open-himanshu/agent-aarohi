"""Structured hybrid planning contracts and deterministic validation.

Planner output is untrusted data. This module never executes tools.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from aarohi.security.policy import Risk
from aarohi.tools.registry import ToolRegistry, ToolValidationError


class PlanValidationError(ValueError):
    """Raised when a proposed plan violates the planning contract."""


@dataclass(frozen=True)
class PlannedStep:
    step_id: str
    description: str
    tool_name: str
    arguments: Mapping[str, object]
    expected_result: str
    risk: Risk

    def to_dict(self) -> dict[str, object]:
        return {
            "step_id": self.step_id,
            "description": self.description,
            "tool_name": self.tool_name,
            "arguments": dict(self.arguments),
            "expected_result": self.expected_result,
            "risk": self.risk.value,
        }


@dataclass(frozen=True)
class ExecutionPlan:
    goal: str
    steps: tuple[PlannedStep, ...]
    rationale: str
    source: str = "provider"
    version: int = 1

    def to_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "goal": self.goal,
            "rationale": self.rationale,
            "source": self.source,
            "steps": [step.to_dict() for step in self.steps],
        }


class PlannerProvider(Protocol):
    """Replaceable provider that proposes a JSON-compatible plan object."""

    def propose(self, goal: str, context: Sequence[Mapping[str, object]]) -> object:
        """Return untrusted structured plan data."""


@dataclass(frozen=True)
class PlanningResult:
    plan: ExecutionPlan
    used_fallback: bool
    provider_error: str | None = None
    discovered_tools: tuple[str, ...] = ()
    unsupported: bool = False


def _required_text(value: object, field: str, *, max_length: int = 1000) -> str:
    if not isinstance(value, str):
        raise PlanValidationError(f"{field} must be a string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        raise PlanValidationError(f"{field} must contain 1 to {max_length} characters")
    return cleaned


def validate_plan(
    raw: object, *, requested_goal: str, registry: ToolRegistry,
    max_steps: int = 20,
    allowed_tools: set[str] | frozenset[str] | None = None,
) -> ExecutionPlan:
    """Validate provider output independently of the provider that created it."""
    if not isinstance(raw, Mapping):
        raise PlanValidationError("Plan must be an object")
    if set(raw) != {"version", "goal", "rationale", "steps"}:
        raise PlanValidationError("Plan must contain exactly version, goal, rationale and steps")
    if raw["version"] != 1 or isinstance(raw["version"], bool):
        raise PlanValidationError("Unsupported plan contract version")
    goal = _required_text(raw["goal"], "goal", max_length=4000)
    if goal != requested_goal.strip():
        raise PlanValidationError("Plan goal does not match the user's requested goal")
    rationale = _required_text(raw["rationale"], "rationale", max_length=2000)
    raw_steps = raw["steps"]
    if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= max_steps:
        raise PlanValidationError(f"Plan must contain 1 to {max_steps} steps")

    steps: list[PlannedStep] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_steps, start=1):
        if not isinstance(item, Mapping) or set(item) != {
            "step_id", "description", "tool_name", "arguments", "expected_result"
        }:
            raise PlanValidationError(f"Step {index} has an invalid structure")
        step_id = _required_text(item["step_id"], f"steps[{index}].step_id", max_length=64)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", step_id) or step_id in seen_ids:
            raise PlanValidationError(f"Step {index} has an invalid or duplicate step_id")
        seen_ids.add(step_id)
        description = _required_text(item["description"], f"steps[{index}].description")
        tool_name = _required_text(item["tool_name"], f"steps[{index}].tool_name", max_length=128)
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", tool_name):
            raise PlanValidationError(f"Step {index} has an invalid tool name")
        try:
            tool_spec = registry.get(tool_name)
        except KeyError as exc:
            raise PlanValidationError(f"Step {index} references an unregistered tool") from exc
        if allowed_tools is not None and tool_name not in allowed_tools:
            raise PlanValidationError(f"Step {index} tool is outside the goal-matched capability set")
        arguments = item["arguments"]
        if not isinstance(arguments, Mapping) or any(not isinstance(key, str) for key in arguments):
            raise PlanValidationError(f"Step {index} arguments must be an object with string keys")
        try:
            validated_arguments = tool_spec.validate_arguments(arguments)
            json.dumps(validated_arguments, allow_nan=False)
        except (ToolValidationError, TypeError, ValueError) as exc:
            raise PlanValidationError(f"Step {index} arguments violate the registered tool contract") from exc
        expected = _required_text(item["expected_result"], f"steps[{index}].expected_result")
        steps.append(PlannedStep(
            step_id, description, tool_name, validated_arguments, expected, tool_spec.risk
        ))

    return ExecutionPlan(goal, tuple(steps), rationale)


class DeterministicPlanner:
    """Safe fallback that requests analysis, never an executable OS action."""

    def propose(self, goal: str, context: Sequence[Mapping[str, object]]) -> object:
        del context
        return {
            "version": 1,
            "goal": goal.strip(),
            "rationale": "Fallback plan: capture the goal for later decomposition by approved tools.",
            "steps": [{
                "step_id": "understand-goal",
                "description": "Clarify the goal and identify required capabilities before any action.",
                "tool_name": "planning.capture_goal",
                "arguments": {"goal": goal.strip()},
                "expected_result": "A bounded goal statement ready for a later planning pass.",
            }],
        }


class HybridPlanner:
    """Try the replaceable provider; validate independently; fall back safely."""

    def __init__(self, registry: ToolRegistry, provider: PlannerProvider | None = None):
        self.registry = registry
        self.provider = provider
        self.fallback = DeterministicPlanner()

    def create_plan(
        self, goal: str, context: Sequence[Mapping[str, object]] = (),
    ) -> PlanningResult:
        cleaned_goal = _required_text(goal, "goal", max_length=4000)
        registered = self.registry.list_tools()
        capability_discovery_enabled = any(
            tool.capabilities and tool.name != "planning.capture_goal" for tool in registered
        )
        discovered = tuple(
            str(item["name"]) for item in self.registry.discover(cleaned_goal)
        ) if capability_discovery_enabled else ()
        allowed_tools = (
            set(discovered) | {"planning.capture_goal"}
            if capability_discovery_enabled and discovered else None
        )
        base_context = list(context)
        if capability_discovery_enabled and not discovered:
            raw_fallback = self.fallback.propose(cleaned_goal, context)
            plan = validate_plan(
                raw_fallback, requested_goal=cleaned_goal, registry=self.registry,
                allowed_tools={"planning.capture_goal"},
            )
            return PlanningResult(
                ExecutionPlan(
                    plan.goal, plan.steps,
                    "No registered non-destructive tool capability matches this request. "
                    "Clarification or an additional skill is required.",
                    source="deterministic",
                ),
                used_fallback=True,
                discovered_tools=(),
                unsupported=True,
            )
        if capability_discovery_enabled:
            base_context.append({
                "aarohi_internal": "tool_candidates_v1",
                "tool_names": sorted(allowed_tools or ()),
            })
        error = None
        if self.provider is not None:
            feedback_context = list(base_context)
            for attempt in range(2):
                try:
                    raw = self.provider.propose(cleaned_goal, feedback_context)
                except Exception as exc:  # noqa: BLE001 - provider boundary fails closed
                    error = type(exc).__name__
                    break
                try:
                    plan = validate_plan(
                        raw, requested_goal=cleaned_goal, registry=self.registry,
                        allowed_tools=allowed_tools,
                    )
                except PlanValidationError as exc:
                    error = type(exc).__name__
                    if attempt == 0:
                        feedback_context = [
                            *base_context,
                            {
                                "type": "deterministic_validation_feedback",
                                "message": str(exc)[:300],
                                "instruction": (
                                    "Correct the rejected plan using only the goal-matched registered tools, "
                                    "argument descriptions and defaults. Do not invent values."
                                ),
                            },
                        ]
                        continue
                    break
                selected_tools = tuple(dict.fromkeys(step.tool_name for step in plan.steps))
                if capability_discovery_enabled and all(
                    name == "planning.capture_goal" for name in selected_tools
                ):
                    return PlanningResult(
                        ExecutionPlan(
                            plan.goal, plan.steps,
                            "No supported registered tool was selected for this request. "
                            "Clarification or an additional skill is required.",
                            source="provider",
                        ),
                        used_fallback=False,
                        discovered_tools=(),
                        unsupported=True,
                    )
                return PlanningResult(
                    ExecutionPlan(plan.goal, plan.steps, plan.rationale, source="provider"),
                    used_fallback=False,
                    discovered_tools=discovered,
                )
        raw_fallback = self.fallback.propose(cleaned_goal, context)
        plan = validate_plan(
            raw_fallback, requested_goal=cleaned_goal, registry=self.registry,
            allowed_tools=allowed_tools,
        )
        return PlanningResult(
            ExecutionPlan(plan.goal, plan.steps, plan.rationale, source="deterministic"),
            used_fallback=True,
            provider_error=error,
            discovered_tools=discovered,
        )
