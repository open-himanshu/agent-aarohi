"""Regression tests for STEP 02.7.4 (WCX-05 through WCX-08)."""
from __future__ import annotations

import io
import json
import socket
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from aarohi.database import SCHEMA_VERSION, connect, initialise
from aarohi.skills.wealthcodex.article_retriever import (
    ArticleRetrievalResult,
    MockArticleRetriever,
    PinnedIPConnectionManager,
    SafeArticleRetriever,
    validate_url_and_destination,
)
from aarohi.skills.wealthcodex.freshness import parse_publication_date
from aarohi.skills.wealthcodex.models import (
    EvidenceLevel,
    FactualClaim,
    ResearchSource,
    ScriptStatus,
    TopicCandidate,
    TopicCategory,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.providers import (
    GoogleNewsRSSResearchProvider,
    TopicResearchProvider,
)
from aarohi.skills.wealthcodex.script_generator import OllamaScriptGenerationProvider
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


def _insert_minimal_topic(db: sqlite3.Connection, topic_id: str, *, is_mock: int = 0) -> None:
    now = datetime.now(UTC).isoformat()
    db.execute(
        """INSERT INTO wcx_topics (
            id, title, summary, category, source_url, published_at, discovered_at,
            relevance_score, freshness_score, dedup_hash, is_mock, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            topic_id,
            f"Topic {topic_id}",
            "Summary",
            "ai_tech",
            f"https://example.com/{topic_id}",
            now,
            now,
            0.9,
            0.9,
            f"hash-{topic_id}",
            is_mock,
            "scripted",
            now,
            now,
        ),
    )


def _insert_minimal_script(db: sqlite3.Connection, script_id: str, topic_id: str, *, status: str, is_mock: int) -> None:
    now = datetime.now(UTC).isoformat()
    db.execute(
        """INSERT INTO wcx_scripts (
            id, topic_id, version, hook, setup, core_insight, takeaway, call_to_action,
            full_text, word_count, estimated_duration_sec, language, status,
            quarantine_reasons_json, is_mock, claim_mappings_json, assertions_json,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            script_id,
            topic_id,
            1,
            "Hook text.",
            "Setup text.",
            "Core insight text.",
            "Takeaway text.",
            "Call to action text.",
            "Hook text. Setup text. Core insight text. Takeaway text. Call to action text.",
            12,
            5.1,
            "hinglish_roman",
            status,
            json.dumps(["quarantined reason"] if status == "quarantined" else []),
            is_mock,
            "[]",
            "[]",
            now,
            now,
        ),
    )


class _StubSingleSourceProvider(TopicResearchProvider):
    name = "stub_single"
    is_live = True

    def __init__(self, topic: TopicCandidate, source: ResearchSource):
        self._topic = topic
        self._source = source

    def discover_topics(self, category=None, limit=10):
        return [self._topic]

    def fetch_sources(self, topic, limit=5):
        return [self._source]


# =============================================================================
# WCX-05 — Preserve quarantine & editorial status across initialise()
# =============================================================================


class TestWcx05QuarantinePreservation:
    def test_quarantined_and_draft_mock_scripts_preserved_across_repeated_initialise(self, tmp_path: Path):
        db_path = tmp_path / "wcx05.db"
        initialise(db_path)

        with connect(db_path) as db:
            for idx, (st, flag) in enumerate(
                [
                    ("quarantined", 1),
                    ("draft", 1),
                    ("demo_approved", 1),
                    ("approved", 0),  # legacy pre-v8 approved mock row
                ],
                start=1,
            ):
                tid = f"mock-top-{idx}"
                _insert_minimal_topic(db, tid, is_mock=1)
                _insert_minimal_script(db, f"scr-{idx}", tid, status=st, is_mock=flag)
            db.commit()

        # Run initialise repeatedly; quarantined/draft/demo_approved must stay untouched,
        # while legacy approved mock scripts downgrade to demo_approved.
        for _ in range(3):
            initialise(db_path)

        with connect(db_path) as db:
            rows = {
                r["id"]: (r["status"], r["is_mock"])
                for r in db.execute("SELECT id, status, is_mock FROM wcx_scripts")
            }
            assert rows["scr-1"] == ("quarantined", 1)
            assert rows["scr-2"] == ("draft", 1)
            assert rows["scr-3"] == ("demo_approved", 1)
            assert rows["scr-4"] == ("demo_approved", 1)

    def test_legacy_v11_db_upgrades_to_v12_preserving_quarantine_and_sources(self, tmp_path: Path):
        db_path = tmp_path / "legacy_v11.db"
        initialise(db_path)
        now = datetime.now(UTC).isoformat()

        # Simulate pre-v12 state: v11 wcx_sources without final_url / CHECK(evidence_level)
        # and v11 wcx_claims without HUMAN_REVIEW_REQUIRED, plus a quarantined mock script.
        with connect(db_path) as db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.executescript(
                """
                DROP TABLE wcx_claims;
                DROP TABLE wcx_sources;
                CREATE TABLE wcx_sources (
                    id TEXT PRIMARY KEY,
                    topic_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    publisher TEXT NOT NULL,
                    published_at TEXT,
                    retrieved_at TEXT NOT NULL,
                    content_snippet TEXT,
                    credibility_score REAL NOT NULL DEFAULT 1.0,
                    is_mock INTEGER NOT NULL DEFAULT 0,
                    evidence_level TEXT NOT NULL DEFAULT 'article',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
                    UNIQUE(topic_id, url)
                );
                CREATE TABLE wcx_claims (
                    id TEXT PRIMARY KEY,
                    topic_id TEXT NOT NULL,
                    source_id TEXT,
                    origin_source_id TEXT,
                    claim_text TEXT NOT NULL,
                    claim_type TEXT NOT NULL DEFAULT 'fact',
                    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
                    confidence REAL NOT NULL DEFAULT 0.0,
                    evidence_text TEXT,
                    conflict_notes TEXT,
                    is_mock INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
                    FOREIGN KEY(source_id) REFERENCES wcx_sources(id) ON DELETE SET NULL
                );
                """
            )
            _insert_minimal_topic(db, "mock-legacy-1", is_mock=1)
            _insert_minimal_topic(db, "live-legacy-1", is_mock=0)
            _insert_minimal_script(db, "scr-legacy-q", "mock-legacy-1", status="quarantined", is_mock=1)
            db.execute(
                """INSERT INTO wcx_sources
                (id, topic_id, title, url, publisher, published_at, retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at)
                VALUES ('src-legacy-1', 'live-legacy-1', 'Legacy Snippet', 'https://legacy-news.org/item', 'Pub', ?, ?, 'Snippet body', 0.8, 0, 'snippet', ?)""",
                (now, now, now),
            )
            db.execute(
                """INSERT INTO wcx_claims
                (id, topic_id, source_id, origin_source_id, claim_text, claim_type, verification_status, confidence, evidence_text, conflict_notes, is_mock, created_at, updated_at)
                VALUES ('clm-legacy-1', 'live-legacy-1', 'src-legacy-1', 'src-legacy-1', 'Legacy fact claim', 'fact', 'VERIFIED', 0.9, 'Evidence', '', 0, ?, ?)""",
                (now, now),
            )
            db.execute("PRAGMA user_version = 11")
            db.commit()

        initialise(db_path)
        initialise(db_path)

        with connect(db_path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            src = db.execute("SELECT url, final_url, evidence_level FROM wcx_sources WHERE id='src-legacy-1'").fetchone()
            assert src["url"] == "https://legacy-news.org/item"
            assert src["final_url"] is None
            assert src["evidence_level"] == "rss_snippet"
            scr = db.execute("SELECT status, is_mock FROM wcx_scripts WHERE id='scr-legacy-q'").fetchone()
            assert scr["status"] == "quarantined"
            assert scr["is_mock"] == 1
            clm = db.execute("SELECT claim_text, verification_status FROM wcx_claims WHERE id='clm-legacy-1'").fetchone()
            assert clm["claim_text"] == "Legacy fact claim"
            assert clm["verification_status"] == "VERIFIED"


# =============================================================================
# WCX-06 — Preserve redirect destination provenance (final_url)
# =============================================================================


class TestWcx06RedirectProvenance:
    def test_pinned_fetch_tracks_multi_hop_redirect_final_url(self, monkeypatch):
        """Multi-hop HTTP redirects via PinnedIPConnectionManager record final destination separately."""
        responses = [
            (302, {"Location": "/step-2"}, b""),
            (301, {"Location": "https://cdn.example.com/final-article"}, b""),
            (
                200,
                {"Content-Type": "text/html; charset=utf-8"},
                (
                    b"<html><body><article><p>First verified sentence with clear economic metrics here. "
                    b"Second verified sentence reporting concrete annual capital investment data. "
                    b"Third verified sentence providing detailed industry disclosure context.</p></article></body></html>"
                ),
            ),
        ]
        captured_hosts: list[str] = []

        class _FakeHTTPResponse:
            def __init__(self, status: int, headers: dict[str, str], body: bytes):
                self.status = status
                self._headers = headers
                self._body = io.BytesIO(body)

            def getheader(self, name: str, default=None):
                return self._headers.get(name, default)

            def getheaders(self):
                return list(self._headers.items())

            def read(self, amt: int = -1) -> bytes:
                return self._body.read(amt)

        class _FakeConn:
            def __init__(self, host, port=None, timeout=None):
                captured_hosts.append(host)
                self.sock = None

            def request(self, method, selector, headers=None):
                pass

            def getresponse(self):
                st, hdrs, body = responses.pop(0)
                return _FakeHTTPResponse(st, hdrs, body)

            def close(self):
                pass

        class _FakeSocket:
            def settimeout(self, t):
                pass

            def close(self):
                pass

        class _FakeSSLContext:
            def wrap_socket(self, sock, server_hostname=None):
                return sock

        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, proto=0: [(socket.AF_INET, socket.SOCK_STREAM, proto, "", ("93.184.216.34", port))],
        )
        monkeypatch.setattr(socket, "create_connection", lambda addr, timeout=None: _FakeSocket())
        monkeypatch.setattr("http.client.HTTPConnection", _FakeConn)
        monkeypatch.setattr("http.client.HTTPSConnection", _FakeConn)
        monkeypatch.setattr("ssl.create_default_context", lambda cafile=None: _FakeSSLContext())

        resp = PinnedIPConnectionManager.fetch("http://origin.example.com/start")
        assert resp.final_url == "https://cdn.example.com/final-article"
        assert captured_hosts == ["origin.example.com", "origin.example.com", "cdn.example.com"]

    def test_off_primary_redirect_downgrades_evidence_and_persists_final_url(self, tmp_path: Path, monkeypatch):
        """A primary-domain URL redirecting to a non-primary host must downgrade and persist final_url."""
        db_path = tmp_path / "wcx06.db"
        initialise(db_path)

        html = (
            b"<html><body><article>"
            b"<p>Official market commentary reports 18 percent sector expansion across major regional transit hubs in India during FY 2026. "
            b"Analysts cite verified infrastructure capital inflows totaling $2.5 billion deployed across four consecutive fiscal quarters. "
            b"Exchange disclosures further confirm significantly higher institutional equity participation and sustained long-term bond allocations throughout the year.</p>"
            b"</article></body></html>"
        )

        fake_resp = MagicMock()
        fake_resp.status = 200
        fake_resp.geturl.return_value = "https://blog.reposter.example.com/copied-release"
        fake_resp.headers.get_content_type.return_value = "text/html"
        fake_resp.read.return_value = html
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        monkeypatch.setattr("urllib.request.urlopen", MagicMock(return_value=fake_resp))
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))],
        )

        retriever = SafeArticleRetriever()
        res = retriever.retrieve("https://pib.gov.in/PressReleasePage.aspx?PRID=999")
        assert res.status == "success"
        assert res.url == "https://pib.gov.in/PressReleasePage.aspx?PRID=999"
        assert res.final_url == "https://blog.reposter.example.com/copied-release"
        assert res.evidence_level == EvidenceLevel.ARTICLE

        now = datetime.now(UTC).isoformat()
        topic = TopicCandidate(
            id="top-redirect-1",
            title="Infrastructure Capital Inflows",
            summary="Sector growth metrics",
            category=TopicCategory.BUSINESS,
            source_url="https://pib.gov.in/PressReleasePage.aspx?PRID=999",
            published_at=now,
            discovered_at=now,
            is_mock=False,
        )
        src = ResearchSource(
            id="src-redirect-1",
            topic_id=topic.id,
            title="PIB Release Link",
            url="https://pib.gov.in/PressReleasePage.aspx?PRID=999",
            publisher="PIB",
            published_at=now,
            content_snippet="Market commentary reports 18 percent sector expansion.",
            evidence_level=EvidenceLevel.RSS_SNIPPET,
            is_mock=False,
        )
        service = WealthCodeXService(db_path, article_retriever=retriever)
        provider = _StubSingleSourceProvider(topic, src)
        service.discover_topics(provider=provider)
        persisted_sources, _ = service.research_topic(topic.id, provider=provider, retriever=retriever)

        assert len(persisted_sources) == 1
        ps = persisted_sources[0]
        assert ps.url == "https://pib.gov.in/PressReleasePage.aspx?PRID=999"
        assert ps.final_url == "https://blog.reposter.example.com/copied-release"
        assert ps.evidence_level == EvidenceLevel.ARTICLE

        stored = service.get_sources_for_topic(topic.id)
        assert stored[0].url == "https://pib.gov.in/PressReleasePage.aspx?PRID=999"
        assert stored[0].final_url == "https://blog.reposter.example.com/copied-release"
        assert stored[0].evidence_level == EvidenceLevel.ARTICLE

    def test_blocked_redirect_leaves_final_url_none_and_duplicate_refresh_adds_final_url(self, tmp_path: Path):
        db_path = tmp_path / "wcx06_dup.db"
        initialise(db_path)
        now = datetime.now(UTC).isoformat()
        orig_url = "https://news.example.com/article-1"

        topic = TopicCandidate(
            id="top-dup-url",
            title="AI Compute Growth",
            summary="Compute allocation update",
            category=TopicCategory.AI_TECH,
            source_url=orig_url,
            published_at=now,
            discovered_at=now,
            is_mock=False,
        )
        initial_src = ResearchSource(
            id="src-dup-1",
            topic_id=topic.id,
            title="RSS Feed Link",
            url=orig_url,
            publisher="Feed",
            published_at=now,
            content_snippet="AI compute capacity grew 40% across tier-1 cloud data centers.",
            evidence_level=EvidenceLevel.RSS_SNIPPET,
            is_mock=False,
        )
        blocked_retriever = MockArticleRetriever(
            custom_responses={
                orig_url: ArticleRetrievalResult(
                    url=orig_url,
                    status="blocked",
                    error_message="SSRF blocked redirect to private IP",
                    evidence_level=EvidenceLevel.RSS_SNIPPET,
                    final_url=None,
                )
            }
        )
        service = WealthCodeXService(db_path, article_retriever=blocked_retriever)
        provider = _StubSingleSourceProvider(topic, initial_src)
        service.discover_topics(provider=provider)
        res1, _ = service.research_topic(topic.id, provider=provider, retriever=blocked_retriever)
        assert res1[0].url == orig_url
        assert res1[0].final_url is None
        assert res1[0].evidence_level == EvidenceLevel.RSS_SNIPPET

        # Second run succeeds with a redirected final_url and upgrades canonical source row
        upgraded_src = ResearchSource(
            id="src-dup-2",
            topic_id=topic.id,
            title="RSS Feed Link",
            url=orig_url,
            publisher="Feed",
            published_at=now,
            content_snippet="AI compute capacity grew 40% across tier-1 cloud data centers.",
            evidence_level=EvidenceLevel.RSS_SNIPPET,
            is_mock=False,
        )
        success_retriever = MockArticleRetriever(
            custom_responses={
                orig_url: ArticleRetrievalResult(
                    url=orig_url,
                    final_url="https://publisher.example.com/ai-compute-growth",
                    status="success",
                    content=(
                        "AI compute capacity grew 40% across tier-1 cloud data centers in 2026. "
                        "Independent benchmarks confirm sustained enterprise investment levels. "
                        "Hardware suppliers expanded accelerator shipments throughout fiscal Q3."
                    ),
                    evidence_level=EvidenceLevel.ARTICLE,
                    publisher="Publisher Daily",
                )
            }
        )
        provider2 = _StubSingleSourceProvider(topic, upgraded_src)
        res2, _ = service.research_topic(topic.id, provider=provider2, retriever=success_retriever)
        assert res2[0].id == "src-dup-1"
        assert res2[0].url == orig_url
        assert res2[0].final_url == "https://publisher.example.com/ai-compute-growth"
        assert res2[0].evidence_level == EvidenceLevel.ARTICLE


