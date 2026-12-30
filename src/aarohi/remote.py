"""Authenticated, bounded protocol primitives for optional remote workers.

Transport is intentionally not enabled here. Deployments must use HTTPS/TLS and
persist replay protection before accepting jobs from an untrusted network.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Any

MAX_PACKET_BYTES = 256 * 1024
_ALLOWED_KINDS = frozenset({
    "voice.synthesize", "avatar.render", "video.render", "research.batch",
})
_SECRET_KEY = re.compile(r"(secret|password|token|api[_-]?key|private[_-]?key|authorization)", re.IGNORECASE)


class ProtocolError(ValueError):
    """Raised when a remote packet is malformed or unsafe."""


def _canonical(data: Mapping[str, Any]) -> bytes:
    try:
        encoded = json.dumps(data, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ProtocolError("Packet must contain finite JSON values only") from exc
    if len(encoded) > MAX_PACKET_BYTES:
        raise ProtocolError("Packet exceeds the 256 KiB limit")
    return encoded


def _check_payload(value: Any, depth: int = 0) -> None:
    if depth > 12:
        raise ProtocolError("Payload nesting exceeds 12 levels")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or _SECRET_KEY.search(key):
                raise ProtocolError("Secret-like fields are forbidden in remote payloads")
            _check_payload(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_payload(item, depth + 1)
    elif not isinstance(value, (str, int, float, bool, type(None))):
        raise ProtocolError("Payload must be JSON-compatible")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ProtocolError("Non-finite numbers are forbidden")


@dataclass(frozen=True, slots=True)
class RemoteJob:
    job_id: str
    idempotency_key: str
    worker_kind: str
    payload: dict[str, Any]
    created_at: int
    expires_at: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(cls, job_id: str, idempotency_key: str, worker_kind: str,
               payload: dict[str, Any], *, ttl_seconds: int = 900,
               now: int | None = None) -> RemoteJob:
        current = int(time.time()) if now is None else now
        if worker_kind not in _ALLOWED_KINDS:
            raise ProtocolError("Worker kind is not allow-listed")
        if not job_id or len(job_id) > 128 or not idempotency_key or len(idempotency_key) > 128:
            raise ProtocolError("Invalid job identity")
        if not 1 <= ttl_seconds <= 86400:
            raise ProtocolError("Job TTL must be between 1 second and 24 hours")
        if not isinstance(payload, dict):
            raise ProtocolError("Job payload must be an object")
        _check_payload(payload)
        _canonical(payload)
        return cls(job_id, idempotency_key, worker_kind, payload, current, current + ttl_seconds)


@dataclass(frozen=True, slots=True)
class AuthenticatedPacket:
    worker_id: str
    timestamp: int
    nonce: str
    body: dict[str, Any]
    signature: str

    def unsigned(self) -> dict[str, Any]:
        return {"worker_id": self.worker_id, "timestamp": self.timestamp,
                "nonce": self.nonce, "body": self.body}


class WorkerAuthenticator:
    """HMAC-SHA256 worker authentication with timestamp and replay checks.

    Keys must be random per worker (at least 32 bytes), delivered out-of-band,
    and loaded from a secret store/environment—not committed to source or DB.
    """

    def __init__(
        self, worker_keys: Mapping[str, bytes], *,
        worker_kinds: Mapping[str, set[str]] | None = None, max_clock_skew: int = 60,
        nonce_store: SQLiteNonceStore | None = None,
    ):
        if not worker_keys or any(len(key) < 32 for key in worker_keys.values()):
            raise ValueError("Each worker needs an individual key of at least 32 bytes")
        if max_clock_skew < 1:
            raise ValueError("max_clock_skew must be positive")
        self._keys = dict(worker_keys)
        self._worker_kinds = {name: frozenset(kinds) for name, kinds in (worker_kinds or {}).items()}
        if set(self._worker_kinds) - set(self._keys):
            raise ValueError("Workload scopes reference an unknown worker")
        if any(not kinds or kinds - _ALLOWED_KINDS for kinds in self._worker_kinds.values()):
            raise ValueError("Worker workload scopes must contain allow-listed kinds")
        self._skew = max_clock_skew
        self._nonce_store = nonce_store
        self._seen: dict[str, int] = {}
        self._lock = Lock()

    def allows(self, worker_id: str, worker_kind: str) -> bool:
        """Check worker-specific workload scope; omitted scope means all safe kinds."""
        return worker_id in self._keys and worker_kind in self._worker_kinds.get(
            worker_id, _ALLOWED_KINDS
        )

    def sign(self, worker_id: str, body: dict[str, Any], *, now: int | None = None) -> AuthenticatedPacket:
        key = self._keys.get(worker_id)
        if key is None:
            raise ProtocolError("Unknown worker")
        _canonical(body)
        timestamp = int(time.time()) if now is None else now
        unsigned = {"worker_id": worker_id, "timestamp": timestamp,
                    "nonce": secrets.token_urlsafe(24), "body": body}
        signature = hmac.new(key, _canonical(unsigned), hashlib.sha256).hexdigest()
        return AuthenticatedPacket(**unsigned, signature=signature)

    def verify(self, packet: AuthenticatedPacket, *, now: int | None = None) -> dict[str, Any]:
        key = self._keys.get(packet.worker_id)
        if key is None:
            raise ProtocolError("Unknown worker")
        current = int(time.time()) if now is None else now
        if abs(current - packet.timestamp) > self._skew:
            raise ProtocolError("Packet timestamp outside permitted clock skew")
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", packet.nonce):
            raise ProtocolError("Invalid packet nonce")
        unsigned = packet.unsigned()
        expected = hmac.new(key, _canonical(unsigned), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, packet.signature):
            raise ProtocolError("Packet authentication failed")
        if self._nonce_store is not None:
            accepted = self._nonce_store.accept(
                packet.worker_id, packet.nonce, current + self._skew, now=current
            )
            if not accepted:
                raise ProtocolError("Replayed packet rejected")
        else:
            with self._lock:
                self._seen = {nonce: expiry for nonce, expiry in self._seen.items() if expiry >= current}
                replay_key = f"{packet.worker_id}:{packet.nonce}"
                if replay_key in self._seen:
                    raise ProtocolError("Replayed packet rejected")
                self._seen[replay_key] = current + self._skew
        return packet.body


def create_job_packet(auth: WorkerAuthenticator, worker_id: str, job: RemoteJob,
                      *, now: int | None = None) -> AuthenticatedPacket:
    return auth.sign(worker_id, {"type": "job.submit", "job": job.to_dict()}, now=now)


def verify_job_packet(auth: WorkerAuthenticator, packet: AuthenticatedPacket,
                      *, now: int | None = None) -> RemoteJob:
    body = auth.verify(packet, now=now)
    if body.get("type") != "job.submit" or not isinstance(body.get("job"), dict):
        raise ProtocolError("Expected a job.submit packet")
    data = body["job"]
    job = RemoteJob.create(
        data.get("job_id", ""), data.get("idempotency_key", ""),
        data.get("worker_kind", ""), data.get("payload", {}),
        ttl_seconds=data.get("expires_at", 0) - data.get("created_at", 0),
        now=data.get("created_at", 0),
    )
    if job.expires_at <= (int(time.time()) if now is None else now):
        raise ProtocolError("Remote job has expired")
    if not auth.allows(packet.worker_id, job.worker_kind):
        raise ProtocolError("Worker is not authorised for this workload kind")
    return job


def create_result_packet(auth: WorkerAuthenticator, worker_id: str, job_id: str,
                         idempotency_key: str, status: str, result: dict[str, Any],
                         *, now: int | None = None) -> AuthenticatedPacket:
    if status not in {"succeeded", "failed"}:
        raise ProtocolError("Invalid remote result status")
    _check_payload(result)
    return auth.sign(worker_id, {
        "type": "job.result", "job_id": job_id,
        "idempotency_key": idempotency_key, "status": status, "result": result,
    }, now=now)


def verify_result_packet(auth: WorkerAuthenticator, packet: AuthenticatedPacket,
                         *, expected_job_id: str, expected_idempotency_key: str,
                         now: int | None = None) -> dict[str, Any]:
    body = auth.verify(packet, now=now)
    if (body.get("type") != "job.result" or body.get("job_id") != expected_job_id
            or body.get("idempotency_key") != expected_idempotency_key
            or body.get("status") not in {"succeeded", "failed"}
            or not isinstance(body.get("result"), dict)):
        raise ProtocolError("Remote result does not match the requested job")
    _check_payload(body["result"])
    return body


class SQLiteNonceStore:
    """Persistent, atomic replay protection shared across broker restarts."""

    def __init__(self, database_path: str):
        import contextlib
        import sqlite3
        from pathlib import Path

        self.database_path = str(Path(database_path))
        with contextlib.closing(sqlite3.connect(self.database_path, timeout=10)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """CREATE TABLE IF NOT EXISTS remote_nonces (
                    worker_id TEXT NOT NULL,
                    nonce TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    PRIMARY KEY(worker_id, nonce)
                )"""
            )

    def accept(self, worker_id: str, nonce: str, expires_at: int, *, now: int) -> bool:
        import contextlib
        import sqlite3

        with contextlib.closing(
            sqlite3.connect(self.database_path, timeout=10, isolation_level=None)
        ) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM remote_nonces WHERE expires_at < ?", (now,))
                db.execute(
                    "INSERT INTO remote_nonces(worker_id, nonce, expires_at) VALUES (?, ?, ?)",
                    (worker_id, nonce, expires_at),
                )
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK")
                return False
            except Exception:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return True
