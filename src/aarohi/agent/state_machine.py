"""Deterministic task and step lifecycle rules."""
from __future__ import annotations

from enum import StrEnum


class TaskStatus(StrEnum):
    PLANNED = "planned"
    PLANNING = "planning"
    READY = "ready"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PLANNED: frozenset({TaskStatus.PLANNING, TaskStatus.CANCELLED}),
    TaskStatus.PLANNING: frozenset({TaskStatus.READY, TaskStatus.FAILED, TaskStatus.CANCELLED}),
    TaskStatus.READY: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset({
        TaskStatus.WAITING_APPROVAL, TaskStatus.COMPLETED, TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.WAITING_APPROVAL: frozenset({
        TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.CANCELLED,
    }),
    TaskStatus.FAILED: frozenset({TaskStatus.PLANNING}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}

STEP_TRANSITIONS: dict[StepStatus, frozenset[StepStatus]] = {
    StepStatus.PENDING: frozenset({StepStatus.READY, StepStatus.CANCELLED}),
    StepStatus.READY: frozenset({StepStatus.RUNNING, StepStatus.CANCELLED}),
    StepStatus.RUNNING: frozenset({
        StepStatus.WAITING_APPROVAL, StepStatus.COMPLETED, StepStatus.FAILED,
        StepStatus.CANCELLED,
    }),
    StepStatus.WAITING_APPROVAL: frozenset({
        StepStatus.RUNNING, StepStatus.FAILED, StepStatus.CANCELLED,
    }),
    StepStatus.FAILED: frozenset({StepStatus.READY}),
    StepStatus.COMPLETED: frozenset(),
    StepStatus.CANCELLED: frozenset(),
}


class InvalidTransitionError(ValueError):
    """Raised when a lifecycle transition is not permitted."""


def validate_task_transition(current: str, target: str) -> None:
    try:
        source, destination = TaskStatus(current), TaskStatus(target)
    except ValueError as exc:
        raise InvalidTransitionError(f"Unknown task status transition: {current!r} -> {target!r}") from exc
    if destination not in TASK_TRANSITIONS[source]:
        raise InvalidTransitionError(f"Task transition not allowed: {source.value} -> {destination.value}")


def validate_step_transition(current: str, target: str) -> None:
    try:
        source, destination = StepStatus(current), StepStatus(target)
    except ValueError as exc:
        raise InvalidTransitionError(f"Unknown step status transition: {current!r} -> {target!r}") from exc
    if destination not in STEP_TRANSITIONS[source]:
        raise InvalidTransitionError(f"Step transition not allowed: {source.value} -> {destination.value}")