# =============================================================================
# WCX-07 — Bounded HTTP reads, timeout preservation & local-only Ollama/trusted RSS
# =============================================================================


class TestWcx07BoundedReadsAndLocalUrls:
    def test_ollama_rejects_remote_userinfo_and_bad_schemes_accepts_loopback(self):
        for bad_url in (
            "https://api.openai.com",
            "http://192.168.1.50:11434",
            "http://user:pass@127.0.0.1:11434",
            "file:///tmp/ollama",
            "ftp://localhost:11434",
            "http://localhost.attacker.com:11434",
        ):
            with pytest.raises(ValueError):
                OllamaScriptGenerationProvider(base_url=bad_url)

        for good_url in (
            "http://127.0.0.1:11434",
            "http://localhost:11434/",
            "http://[::1]:11434",
        ):
            prov = OllamaScriptGenerationProvider(base_url=good_url)
            assert prov.base_url.startswith("http://")

        with pytest.raises(ValueError):
            OllamaScriptGenerationProvider(timeout=0)
        with pytest.raises(ValueError):
            OllamaScriptGenerationProvider(max_bytes=0)

    def test_ollama_rejects_oversized_malformed_and_timeout_cleanly_to_fallback(self, monkeypatch):
        now = datetime.now(UTC).isoformat()
        topic = TopicCandidate(
            id="top-ol-1",
            title="RBI Repo Policy Update",
            summary="Central bank decision",
            category=TopicCategory.BUSINESS,
            published_at=now,
            discovered_at=now,
        )
        source = ResearchSource(
            id="src-ol-1",
            topic_id=topic.id,
            title="RBI Release",
            url="https://rbi.org.in/press",
            publisher="RBI",
            content_snippet="RBI maintained the repo rate at 6.5 percent in its latest policy meeting.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        )
        claim = FactualClaim(
            id="clm-ol-1",
            topic_id=topic.id,
            source_id=source.id,
            origin_source_id=source.id,
            claim_text="RBI maintained the repo rate at 6.5 percent",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="RBI maintained the repo rate at 6.5 percent in its latest policy meeting.",
        )

        sentinel_fallback = MagicMock()
        sentinel_fallback.generate.return_value = "FALLBACK_SCRIPT"

        read_sizes: list[int] = []
        observed_timeouts: list[float] = []

        class _FakeResp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, n: int = -1) -> bytes:
                read_sizes.append(n)
                return self._payload[:n] if n >= 0 else self._payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        # Case 1: Oversized response (> max_bytes) must use max_bytes + 1 and fall back
        prov = OllamaScriptGenerationProvider(fallback=sentinel_fallback, timeout=12.5, max_bytes=128)
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: (observed_timeouts.append(timeout) or _FakeResp(b"x" * 200)),
        )
        assert prov.generate(topic, [source], [claim]) == "FALLBACK_SCRIPT"
        assert read_sizes == [129]
        assert observed_timeouts == [12.5]

        # Case 2: Non-object JSON ([]) -> fallback
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: _FakeResp(b"[]"),
        )
        assert prov.generate(topic, [source], [claim]) == "FALLBACK_SCRIPT"

        # Case 3: Timeout -> fallback
        def _timeout(*args, **kwargs):
            raise TimeoutError("timed out")

        monkeypatch.setattr("urllib.request.urlopen", _timeout)
        assert prov.generate(topic, [source], [claim]) == "FALLBACK_SCRIPT"

    def test_google_news_rss_validates_endpoint_rejects_oversized_redirect_and_bad_xml(self, monkeypatch):
        for bad_feed in (
            "http://news.google.com/rss/search",
            "https://evil.example.com/rss/search",
            "https://news.google.com/other",
            "https://user@news.google.com/rss/search",
        ):
            with pytest.raises(ValueError):
                GoogleNewsRSSResearchProvider(feed_base_url=bad_feed)

        read_sizes: list[int] = []
        observed_timeouts: list[float] = []

        class _FakeRSSResp:
            def __init__(self, body: bytes, final_url: str = "https://news.google.com/rss/search?q=ai"):
                self._body = body
                self._url = final_url

            def geturl(self) -> str:
                return self._url

            def read(self, n: int = -1) -> bytes:
                read_sizes.append(n)
                return self._body[:n] if n >= 0 else self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        provider = GoogleNewsRSSResearchProvider(timeout=7.5, max_bytes=256)

        # Oversized XML even if truncated prefix looks partially well-formed must reject ([]), never truncate
        huge_xml = b"<rss><channel><item><title>T</title><link>https://a.com</link></item>" + b" " * 300
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: (observed_timeouts.append(timeout) or _FakeRSSResp(huge_xml)),
        )
        assert provider._fetch_rss_items("ai", 5) == []
        assert read_sizes == [257]
        assert observed_timeouts == [7.5]

        # Untrusted redirect target rejected
        valid_small_xml = b"<rss><channel><item><title>T</title><link>https://a.com</link></item></channel></rss>"
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: _FakeRSSResp(valid_small_xml, final_url="https://evil.com/rss"),
        )
        assert provider._fetch_rss_items("ai", 5) == []

        # Malformed XML returns []
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: _FakeRSSResp(b"<rss><unclosed>"),
        )
        assert provider._fetch_rss_items("ai", 5) == []

        # Valid XML parses cleanly
        monkeypatch.setattr(
            "urllib.request.urlopen",
            lambda req, timeout=None: _FakeRSSResp(valid_small_xml),
        )
        parsed = provider._fetch_rss_items("ai", 5)
        assert len(parsed) == 1
        assert parsed[0]["title"] == "T"

    def test_article_retriever_rejects_oversized_payload_without_truncation(self, monkeypatch):
        oversized_html = (
            b"<html><body><article><p>"
            + b"Substantive financial report sentence with sufficient words. " * 20
            + b"</p></article></body></html>"
        )
        fake_resp = MagicMock()
        fake_resp.geturl.return_value = "https://news.example.com/big-story"
        fake_resp.headers.get_content_type.return_value = "text/html"
        fake_resp.read.side_effect = lambda n=-1: oversized_html[:n] if n >= 0 else oversized_html
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        monkeypatch.setattr("urllib.request.urlopen", MagicMock(return_value=fake_resp))
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))],
        )

        retriever = SafeArticleRetriever(timeout=4.5, max_bytes=300)
        res = retriever.retrieve("https://news.example.com/big-story")
        assert res.is_success is False
        assert res.status == "failed"
        assert res.evidence_level == EvidenceLevel.RSS_SNIPPET
        assert "exceeded maximum" in (res.error_message or "").lower()
        fake_resp.read.assert_called_once_with(301)


