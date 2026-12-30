"""Outbound HTTPS polling client for ephemeral workers such as Google Colab."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Thread
from typing import Any

import httpx

from aarohi.remote import (
    AuthenticatedPacket,
    ProtocolError,
    WorkerAuthenticator,
    create_result_packet,
    verify_job_packet,
)


@dataclass(frozen=True, slots=True)
class WorkerConfig:
    broker_url: str
    worker_id: str
    poll_interval: float = 5.0
    request_timeout: float = 30.0
    verify_tls: bool = True
    lease_seconds: int = 120
    heartbeat_interval: float = 30.0

    def __post_init__(self) -> None:
        if not self.broker_url.startswith("https://"):
            raise ValueError("Remote worker broker URL must use HTTPS")
        if (
            not self.worker_id
            or self.poll_interval < 1
            or self.request_timeout < 1
            or self.lease_seconds < 10
            or not 0 < self.heartbeat_interval < self.lease_seconds
        ):
            raise ValueError("Invalid worker configuration")


class ColabPollingClient:
    """Poll only registered handlers; never executes code supplied by the broker."""

    def __init__(
        self,
        config: WorkerConfig,
        authenticator: WorkerAuthenticator,
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]],
        *,
        client: httpx.Client | None = None,
    ) -> None:
        if not handlers:
            raise ValueError("At least one local handler must be registered")
        self.config = config
        self.auth = authenticator
        self.handlers = dict(handlers)
        self.client = client or httpx.Client(
            timeout=config.request_timeout,
            verify=config.verify_tls,
            follow_redirects=False,
        )

    def _packet(self, body: dict[str, Any]) -> dict[str, Any]:
        packet = self.auth.sign(self.config.worker_id, body)
        return {
            "worker_id": packet.worker_id,
            "timestamp": packet.timestamp,
            "nonce": packet.nonce,
            "body": packet.body,
            "signature": packet.signature,
        }

    def _heartbeat_loop(self, job_id: str, idempotency_key: str, stop: Event) -> None:
        while not stop.wait(self.config.heartbeat_interval):
            try:
                response = self.client.post(
                    f"{self.config.broker_url.rstrip('/')}/v1/heartbeat",
                    json=self._packet(
                        {
                            "type": "job.heartbeat",
                            "job_id": job_id,
                            "idempotency_key": idempotency_key,
                        }
                    ),
                )
                response.raise_for_status()
            except httpx.HTTPError:
                # Stop renewing; broker lease expiry/recovery remains authoritative.
                return

    def poll_once(self) -> dict[str, Any] | None:
        response = self.client.post(
            f"{self.config.broker_url.rstrip('/')}/v1/poll",
            json=self._packet({"type": "worker.poll"}),
        )
        response.raise_for_status()
        data = response.json()
        if data.get("job") is None:
            return None
        raw = data["job"]
        packet = AuthenticatedPacket(**raw)
        job = verify_job_packet(self.auth, packet)
        stop_heartbeat = Event()
        heartbeat = Thread(
            target=self._heartbeat_loop,
            args=(job.job_id, job.idempotency_key, stop_heartbeat),
            name=f"aarohi-colab-heartbeat-{job.job_id[:8]}",
            daemon=True,
        )
        heartbeat.start()
        handler = self.handlers.get(job.worker_kind)
        try:
            if handler is None:
                result, status = {"error": "Workload handler is not installed"}, "failed"
            else:
                try:
                    result = handler(job.payload)
                    if not isinstance(result, dict):
                        raise TypeError("Worker handlers must return a JSON object")
                    status = "succeeded"
                except Exception as exc:  # noqa: BLE001
                    result, status = {"error": f"{type(exc).__name__}: {exc}"[:1000]}, "failed"
        finally:
            stop_heartbeat.set()
            heartbeat.join(timeout=self.config.heartbeat_interval + 1)
        signed = create_result_packet(
            self.auth,
            self.config.worker_id,
            job.job_id,
            job.idempotency_key,
            status,
            result,
        )
        result_response = self.client.post(
            f"{self.config.broker_url.rstrip('/')}/v1/result",
            json={
                "worker_id": signed.worker_id,
                "timestamp": signed.timestamp,
                "nonce": signed.nonce,
                "body": signed.body,
                "signature": signed.signature,
            },
        )
        result_response.raise_for_status()
        return {"job_id": job.job_id, "status": status, "result": result}

    def run(self, *, max_jobs: int | None = None, stop: Callable[[], bool] | None = None) -> int:
        processed = 0
        while (max_jobs is None or processed < max_jobs) and not (stop and stop()):
            try:
                outcome = self.poll_once()
                if outcome is not None:
                    processed += 1
                else:
                    time.sleep(self.config.poll_interval)
            except (httpx.HTTPError, ProtocolError):
                # A dropped connection leaves the lease to expire and be reclaimed.
                time.sleep(self.config.poll_interval)
        return processed

    def close(self) -> None:
        self.client.close()
