"""Optional HTTPS broker API for scoped, authenticated remote workers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from aarohi.queue import JobQueue
from aarohi.remote import (
    AuthenticatedPacket,
    ProtocolError,
    RemoteJob,
    WorkerAuthenticator,
    create_job_packet,
)

WORKLOAD_HANDLERS = {
    "voice.synthesize": "remote.voice.synthesize",
    "avatar.render": "remote.avatar.render",
    "video.render": "remote.video.render",
    "research.batch": "remote.research.batch",
}


class PacketBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_id: str = Field(min_length=1, max_length=128)
    timestamp: int
    nonce: str = Field(min_length=20, max_length=128)
    body: dict[str, Any]
    signature: str = Field(pattern=r"^[0-9a-f]{64}$")

    def packet(self) -> AuthenticatedPacket:
        return AuthenticatedPacket(**self.model_dump())


def create_app(
    database_path: str | Path,
    authenticator: WorkerAuthenticator,
    *,
    worker_handlers: dict[str, set[str]],
    lease_seconds: int = 120,
    require_https: bool = True,
    remote_enabled: bool = False,
) -> FastAPI:
    """Create broker API. TLS must terminate at this service or a trusted HTTPS proxy."""
    if lease_seconds < 10:
        raise ValueError("lease_seconds must be at least 10")
    if not worker_handlers:
        raise ValueError("At least one explicitly scoped worker is required")
    for worker_id, kinds in worker_handlers.items():
        if not kinds or any(kind not in WORKLOAD_HANDLERS for kind in kinds):
            raise ValueError(f"Invalid workload scope for {worker_id}")
        if any(not authenticator.allows(worker_id, kind) for kind in kinds):
            raise ValueError(f"Authenticator scope missing for {worker_id}")
    queue = JobQueue(database_path)
    app = FastAPI(title="Aarohi Remote Worker Broker", version="0.1.0")
    app.state.remote_enabled = remote_enabled
    app.state.queue = queue
    app.state.authenticator = authenticator
    app.state.worker_handlers = {k: frozenset(v) for k, v in worker_handlers.items()}

    @app.middleware("http")
    async def enforce_transport(request: Request, call_next):
        if (
            require_https
            and request.url.scheme != "https"
            and request.url.hostname not in {"127.0.0.1", "localhost", "testserver"}
        ):
            return JSONResponse(status_code=400, content={"detail": "HTTPS is required"})
        return await call_next(request)

    def verify(packet: PacketBody, expected_type: str) -> dict[str, Any]:
        try:
            body = authenticator.verify(packet.packet())
        except ProtocolError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        if body.get("type") != expected_type:
            raise HTTPException(status_code=400, detail="Unexpected packet type")
        if packet.worker_id not in app.state.worker_handlers:
            raise HTTPException(status_code=403, detail="Worker is not registered")
        return body

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "remote_execution_enabled": os.getenv(
                "AAROHI_REMOTE_EXECUTION_ENABLED", "false"
            ).lower()
            == "true",
        }

    @app.post("/v1/poll")
    async def poll(packet: PacketBody):
        verify(packet, "worker.poll")
        if not app.state.remote_enabled:
            raise HTTPException(status_code=503, detail="Remote execution is disabled")
        worker_id = packet.worker_id
        kinds = app.state.worker_handlers[worker_id]
        handlers = {WORKLOAD_HANDLERS[kind] for kind in kinds}
        claimed = queue.claim(worker_id, lease_seconds=lease_seconds, allowed_handlers=handlers)
        if claimed is None:
            return {"job": None}
        handler_to_kind = {value: key for key, value in WORKLOAD_HANDLERS.items()}
        kind = handler_to_kind[claimed["handler"]]
        remote_job = RemoteJob.create(
            claimed["id"],
            claimed["idempotency_key"],
            kind,
            claimed["payload"],
            ttl_seconds=min(86400, max(1, lease_seconds * 10)),
        )
        signed = create_job_packet(authenticator, worker_id, remote_job)
        return {
            "job": {
                "worker_id": signed.worker_id,
                "timestamp": signed.timestamp,
                "nonce": signed.nonce,
                "body": signed.body,
                "signature": signed.signature,
            }
        }

    @app.post("/v1/heartbeat")
    async def heartbeat(packet: PacketBody):
        body = verify(packet, "job.heartbeat")
        if not app.state.remote_enabled:
            raise HTTPException(status_code=503, detail="Remote execution is disabled")
        job_id = body.get("job_id")
        key = body.get("idempotency_key")
        job = queue.get(job_id) if isinstance(job_id, str) else None
        if job is None or job["lease_owner"] != packet.worker_id or job["idempotency_key"] != key:
            raise HTTPException(status_code=409, detail="Worker does not own this job lease")
        if not queue.renew(job_id, job["lease_token"], lease_seconds=lease_seconds):
            raise HTTPException(status_code=409, detail="Lease expired or was replaced")
        return {"renewed": True, "job_id": job_id}

    @app.post("/v1/result")
    async def result(packet: PacketBody):
        try:
            body = authenticator.verify(packet.packet())
        except ProtocolError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        if body.get("type") != "job.result":
            raise HTTPException(status_code=400, detail="Unexpected packet type")
        if not app.state.remote_enabled:
            raise HTTPException(status_code=503, detail="Remote execution is disabled")
        if packet.worker_id not in app.state.worker_handlers:
            raise HTTPException(status_code=403, detail="Worker is not registered")
        job_id = body.get("job_id")
        key = body.get("idempotency_key")
        job = queue.get(job_id) if isinstance(job_id, str) else None
        if job is None or job["lease_owner"] != packet.worker_id:
            raise HTTPException(status_code=409, detail="Job is not leased to this worker")
        if (
            body.get("idempotency_key") != key
            or body.get("status") not in {"succeeded", "failed"}
            or not isinstance(body.get("result"), dict)
        ):
            raise HTTPException(status_code=400, detail="Malformed result packet")
        from aarohi.remote import _check_payload

        try:
            _check_payload(body["result"])
        except ProtocolError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        lease_token = job["lease_token"]
        if body["status"] == "succeeded":
            if not queue.complete(job_id, lease_token):
                raise HTTPException(status_code=409, detail="Lease expired or was replaced")
        else:
            message = str(body["result"].get("error", "Remote handler failed"))[:1000]
            if not queue.fail(job_id, lease_token, message):
                raise HTTPException(status_code=409, detail="Lease expired or was replaced")
        return {"accepted": True, "job_id": job_id, "status": body["status"]}

    return app


def load_authenticator_from_env(
    *, nonce_store=None
) -> tuple[WorkerAuthenticator, dict[str, set[str]]]:
    """Load individual worker keys/scopes from environment; never from the DB."""
    import base64
    import json

    raw = os.environ.get("AAROHI_REMOTE_WORKERS")
    if not raw:
        raise RuntimeError("AAROHI_REMOTE_WORKERS must contain worker scopes and base64 keys")
    config = json.loads(raw)
    keys: dict[str, bytes] = {}
    scopes: dict[str, set[str]] = {}
    for worker_id, item in config.items():
        keys[worker_id] = base64.b64decode(item["key"], validate=True)
        scopes[worker_id] = set(item["workloads"])
    auth = WorkerAuthenticator(keys, worker_kinds=scopes, nonce_store=nonce_store)
    return auth, scopes


def main() -> None:
    """Run broker behind a TLS-terminating reverse proxy; disabled unless opted in."""
    import uvicorn

    from aarohi.config import load_settings

    if os.getenv("AAROHI_REMOTE_EXECUTION_ENABLED", "false").lower() != "true":
        raise SystemExit(
            "Set AAROHI_REMOTE_EXECUTION_ENABLED=true only after HTTPS deployment review"
        )
    settings = load_settings()
    from aarohi.remote import SQLiteNonceStore

    nonce_store = SQLiteNonceStore(str(settings.home / "storage" / "remote_nonces.db"))
    auth, scopes = load_authenticator_from_env(nonce_store=nonce_store)
    app = create_app(
        settings.database_path,
        auth,
        worker_handlers=scopes,
        require_https=True,
        remote_enabled=True,
    )
    # Bind loopback only. Expose through a separately managed HTTPS reverse proxy.
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("AAROHI_BROKER_PORT", "8765")))


def enqueue_remote_workload(
    queue: JobQueue,
    workload_kind: str,
    payload: dict[str, Any],
    *,
    idempotency_key: str,
    max_attempts: int = 3,
) -> str:
    """Enqueue only an allow-listed remote workload; callers still own approval checks."""
    handler = WORKLOAD_HANDLERS.get(workload_kind)
    if handler is None:
        raise ValueError("Remote workload kind is not allow-listed")
    return queue.enqueue(
        handler, payload, idempotency_key=idempotency_key, max_attempts=max_attempts
    )
