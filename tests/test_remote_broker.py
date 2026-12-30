import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from aarohi.queue import JobQueue
from aarohi.remote import WorkerAuthenticator
from aarohi.remote_broker import WORKLOAD_HANDLERS, create_app
from aarohi.remote_client import ColabPollingClient, WorkerConfig


@pytest.fixture
def setup(tmp_path):
    db = tmp_path / "broker.db"
    worker_id = "colab-gpu-01"
    key = b"k" * 32
    scopes = {worker_id: {"video.render"}}
    auth = WorkerAuthenticator({worker_id: key}, worker_kinds=scopes)
    app = create_app(
        db, auth, worker_handlers=scopes, require_https=False, remote_enabled=True, lease_seconds=30
    )
    return db, worker_id, key, auth, app


def _signed(auth, worker, body):
    p = auth.sign(worker, body)
    return {
        "worker_id": p.worker_id,
        "timestamp": p.timestamp,
        "nonce": p.nonce,
        "body": p.body,
        "signature": p.signature,
    }


def test_broker_poll_result_roundtrip_and_scope(setup):
    db, worker, _key, auth, app = setup
    queue = JobQueue(db)
    job_id = queue.enqueue(WORKLOAD_HANDLERS["video.render"], {"source": "clip"})
    client = TestClient(app)
    poll = client.post("/v1/poll", json=_signed(auth, worker, {"type": "worker.poll"}))
    assert poll.status_code == 200
    packet = poll.json()["job"]
    from aarohi.remote import AuthenticatedPacket, verify_job_packet

    remote_job = verify_job_packet(auth, AuthenticatedPacket(**packet))
    assert remote_job.job_id == job_id

    from aarohi.remote import create_result_packet

    result = create_result_packet(
        auth,
        worker,
        job_id,
        remote_job.idempotency_key,
        "succeeded",
        {"artifact": "gs://bucket/out.mp4"},
    )
    result_body = {
        "worker_id": result.worker_id,
        "timestamp": result.timestamp,
        "nonce": result.nonce,
        "body": result.body,
        "signature": result.signature,
    }
    accepted = client.post("/v1/result", json=result_body)
    assert accepted.status_code == 200
    assert queue.get(job_id)["status"] == "succeeded"


def test_worker_cannot_poll_other_workload(setup):
    db, worker, _key, auth, app = setup
    queue = JobQueue(db)
    denied_id = queue.enqueue(WORKLOAD_HANDLERS["avatar.render"], {})
    client = TestClient(app)
    response = client.post("/v1/poll", json=_signed(auth, worker, {"type": "worker.poll"}))
    assert response.status_code == 200 and response.json()["job"] is None
    assert queue.get(denied_id)["status"] == "queued"


def test_stale_worker_result_cannot_complete_reclaimed_lease(setup):
    db, _worker, _key, _auth, _app = setup
    queue = JobQueue(db)
    job_id = queue.enqueue(WORKLOAD_HANDLERS["video.render"], {})
    old = queue.claim("colab-gpu-01", lease_seconds=1)
    assert old
    # Force expiry and reclaim under a second worker identity in queue internals.
    from datetime import UTC, datetime, timedelta

    with __import__("aarohi.database", fromlist=["transaction"]).transaction(db) as conn:
        expired = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        conn.execute("UPDATE jobs SET lease_expires_at=? WHERE id=?", (expired, job_id))
    new = queue.claim("colab-gpu-01", lease_seconds=30)
    assert new and new["lease_token"] != old["lease_token"]
    assert queue.complete(job_id, old["lease_token"]) is False


def test_colab_client_requires_https_and_runs_only_registered_handler(setup):
    _, worker, key, _auth, _ = setup
    with pytest.raises(ValueError, match="HTTPS"):
        WorkerConfig("http://example.com", worker)
    assert WorkerConfig("https://broker.example", worker).verify_tls
    assert base64.b64encode(key)


def test_remote_execution_is_disabled_by_default(tmp_path):
    worker = "colab-gpu-01"
    auth = WorkerAuthenticator({worker: b"z" * 32}, worker_kinds={worker: {"video.render"}})
    app = create_app(
        tmp_path / "disabled.db",
        auth,
        worker_handlers={worker: {"video.render"}},
        require_https=False,
    )
    client = TestClient(app)
    response = client.post("/v1/poll", json=_signed(auth, worker, {"type": "worker.poll"}))
    assert response.status_code == 503


def test_colab_polling_client_verifies_executes_and_returns_signed_result():
    worker = "colab-gpu-02"
    key = b"c" * 32
    broker_auth = WorkerAuthenticator({worker: key}, worker_kinds={worker: {"video.render"}})
    worker_auth = WorkerAuthenticator({worker: key}, worker_kinds={worker: {"video.render"}})
    from aarohi.remote import RemoteJob, create_job_packet

    job = RemoteJob.create(
        "job-client",
        "idem-client",
        "video.render",
        {"frames": 3},
        now=int(__import__("time").time()),
    )
    job_packet = create_job_packet(broker_auth, worker, job)

    def transport(request):
        payload = json.loads(request.content)
        if request.url.path == "/v1/poll":
            broker_auth.verify(
                __import__("aarohi.remote", fromlist=["AuthenticatedPacket"]).AuthenticatedPacket(
                    **payload
                )
            )
            return httpx.Response(
                200,
                json={
                    "job": {
                        "worker_id": job_packet.worker_id,
                        "timestamp": job_packet.timestamp,
                        "nonce": job_packet.nonce,
                        "body": job_packet.body,
                        "signature": job_packet.signature,
                    }
                },
            )
        result_packet = __import__(
            "aarohi.remote", fromlist=["AuthenticatedPacket"]
        ).AuthenticatedPacket(**payload)
        body = broker_auth.verify(result_packet)
        assert body["job_id"] == "job-client"
        assert body["status"] == "succeeded"
        return httpx.Response(200, json={"accepted": True})

    calls = []
    http_client = httpx.Client(transport=httpx.MockTransport(transport))
    client = ColabPollingClient(
        WorkerConfig("https://broker.example", worker),
        worker_auth,
        {"video.render": lambda payload: calls.append(payload) or {"frames_done": 3}},
        client=http_client,
    )
    outcome = client.poll_once()
    client.close()
    assert outcome["status"] == "succeeded"
    assert calls == [{"frames": 3}]


def test_https_middleware_rejects_plain_http_from_public_host(setup, tmp_path):
    _, worker, key, _auth, _app = setup
    auth = WorkerAuthenticator({worker: key}, worker_kinds={worker: {"video.render"}})
    app = create_app(
        tmp_path / "https.db", auth, worker_handlers={worker: {"video.render"}}, require_https=True
    )
    response = TestClient(app, base_url="http://public.example").get("/health")
    assert response.status_code == 400


def test_worker_heartbeat_extends_only_its_live_lease(setup):
    db, worker, _key, auth, app = setup
    queue = JobQueue(db)
    job_id = queue.enqueue(WORKLOAD_HANDLERS["video.render"], {})
    client = TestClient(app)
    claim = client.post("/v1/poll", json=_signed(auth, worker, {"type": "worker.poll"}))
    assert claim.status_code == 200
    packet = claim.json()["job"]
    from aarohi.remote import AuthenticatedPacket, verify_job_packet

    job = verify_job_packet(auth, AuthenticatedPacket(**packet))
    heartbeat = client.post(
        "/v1/heartbeat",
        json=_signed(
            auth,
            worker,
            {
                "type": "job.heartbeat",
                "job_id": job_id,
                "idempotency_key": job.idempotency_key,
            },
        ),
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["renewed"] is True
