from aarohi.routing import (
    ExecutionLocation,
    ResourceSnapshot,
    RoutingPolicy,
    WorkloadKind,
)


def test_control_plane_always_stays_local_even_with_remote_enabled():
    policy = RoutingPolicy(remote_enabled=True)
    decision = policy.decide(
        WorkloadKind.LOCAL_AGENT,
        ResourceSnapshot(internet_available=True, remote_worker_available=True),
    )
    assert decision.location is ExecutionLocation.LOCAL


def test_heavy_workload_uses_remote_only_after_explicit_enablement():
    resources = ResourceSnapshot(internet_available=True, remote_worker_available=True)
    assert RoutingPolicy().decide(WorkloadKind.VIDEO_RENDER, resources).location is ExecutionLocation.DEFER
    assert RoutingPolicy(remote_enabled=True).decide(
        WorkloadKind.VIDEO_RENDER, resources
    ).location is ExecutionLocation.REMOTE


def test_heavy_workload_waits_when_remote_unavailable():
    decision = RoutingPolicy(remote_enabled=True).decide(
        WorkloadKind.VOICE_SYNTHESIS,
        ResourceSnapshot(internet_available=False, remote_worker_available=False),
    )
    assert decision.location is ExecutionLocation.DEFER


def test_complex_reasoning_needs_separate_opt_in():
    resources = ResourceSnapshot(internet_available=True, remote_worker_available=True)
    assert RoutingPolicy(remote_enabled=True).decide(
        WorkloadKind.COMPLEX_REASONING, resources
    ).location is ExecutionLocation.LOCAL
    assert RoutingPolicy(remote_enabled=True, remote_reasoning_enabled=True).decide(
        WorkloadKind.COMPLEX_REASONING, resources
    ).location is ExecutionLocation.REMOTE


def test_low_memory_defers_instead_of_starting_more_local_work():
    decision = RoutingPolicy().decide(
        WorkloadKind.SIMPLE_REASONING,
        ResourceSnapshot(available_memory_gb=1.2),
    )
    assert decision.location is ExecutionLocation.DEFER
    assert decision.fallback is ExecutionLocation.LOCAL


def test_policy_validates_memory_thresholds():
    import pytest

    with pytest.raises(ValueError):
        RoutingPolicy(minimum_local_memory_gb=4, preferred_local_memory_gb=2)