# =============================================================================
# WCX-08 — Security boundaries, DB integrity, enum defaults & boundary checks
# =============================================================================


class TestWcx08SecurityIntegrityAndBoundaryHardening:
    def test_primary_source_validation_rejects_non_http_and_userinfo_urls(self):
        for retriever in (SafeArticleRetriever(), MockArticleRetriever()):
            assert retriever.is_primary_source("https://pib.gov.in/press/1") is True
            assert retriever.is_primary_source("http://www.sec.gov/filing") is True
            assert retriever.is_primary_source("javascript://sec.gov/alert(1)") is False
            assert retriever.is_primary_source("file://pib.gov.in/etc/passwd") is False
            assert retriever.is_primary_source("ftp://rbi.org.in/report.pdf") is False
            assert retriever.is_primary_source("https://attacker:secret@pib.gov.in/press/1") is False
            assert retriever.is_primary_source("https://sec.gov.attacker.com/fake") is False

    def test_ssrf_ip_literals_blocked_directly_without_falling_into_getaddrinfo(self, monkeypatch):
        def _fail_getaddrinfo(*args, **kwargs):
            raise AssertionError("socket.getaddrinfo must not be called for IP literals")

        monkeypatch.setattr(socket, "getaddrinfo", _fail_getaddrinfo)

        for blocked_url in (
            "http://127.0.0.1/internal",
            "http://169.254.169.254/latest/meta-data",
            "http://10.0.0.5:8080/admin",
            "http://[::1]/loopback",
            "https://[fec0::1]/site-local",
            "https://[::ffff:127.0.0.1]/mapped",
        ):
            safe, _reason = validate_url_and_destination(blocked_url)
            assert safe is False
            with pytest.raises(ValueError):
                PinnedIPConnectionManager.fetch(blocked_url)

    def test_v12_database_check_constraints_and_human_review_required(self, tmp_path: Path):
        db_path = tmp_path / "constraints.db"
        initialise(db_path)
        now = datetime.now(UTC).isoformat()

        with connect(db_path) as db:
            _insert_minimal_topic(db, "top-chk-1", is_mock=0)
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(
                    """INSERT INTO wcx_sources
                    (id, topic_id, title, url, publisher, retrieved_at, is_mock, evidence_level, created_at)
                    VALUES ('s-bad-ev', 'top-chk-1', 'T', 'https://example.com/1', 'P', ?, 0, 'invalid_level', ?)""",
                    (now, now),
                )
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(
                    """INSERT INTO wcx_sources
                    (id, topic_id, title, url, publisher, retrieved_at, is_mock, evidence_level, created_at)
                    VALUES ('s-bad-mock', 'top-chk-1', 'T', 'https://example.com/2', 'P', ?, 2, 'article', ?)""",
                    (now, now),
                )

            db.execute(
                """INSERT INTO wcx_sources
                (id, topic_id, title, url, publisher, retrieved_at, is_mock, evidence_level, created_at)
                VALUES ('s-ok', 'top-chk-1', 'T', 'https://example.com/ok', 'P', ?, 0, 'article', ?)""",
                (now, now),
            )
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(
                    """INSERT INTO wcx_claims
                    (id, topic_id, source_id, claim_text, verification_status, created_at, updated_at)
                    VALUES ('c-bad-status', 'top-chk-1', 's-ok', 'Claim', 'NOT_A_STATUS', ?, ?)""",
                    (now, now),
                )

            # HUMAN_REVIEW_REQUIRED must now succeed under v12 CHECK constraint
            db.execute(
                """INSERT INTO wcx_claims
                (id, topic_id, source_id, claim_text, verification_status, created_at, updated_at)
                VALUES ('c-human-rev', 'top-chk-1', 's-ok', 'Sensitive claim', 'HUMAN_REVIEW_REQUIRED', ?, ?)""",
                (now, now),
            )
            db.commit()

        claims = WealthCodeXService(db_path).get_claims_for_topic("top-chk-1")
        assert len(claims) == 1
        assert claims[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED

    def test_service_deserialization_fail_closed_defaults_and_lowercase_assertion_status(self, tmp_path: Path):
        db_path = tmp_path / "deser.db"
        initialise(db_path)
        now = datetime.now(UTC).isoformat()

        assertions_payload = json.dumps(
            [
                {
                    "id": "ast-1",
                    "script_id": "scr-deser",
                    "section": "hook",
                    "assertion_text": "Hook text.",
                    "assertion_type": "FACTUAL",
                    # missing verification_status previously defaulted to invalid lowercase "unverified"
                }
            ]
        )
        with connect(db_path) as db:
            _insert_minimal_topic(db, "top-deser", is_mock=0)
            db.execute(
                """INSERT INTO wcx_scripts (
                    id, topic_id, version, hook, setup, core_insight, takeaway, call_to_action,
                    full_text, word_count, estimated_duration_sec, language, status,
                    quarantine_reasons_json, is_mock, claim_mappings_json, assertions_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "scr-deser",
                    "top-deser",
                    1,
                    "Hook text.",
                    "Setup text.",
                    "Core text.",
                    "Takeaway text.",
                    "CTA text.",
                    "Hook text. Setup text. Core text. Takeaway text. CTA text.",
                    10,
                    4.2,
                    "hinglish_roman",
                    "quarantined",
                    "[]",
                    0,
                    "[]",
                    assertions_payload,
                    now,
                    now,
                ),
            )
            db.commit()

        service = WealthCodeXService(db_path)
        script = service.get_script_by_topic("top-deser")
        assert script is not None
        assert script.status == ScriptStatus.QUARANTINED
        assert len(script.assertions) == 1
        assert script.assertions[0].verification_status == VerificationStatus.UNVERIFIED
        assert script.assertions[0].assertion_type.value == "factual"

        # Verify ResearchSource defaults unknown/empty level safely to RSS_SNIPPET (never fails open to article)
        assert ResearchSource(
            id="s1", topic_id="t1", title="T", url="https://e.com", publisher="P", evidence_level=""
        ).evidence_level == EvidenceLevel.RSS_SNIPPET
        assert ResearchSource(
            id="s2", topic_id="t1", title="T", url="https://e.com", publisher="P", evidence_level="ARTICLE"
        ).evidence_level == EvidenceLevel.ARTICLE

    def test_freshness_fractional_iso8601_and_outdated_365_day_boundary(self):
        parsed = parse_publication_date("2026-11-20T08:15:30.123456+05:30")
        assert parsed is not None
        assert parsed == datetime(2026, 11, 20, 2, 45, 30, 123456, tzinfo=UTC)

        ref = datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)
        exactly_365 = (ref - timedelta(days=365)).isoformat()
        over_365 = (ref - timedelta(days=365, seconds=1)).isoformat()
        assert ClaimVerificationEngine._is_outdated(exactly_365, reference_time=ref) is False
        assert ClaimVerificationEngine._is_outdated(over_365, reference_time=ref) is True

    def test_connect_closes_sqlite_handle_even_on_exception_and_dry_run_semantics(self, tmp_path: Path):
        db_path = tmp_path / "cleanup.db"
        initialise(db_path)

        with pytest.raises(RuntimeError, match="forced failure"), connect(db_path) as db:
            db.execute("SELECT 1").fetchone()
            raise RuntimeError("forced failure")

        # On Windows an unclosed sqlite3 handle raises PermissionError on unlink().
        db_path.unlink()
        assert not db_path.exists()

        # Verify clear execution_mode and dry_run_semantics distinction for True vs False
        pipeline_db = tmp_path / "pipeline.db"
        initialise(pipeline_db)
        service = WealthCodeXService(pipeline_db)
        res_dry = service.run_daily_pipeline(category=TopicCategory.GAMING, dry_run=True)
        res_live_flag = service.run_daily_pipeline(category=TopicCategory.GAMING, dry_run=False)
        assert res_dry["execution_mode"] == "phase2_editorial_dry_run"
        assert res_live_flag["execution_mode"] == "phase2_editorial_only"
        assert res_dry["media_rendered"] is False and res_dry["published"] is False
        assert res_live_flag["media_rendered"] is False and res_live_flag["published"] is False
        assert res_dry["dry_run_semantics"] != res_live_flag["dry_run_semantics"]
