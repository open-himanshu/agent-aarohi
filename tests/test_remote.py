import pytest

from aarohi.remote import (
    ProtocolError,
    RemoteJob,
    WorkerAuthenticator,
    create_job_packet,
    create_result_packet,
    verify_job_packet,
    verify_result_packet,
)


@pytest.fixture
def auth():
    return WorkerAuthenticator({"gpu-01": b"x" * 32})


def test_authenticated_job_round_trip(auth):
    job = RemoteJob.create("job-1", "idem-1", "video.render", {"asset": "clip.mp4"}, now=100)
    packet = create_job_packet(auth, "gpu-01", job, now=100)
    assert verify_job_packet(auth, packet, now=101) == job


def test_packet_replay_is_rejected(auth):
    packet = auth.sign("gpu-01", {"type": "ping"}, now=100)
    assert auth.verify(packet, now=100) == {"type": "ping"}
    with pytest.raises(ProtocolError, match="Replayed"):
        auth.verify(packet, now=100)


def test_tampering_and_wrong_worker_are_rejected(auth):
    packet = auth.sign("gpu-01", {"type": "ping"}, now=100)
    from dataclasses import replace
    with pytest.raises(ProtocolError, match="authentication"):
        auth.verify(replace(packet, body={"type": "evil"}), now=100)
    with pytest.raises(ProtocolError, match="Unknown worker"):
        auth.sign("untrusted", {}, now=100)


def test_expired_job_is_rejected(auth):
    job = RemoteJob.create("j", "i", "avatar.render", {}, ttl_seconds=10, now=100)
    packet = create_job_packet(auth, "gpu-01", job, now=100)
    with pytest.raises(ProtocolError, match="expired"):
        verify_job_packet(auth, packet, now=111)


def test_secret_fields_and_unknown_workloads_are_rejected():
    with pytest.raises(ProtocolError, match="Secret-like"):
        RemoteJob.create("j", "i", "video.render", {"api_key": "do-not-send"}, now=100)
    with pytest.raises(ProtocolError, match="allow-listed"):
        RemoteJob.create("j", "i", "shell.execute", {}, now=100)


def test_result_is_bound_to_job_and_idempotency(auth):
    packet = create_result_packet(auth, "gpu-01", "job-2", "idem-2",
                                  "succeeded", {"output": "result.mp4"}, now=100)
    result = verify_result_packet(auth, packet, expected_job_id="job-2",
                                  expected_idempotency_key="idem-2", now=100)
    assert result["result"]["output"] == "result.mp4"
    verifier = WorkerAuthenticator({"gpu-01": b"x" * 32})
    with pytest.raises(ProtocolError, match="does not match"):
        verify_result_packet(verifier, packet, expected_job_id="other",
                             expected_idempotency_key="idem-2", now=100)


def test_payload_size_and_ttl_are_bounded():
    with pytest.raises(ProtocolError, match="TTL"):
        RemoteJob.create("j", "i", "video.render", {}, ttl_seconds=0)
    with pytest.raises(ProtocolError, match="256 KiB"):
        RemoteJob.create("j", "i", "video.render", {"data": "x" * (300 * 1024)})


def test_worker_scope_limits_accepted_job_kinds():
    scoped = WorkerAuthenticator(
        {"gpu-01": b"x" * 32}, worker_kinds={"gpu-01": {"video.render"}}
    )
    allowed = RemoteJob.create("allowed", "idem-a", "video.render", {}, now=100)
    packet = create_job_packet(scoped, "gpu-01", allowed, now=100)
    assert verify_job_packet(scoped, packet, now=101) == allowed

    denied = RemoteJob.create("denied", "idem-b", "avatar.render", {}, now=100)
    denied_packet = create_job_packet(scoped, "gpu-01", denied, now=100)
    verifier = WorkerAuthenticator(
        {"gpu-01": b"x" * 32}, worker_kinds={"gpu-01": {"video.render"}}
    )
    with pytest.raises(ProtocolError, match="not authorised"):
        verify_job_packet(verifier, denied_packet, now=101)
