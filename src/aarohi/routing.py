"""Deterministic workload routing for Aarohi's local-first hybrid runtime.

This module only chooses an execution location. It does not dispatch jobs or
change permissions; callers must still use the existing queue and policy layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class WorkloadKind(StrEnum):
    LOCAL_AGENT = "local_agent"
    FILE_OPERATION = "file_operation"
    SIMPLE_REASONING = "simple_reasoning"
    COMPLEX_REASONING = "complex_reasoning"
    VOICE_SYNTHESIS = "voice_synthesis"
    AVATAR_RENDER = "avatar_render"
    VIDEO_RENDER = "video_render"
    BULK_RESEARCH = "bulk_research"


class ExecutionLocation(StrEnum):
    LOCAL = "local"
    REMOTE = "remote"
    DEFER = "defer"


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    """Best-effort resource observations; unknown values remain None."""

    available_memory_gb: float | None = None
    cpu_load_percent: float | None = None
    internet_available: bool = False
    remote_worker_available: bool = False


@dataclass(frozen=True, slots=True)
class RouteDecision:
    location: ExecutionLocation
    reason: str
    fallback: ExecutionLocation


@dataclass(frozen=True, slots=True)
class RoutingPolicy:
    """Policy-first router; 60:40 is a workload preference, never a hard quota."""

    remote_enabled: bool = False
    remote_reasoning_enabled: bool = False
    minimum_local_memory_gb: float = 2.0
    preferred_local_memory_gb: float = 3.0
    max_local_cpu_percent: float = 90.0

    def __post_init__(self) -> None:
        if self.minimum_local_memory_gb < 0:
            raise ValueError("minimum_local_memory_gb cannot be negative")
        if self.preferred_local_memory_gb < self.minimum_local_memory_gb:
            raise ValueError("preferred memory must be >= minimum memory")
        if not 0 <= self.max_local_cpu_percent <= 100:
            raise ValueError("max_local_cpu_percent must be between 0 and 100")

    def decide(self, kind: WorkloadKind, resources: ResourceSnapshot) -> RouteDecision:
        """Choose local, remote or defer without ever silently enabling cloud use."""
        remote_ready = (
            self.remote_enabled
            and resources.internet_available
            and resources.remote_worker_available
        )
        heavy = {
            WorkloadKind.VOICE_SYNTHESIS,
            WorkloadKind.AVATAR_RENDER,
            WorkloadKind.VIDEO_RENDER,
            WorkloadKind.BULK_RESEARCH,
        }
        if kind in heavy:
            if remote_ready:
                return RouteDecision(
                    ExecutionLocation.REMOTE,
                    "Heavy workload delegated to the explicitly enabled remote worker.",
                    ExecutionLocation.DEFER,
                )
            return RouteDecision(
                ExecutionLocation.DEFER,
                "Heavy workload requires an enabled, reachable remote worker.",
                ExecutionLocation.DEFER,
            )

        if kind is WorkloadKind.COMPLEX_REASONING and self.remote_reasoning_enabled and remote_ready:
            return RouteDecision(
                ExecutionLocation.REMOTE,
                "Complex reasoning delegated under explicit remote-reasoning opt-in.",
                ExecutionLocation.LOCAL,
            )

        if kind in {WorkloadKind.LOCAL_AGENT, WorkloadKind.FILE_OPERATION}:
            return RouteDecision(
                ExecutionLocation.LOCAL,
                "Control-plane and filesystem operations remain local.",
                ExecutionLocation.LOCAL,
            )

        memory = resources.available_memory_gb
        cpu = resources.cpu_load_percent
        local_under_pressure = (
            (memory is not None and memory < self.minimum_local_memory_gb)
            or (cpu is not None and cpu > self.max_local_cpu_percent)
        )
        if local_under_pressure:
            if kind is WorkloadKind.SIMPLE_REASONING and remote_ready and self.remote_reasoning_enabled:
                return RouteDecision(
                    ExecutionLocation.REMOTE,
                    "Local resources are under pressure; remote reasoning is explicitly enabled.",
                    ExecutionLocation.LOCAL,
                )
            return RouteDecision(
                ExecutionLocation.DEFER,
                "Local resources are under pressure; wait rather than overload the laptop.",
                ExecutionLocation.LOCAL,
            )
        if memory is not None and memory < self.preferred_local_memory_gb:
            return RouteDecision(
                ExecutionLocation.LOCAL,
                "Local execution is preferred, but avoid starting additional heavy models.",
                ExecutionLocation.LOCAL,
            )
        return RouteDecision(
            ExecutionLocation.LOCAL,
            "Local-first execution is preferred for this workload.",
            ExecutionLocation.LOCAL,
        )
