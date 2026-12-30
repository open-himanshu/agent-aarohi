"""Comprehensive audit validation tests for WealthCodeX Milestone 2 (Step 02.1).

Validates:
1. Mock-versus-Live Safety & Isolation
2. Claim Verification Hardening (outdated, opinions, estimates, conflicts, context mismatch)
3. Live Provider Error Handling & Resilience (RSS timeouts, malformed XML, URL validation)
4. Production Approval Safety (idempotency, gate bypass prevention, quarantine logic)
"""
from __future__ import annotations

import io
from unittest.mock import patch
from urllib.error import URLError

import pytest

from aarohi.database import connect, initialise
from aarohi.skills.wealthcodex.models import (
    ClaimType,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptStatus,
    TopicCandidate,
    TopicCategory,
    TopicStatus,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.providers import (
    GoogleNewsRSSResearchProvider,
    MockTopicResearchProvider,
    TopicResearchProvider,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


@pytest.fixture
def audit_service(tmp_path):
    db_path = tmp_path / "audit_wcx.db"
    initialise(db_path)
    return WealthCodeXService(db_path)


# =============================================================================
# 1. Mock-versus-Live Safety Audit
# =============================================================================

def test_mock_data_cannot_receive_production_approval(audit_service):
    """Verify scripts derived from mock sources are assigned DEMO_APPROVED, not APPROVED."""
    mock_provider = MockTopicResearchProvider()
    topics = audit_service.discover_topics(provider=mock_provider, category=TopicCategory.AI_TECH)
    topic = topics[0]
    assert topic.is_mock is True

    sources, claims = audit_service.research_topic(topic.id, provider=mock_provider)
    assert all(s.is_mock for s in sources)
    assert all(c.is_mock for c in claims)
    assert all(s.evidence_level == "mock_fixture" for s in sources)

    script, _checks = audit_service.generate_script(topic.id)
    assert script.is_mock is True
    assert script.status == ScriptStatus.DEMO_APPROVED

    # Inspect verifies media generation is blocked
    inspect_pkg = audit_service.inspect_content(topic.id)
    assert inspect_pkg["can_produce_media"] is False
    assert inspect_pkg["production_eligible"] is False
    assert inspect_pkg["data_mode"] == "mock_demo"
    assert "notice" in inspect_pkg


def test_live_topic_receives_production_approval(audit_service):
    """Verify scripts derived from genuine non-mock sources receive APPROVED status."""
    now_iso = "2026-11-24T12:00:00Z"
    live_topic = TopicCandidate(
        id="top-live-01",
        title="India AI Supercomputing Initiative Approved with $1.2 Billion Budget",
        summary="Cabinet approves major national AI mission allocating $1.2 billion for infrastructure.",
        category=TopicCategory.AI_TECH,
        source_url="https://pib.gov.in/pressrelease/12345",
        published_at=now_iso,
        discovered_at=now_iso,
        relevance_score=0.95,
        freshness_score=0.90,
        dedup_hash="hash-live-01",
        status=TopicStatus.DISCOVERED,
        is_mock=False,
    )

    class FakeLiveProvider(TopicResearchProvider):
        name = "FakeLiveNewsProvider"
        is_live = True

        def discover_topics(self, category, limit=10):
            return [live_topic]

        def fetch_sources(self, topic, limit=5):
            return [
                ResearchSource(
                    id="src-live-01",
                    topic_id=topic.id,
                    title="National AI Infrastructure Mission",
                    url="https://pib.gov.in/pressrelease/12345",
                    publisher="Press Information Bureau",
                    published_at=now_iso,
                    retrieved_at=now_iso,
                    content_snippet="Cabinet approves India AI mission allocating $1.2 billion with 10000 GPUs for research.",
                    credibility_score=0.98,
                    is_mock=False,
                    evidence_level="article",
                )
            ]

    provider = FakeLiveProvider()
    discovered = audit_service.discover_topics(provider=provider, category=TopicCategory.AI_TECH)
    assert discovered[0].is_mock is False

    sources, claims = audit_service.research_topic(live_topic.id, provider=provider)
    assert all(not s.is_mock for s in sources)
    assert all(not c.is_mock for c in claims)

    script, _checks = audit_service.generate_script(live_topic.id)
    assert script.is_mock is False
    assert script.status == ScriptStatus.APPROVED

    inspect_pkg = audit_service.inspect_content(live_topic.id)
    assert inspect_pkg["can_produce_media"] is True
    assert inspect_pkg["production_eligible"] is True
    assert inspect_pkg["data_mode"] == "live_research"
    assert "notice" not in inspect_pkg


def test_sqlite_segregates_mock_and_live_data(audit_service):
    """Verify that is_mock flag is properly persisted and queryable in SQLite."""
    # Discover mock topic
    audit_service.discover_topics(provider=MockTopicResearchProvider(), limit=1)

    with connect(audit_service.database_path) as db:
        mock_count = db.execute("SELECT COUNT(*) FROM wcx_topics WHERE is_mock=1").fetchone()[0]
        live_count = db.execute("SELECT COUNT(*) FROM wcx_topics WHERE is_mock=0").fetchone()[0]
    assert mock_count >= 1
    assert live_count == 0


# =============================================================================
# 2. Claim Verification Audit
# =============================================================================

def test_claim_verification_rejects_number_without_entity_context():
    """Numbers matching by coincidence without subject keyword co-occurrence must not verify."""
    source = ResearchSource(
        id="src-unrelated",
        topic_id="t-1",
        title="Global Weather Report",
        url="https://example.com/weather",
        publisher="Meteorology Center",
        content_snippet="The temperature in Death Valley hit 45 degrees Celsius yesterday.",
        credibility_score=0.9,
    )
    # Claim contains number 45, but subject is entirely different
    claim = FactualClaim(
        id="c-unrelated",
        topic_id="t-1",
        claim_text="Smartphone adoption among rural population surged to 45 percent",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [source])
    assert verified.verification_status == VerificationStatus.UNVERIFIED
    assert verified.confidence <= 0.20


def test_claim_verification_outdated_source_drops_to_partially_verified():
    """Sources older than 365 days must be marked PARTIALLY_VERIFIED."""
    outdated_source = ResearchSource(
        id="src-old",
        topic_id="t-1",
        title="Old Semiconductor Report",
        url="https://example.com/old",
        publisher="Legacy Analyst",
        published_at="2021-01-15T00:00:00Z",
        content_snippet="Semiconductor fabrication capacity in Taiwan reached 65% of global output.",
        credibility_score=0.95,
    )
    claim = FactualClaim(
        id="c-semi",
        topic_id="t-1",
        claim_text="Semiconductor fabrication capacity in Taiwan reached 65% of global output",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [outdated_source])
    assert verified.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "older than 365 days" in verified.evidence_text.lower()


def test_claim_verification_opinion_and_estimate_capped():
    """Opinions and estimates must not be marked fully VERIFIED."""
    source_op = ResearchSource(
        id="src-op",
        topic_id="t-1",
        title="Market Outlook",
        url="https://example.com/opinion",
        publisher="Venture Insights",
        content_snippet="Venture capital expects AI startups will dominate software markets by 2030.",
        credibility_score=0.90,
    )
    opinion_claim = FactualClaim(
        id="c-op",
        topic_id="t-1",
        claim_text="AI startups will dominate software markets by 2030 in our view",
        claim_type=ClaimType.OPINION,
    )
    v_op = ClaimVerificationEngine.verify_claim(opinion_claim, [source_op])
    assert v_op.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert v_op.confidence <= 0.50

    source_est = ResearchSource(
        id="src-est",
        topic_id="t-1",
        title="Spending Forecast",
        url="https://example.com/estimate",
        publisher="Market Forecasters",
        content_snippet="Global enterprise AI spending is projected to reach $500 billion by 2028 according to estimates.",
        credibility_score=0.90,
    )
    estimate_claim = FactualClaim(
        id="c-est",
        topic_id="t-1",
        claim_text="AI spending is projected to reach $500 billion by 2028",
        claim_type=ClaimType.ESTIMATE,
    )
    v_est = ClaimVerificationEngine.verify_claim(estimate_claim, [source_est])
    assert v_est.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert v_est.confidence <= 0.60


def test_claim_verification_detects_conflicting_numbers():
    """Conflicting numbers for the same entity across sources must trigger CONFLICTING status."""
    source_a = ResearchSource(
        id="s-a",
        topic_id="t-1",
        title="Report A",
        url="https://example.com/a",
        publisher="Publisher A",
        content_snippet="Indian e-commerce GMV crossed $112 billion in annual gross sales.",
        credibility_score=0.92,
    )
    source_b = ResearchSource(
        id="s-b",
        topic_id="t-1",
        title="Report B",
        url="https://example.com/b",
        publisher="Publisher B",
        content_snippet="Indian e-commerce GMV reached only $78 billion according to revised estimates.",
        credibility_score=0.88,
    )
    claim = FactualClaim(
        id="c-gmv",
        topic_id="t-1",
        claim_text="Indian e-commerce GMV crossed $112 billion in annual gross sales",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [source_a, source_b])
    assert verified.verification_status == VerificationStatus.CONFLICTING
    assert "conflicting numbers" in verified.conflict_notes.lower()


def test_claim_verification_deduplicates_syndicated_reporters():
    """Wire reports repeated verbatim across multiple sources must not artificially inflate count."""
    wire_source_1 = ResearchSource(
        id="s-wire-1",
        topic_id="t-1",
        title="Syndicated News A",
        url="https://example.com/wire1",
        publisher="Wire News Portal A",
        content_snippet="RBI announced monetary policy rate unchanged at 6.5 percent today.",
        credibility_score=0.9,
        evidence_level="article",
    )
    wire_source_2 = ResearchSource(
        id="s-wire-2",
        topic_id="t-1",
        title="Syndicated News B",
        url="https://example.com/wire2",
        publisher="Wire News Portal B",
        content_snippet="RBI announced monetary policy rate unchanged at 6.5 percent today.",
        credibility_score=0.9,
        evidence_level="article",
    )
    claim = FactualClaim(
        id="c-rbi",
        topic_id="t-1",
        claim_text="RBI announced monetary policy rate unchanged at 6.5 percent today",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [wire_source_1, wire_source_2])
    assert verified.verification_status == VerificationStatus.VERIFIED


# =============================================================================
# 3. Live Research Provider (GoogleNewsRSS) Resilience Audit
# =============================================================================

def test_google_news_rss_network_timeout_handled_gracefully():
    """Network timeouts must be caught safely and return an empty list without crashing."""
    provider = GoogleNewsRSSResearchProvider()
    with patch("urllib.request.urlopen", side_effect=TimeoutError("Connection timed out")):
        topics = provider.discover_topics(TopicCategory.BUSINESS, limit=5)
    assert topics == []


def test_google_news_rss_network_urlerror_handled_gracefully():
    """URLErrors must be caught safely and return an empty list without crashing."""
    provider = GoogleNewsRSSResearchProvider()
    with patch("urllib.request.urlopen", side_effect=URLError("DNS resolution failed")):
        topics = provider.discover_topics(TopicCategory.GAMING, limit=5)
    assert topics == []


def test_google_news_rss_malformed_xml_handled_gracefully():
    """Malformed XML responses must not raise unhandled exceptions."""
    provider = GoogleNewsRSSResearchProvider()
    malformed_xml = b"<rss><channel><title>Broken<item><title>Unclosed"

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    with patch("urllib.request.urlopen", return_value=FakeResponse(malformed_xml)):
        topics = provider.discover_topics(TopicCategory.AI_TECH, limit=5)
    assert topics == []


def test_google_news_rss_url_validation_rejects_unsafe_schemes():
    """Provider must reject non-http/https URL schemes."""
    assert GoogleNewsRSSResearchProvider.is_valid_url("https://news.google.com/item/1") is True
    assert GoogleNewsRSSResearchProvider.is_valid_url("http://example.com/article") is True
    assert GoogleNewsRSSResearchProvider.is_valid_url("javascript:alert(1)") is False
    assert GoogleNewsRSSResearchProvider.is_valid_url("file:///etc/passwd") is False
    assert GoogleNewsRSSResearchProvider.is_valid_url("data:text/html,<html>") is False
    assert GoogleNewsRSSResearchProvider.is_valid_url("") is False


def test_google_news_rss_evidence_level_is_rss_snippet():
    """Evidence level of Google News RSS sources must be rss_snippet, not full article."""
    provider = GoogleNewsRSSResearchProvider()
    sample_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Google News</title>
        <item>
          <title>AI Startups in Bengaluru Raise $300 Million in Q3 - Economic Times</title>
          <link>https://news.google.com/rss/articles/CBMi12345</link>
          <pubDate>Mon, 24 Nov 2026 10:00:00 GMT</pubDate>
          <description>&lt;a href="..."&gt;AI Startups in Bengaluru Raise $300 Million&lt;/a&gt;</description>
          <source url="https://economictimes.indiatimes.com">Economic Times</source>
        </item>
      </channel>
    </rss>"""

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    with patch("urllib.request.urlopen", return_value=FakeResponse(sample_rss)):
        topics = provider.discover_topics(TopicCategory.BUSINESS, limit=5)
        assert len(topics) == 1
        topic = topics[0]
        assert topic.is_mock is False

        sources = provider.fetch_sources(topic, limit=5)
        assert len(sources) == 1
        assert sources[0].evidence_level == "rss_snippet"
        assert sources[0].is_mock is False


# =============================================================================
# 4. Production Approval Safety Audit
# =============================================================================

def test_missing_source_provenance_blocks_production_approval():
    """Scripts with zero source citations must be quarantined."""
    draft = HinglishScript(
        id="scr-no-src",
        topic_id="t-1",
        version=1,
        hook="Yeh suniye market ka sabse bada update!",
        setup="Aaj kal technology industry mein bohot saare badlaav aa rahe hain.",
        core_insight="Naye models har field mein implement ho rahe hain bina kisi rukawat ke.",
        takeaway="Ab developers ko ready rehna hoga in advanced tools ke saath kaam karne ke liye.",
        call_to_action="Aarohi AI presenter ko follow karein roz ke latest updates ke liye!",
        full_text="Yeh suniye market ka sabse bada update! Aaj kal technology industry mein bohot saare badlaav aa rahe hain. Naye models har field mein implement ho rahe hain bina kisi rukawat ke. Ab developers ko ready rehna hoga in advanced tools ke saath kaam karne ke liye. Aarohi AI presenter ko follow karein roz ke latest updates ke liye!",
        word_count=58,
        estimated_duration_sec=24.6,
        status=ScriptStatus.DRAFT,
        is_mock=False,
    )
    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        draft, sources=[], verified_claims=[]
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("research sources" in r.lower() for r in reasons)


def test_sensationalist_script_is_quarantined():
    """Scripts containing clickbait / sensationalist hype must be quarantined."""
    draft = HinglishScript(
        id="scr-hype",
        topic_id="t-1",
        version=1,
        hook="Secret hack to double money discovered in India!",
        setup="Is method se 100% guaranteed profit mil sakta hai bina kisi risk ke.",
        core_insight="Paisa double karne ke liye bas yeh secret trick use karein sabhi log.",
        takeaway="Aap bhi crorepati ban sakte hain agar aap yeh steps follow karein turant.",
        call_to_action="Aarohi AI presenter ko subscribe karein aise aur hacks ke liye!",
        full_text="Secret hack to double money discovered in India! Is method se 100% guaranteed profit mil sakta hai bina kisi risk ke. Paisa double karne ke liye bas yeh secret trick use karein sabhi log. Aap bhi crorepati ban sakte hain agar aap yeh steps follow karein turant. Aarohi AI presenter ko subscribe karein aise aur hacks ke liye!",
        word_count=61,
        estimated_duration_sec=25.9,
        status=ScriptStatus.DRAFT,
        is_mock=False,
    )
    source = ResearchSource(
        id="s1", topic_id="t-1", title="Finance", url="https://example.com/f", publisher="FinNews"
    )
    claim = FactualClaim(
        id="c1", topic_id="t-1", claim_text="100%", verification_status=VerificationStatus.VERIFIED
    )
    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        draft, sources=[source], verified_claims=[claim]
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("sensationalist" in r.lower() for r in reasons)
