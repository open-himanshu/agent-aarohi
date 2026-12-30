import pytest

from aarohi.remote import ProtocolError, SQLiteNonceStore, WorkerAuthenticator
from aarohi.resource_monitor import collect_resources


def test_persistent_nonce_replay_rejected_after_authenticator_restart(tmp_path):
    store_path = str(tmp_path / "nonces.sqlite3")
    packet_signer = WorkerAuthenticator({"gpu-01": b"k" * 32})
    packet = packet_signer.sign("gpu-01", {"type": "worker.poll"}, now=100)

    first = WorkerAuthenticator(
        {"gpu-01": b"k" * 32}, nonce_store=SQLiteNonceStore(store_path)
    )
    assert first.verify(packet, now=100) == {"type": "worker.poll"}

    restarted = WorkerAuthenticator(
        {"gpu-01": b"k" * 32}, nonce_store=SQLiteNonceStore(store_path)
    )
    with pytest.raises(ProtocolError, match="Replayed"):
        restarted.verify(packet, now=100)


def test_nonce_store_expires_old_replay_records(tmp_path):
    store = SQLiteNonceStore(str(tmp_path / "nonces.sqlite3"))
    assert store.accept("gpu-01", "nonce-12345678901234567890", 100, now=90)
    assert store.accept("gpu-01", "nonce-12345678901234567890", 200, now=101)


def test_resource_monitor_returns_safe_unknowns_or_values():
    report, snapshot = collect_resources()
    assert report.source in {"psutil", "windows-api", "windows-api-fallback", "partial", "unavailable"}
    assert snapshot.internet_available is False
    assert snapshot.remote_worker_available is False
    assert report.available_memory_gb is None or report.available_memory_gb >= 0
    assert report.total_memory_gb is None or report.total_memory_gb > 0
