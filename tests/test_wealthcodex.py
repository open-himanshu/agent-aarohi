"""Unit and integration tests for WealthCodeX editorial workflow (Milestone 2)."""
from __future__ import annotations

import pytest

from aarohi.database import connect, initialise
from aarohi.skills.wealthcodex.models import (
    ClaimType,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptStatus,
    TopicCategory,
    TopicStatus,
    VerificationStatus,
    compute_dedup_hash,
)
from aarohi.skills.wealthcodex.providers import (
    MockTopicResearchProvider,
    RollingCategoryDistributor,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.script_generator import (
    estimate_duration_seconds,
)
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


@pytest.fixture
def wcx_service(tmp_path):
    db_path = tmp_path / "test_wcx.db"
    initialise(db_path)
    return WealthCodeXService(db_path)


# -----------------------------------------------------------------------------
# 1. Topic discovery & category distribution
# -----------------------------------------------------------------------------

def test_topic_discovery_with_mock_provider(wcx_service):
    provider = MockTopicResearchProvider()
    topics = wcx_service.discover_topics(provider=provider, category=TopicCategory.GAMING)
    assert len(topics) >= 1
    for t in topics:
        assert t.category == TopicCategory.GAMING
        assert t.title
        assert t.summary
        assert t.dedup_hash


def test_rolling_category_distribution_logic():
    # Empty counts should favor GAMING (50% target)
    assert RollingCategoryDistributor.next_category({}) == TopicCategory.GAMING

    # If GAMING has 5, AI has 0, Business has 0 -> AI should be next (30% vs 20%)
    counts = {TopicCategory.GAMING: 5, TopicCategory.AI_TECH: 0, TopicCategory.BUSINESS: 0}
    assert RollingCategoryDistributor.next_category(counts) == TopicCategory.AI_TECH

    # If GAMING has 5, AI has 3, Business has 0 -> Business should be next
    counts = {TopicCategory.GAMING: 5, TopicCategory.AI_TECH: 3, TopicCategory.BUSINESS: 0}
    assert RollingCategoryDistributor.next_category(counts) == TopicCategory.BUSINESS


def test_duplicate_topic_detection_via_dedup_hash(wcx_service):
    provider = MockTopicResearchProvider()
    first_run = wcx_service.discover_topics(provider=provider, category=TopicCategory.GAMING)
    initial_count = len(first_run)

    # Re-running discovery should not create duplicate rows in SQLite
    second_run = wcx_service.discover_topics(provider=provider, category=TopicCategory.GAMING)
    assert len(second_run) == initial_count

    with connect(wcx_service.database_path) as db:
        total_rows = db.execute("SELECT COUNT(*) FROM wcx_topics").fetchone()[0]
    assert total_rows == initial_count


def test_dedup_hash_is_deterministic_and_whitespace_invariant():
    h1 = compute_dedup_hash("Gaming Market In India", "https://example.com/1")
    h2 = compute_dedup_hash("  gaming market   in india  ", "HTTPS://EXAMPLE.COM/1")
    assert h1 == h2


# -----------------------------------------------------------------------------
# 2. Source Provenance & Research Persistence
# -----------------------------------------------------------------------------

def test_source_provenance_and_claim_extraction(wcx_service):
    provider = MockTopicResearchProvider()
    topics = wcx_service.discover_topics(provider=provider, category=TopicCategory.GAMING)
    topic = topics[0]

    sources, claims = wcx_service.research_topic(topic.id, provider=provider)
    assert len(sources) >= 1
    assert len(claims) >= 1

    # Verify sources are persisted in SQLite
    db_sources = wcx_service.get_sources_for_topic(topic.id)
    assert len(db_sources) == len(sources)
    for s in db_sources:
        assert s.publisher
        assert s.url.startswith("http")

    # Verify topic status changed to RESEARCHED
    updated_topic = wcx_service.get_topic(topic.id)
    assert updated_topic.status == TopicStatus.RESEARCHED


# -----------------------------------------------------------------------------
# 3. Claim Verification Gate & Conflicts
# -----------------------------------------------------------------------------

def test_claim_verification_statuses():
    source = ResearchSource(
        id="src-1",
        topic_id="t-1",
        title="Gaming Report",
        url="https://example.com/rep",
        publisher="Lumikai",
        content_snippet="India gaming market reached $3.8 billion in revenue with 22% growth.",
        credibility_score=0.95,
        evidence_level="article",
    )

    # 1. Perfectly verified claim backed by article content
    verified_claim = FactualClaim(
        id="c-1",
        topic_id="t-1",
        claim_text="India gaming market reached $3.8 billion in revenue",
        claim_type=ClaimType.STATISTIC,
    )
    v1 = ClaimVerificationEngine.verify_claim(verified_claim, [source])
    assert v1.verification_status == VerificationStatus.VERIFIED
    assert v1.confidence >= 0.75
    assert not v1.conflict_notes

    # 1b. Discovery RSS snippet alone must NOT establish a claim as VERIFIED
    snippet_source = ResearchSource(
        id="src-rss",
        topic_id="t-1",
        title="Gaming RSS",
        url="https://example.com/rss",
        publisher="News Feed",
        content_snippet="India gaming market reached $3.8 billion in revenue with 22% growth.",
        credibility_score=0.95,
        evidence_level="rss_snippet",
    )
    v_snippet = ClaimVerificationEngine.verify_claim(verified_claim, [snippet_source])
    assert v_snippet.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "[RSS SNIPPET ONLY]" in v_snippet.evidence_text

    # 2. Unverified claim (numbers and words missing from source)
    unverified_claim = FactualClaim(
        id="c-2",
        topic_id="t-1",
        claim_text="Cryptocurrency mining profits doubled in Iceland",
        claim_type=ClaimType.FACT,
    )
    v2 = ClaimVerificationEngine.verify_claim(unverified_claim, [source])
    assert v2.verification_status == VerificationStatus.UNVERIFIED
    assert v2.confidence <= 0.3

    # 3. Conflicting claim (same topic words but conflicting numbers)
    conflicting_source = ResearchSource(
        id="src-2",
        topic_id="t-1",
        title="Counter Report",
        url="https://example.com/counter",
        publisher="Alternative Analysts",
        content_snippet="India gaming market collapsed to only $1.2 billion in total volume.",
        credibility_score=0.90,
    )
    v3 = ClaimVerificationEngine.verify_claim(verified_claim, [source, conflicting_source])
    assert v3.verification_status == VerificationStatus.CONFLICTING
    assert "conflicting numbers" in v3.conflict_notes.lower()


def test_script_validation_against_unverified_claims():
    verified_claims = [
        FactualClaim(
            id="c-1",
            topic_id="t-1",
            claim_text="Revenue crossed $3.8 billion with 22% growth",
            verification_status=VerificationStatus.VERIFIED,
        )
    ]

    # Clean script using only verified numbers
    clean_script = "India mein gaming revenue $3.8 billion pahunch chuka hai aur 22% annual growth dekhi gayi hai."
    safe, violations = ClaimVerificationEngine.validate_script_against_claims(clean_script, verified_claims)
    assert safe is True
    assert not violations

    # Script inventing unverified numbers
    fake_script = "India mein gaming revenue $999 billion ho chuka hai aur 85% log khel rahe hain."
    safe, violations = ClaimVerificationEngine.validate_script_against_claims(fake_script, verified_claims)
    assert safe is False
    assert any("unverified numbers" in v.lower() for v in violations)


# -----------------------------------------------------------------------------
# 4. Script Generation & Duration Estimation
# -----------------------------------------------------------------------------

def test_duration_estimator():
    # 141 words should be ~60.0s at 2.35 words/sec
    sample_text = " ".join(["word"] * 141)
    duration = estimate_duration_seconds(sample_text)
    assert 58.0 <= duration <= 62.0

    empty_duration = estimate_duration_seconds("")
    assert empty_duration == 0.0


def test_script_generation_structure_and_disclosure(wcx_service):
    provider = MockTopicResearchProvider()
    topics = wcx_service.discover_topics(provider=provider, category=TopicCategory.GAMING)
    topic = topics[0]

    script, checks = wcx_service.generate_script(topic.id)
    assert script.hook
    assert script.setup
    assert script.core_insight
    assert script.takeaway
    assert script.call_to_action
    assert 40.0 <= script.estimated_duration_sec <= 65.0
    assert "Aarohi" in script.call_to_action
    # Mock topics receive DEMO_APPROVED to prevent mock content in production
    assert script.status == ScriptStatus.DEMO_APPROVED
    assert script.is_mock is True
    prod_check = next(c for c in checks if c.check_name == "production_eligibility")
    assert prod_check.passed is False
    assert prod_check.severity.value == "info"
    assert all(chk.passed for chk in checks if chk.check_name != "production_eligibility")


# -----------------------------------------------------------------------------
# 5. Quality Gate Quarantine
# -----------------------------------------------------------------------------

def test_quality_gate_quarantines_script_with_missing_sections():
    bad_script = HinglishScript(
        id="scr-bad",
        topic_id="t-1",
        version=1,
        hook="Short hook",
        setup="",  # Missing setup
        core_insight="Good core insight text here with proper explanation.",
        takeaway="Takeaway for developers.",
        call_to_action="Aarohi AI presenter follow karein!",
        full_text="Short text",
        word_count=20,
        estimated_duration_sec=8.5,  # Too short!
        status=ScriptStatus.DRAFT,
    )
    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        bad_script, sources=[], verified_claims=[]
    )
    assert status == ScriptStatus.QUARANTINED
    assert len(reasons) >= 2
    assert any("narrative sections" in r.lower() for r in reasons)
    assert any("duration" in r.lower() for r in reasons)


def test_quality_gate_quarantines_sensational_claims():
    sensational_script = HinglishScript(
        id="scr-sensational",
        topic_id="t-1",
        version=1,
        hook="Yeh video dekho aur 100% guaranteed profit kamao!",
        setup="Khabar yeh hai ki market dynamic shift ho raha hai aur sabko paisa double karna chahiye.",
        core_insight="Yeh scheme secret hack to double money deti hai sabhi logon ko.",
        takeaway="Aap bhi crorepati ban jao is trick se.",
        call_to_action="Aarohi AI presenter ko subscribe karein!",
        full_text="100% guaranteed profit kamao paisa double secret hack to double money crorepati ban jao Aarohi AI presenter",
        word_count=115,
        estimated_duration_sec=48.9,
        status=ScriptStatus.DRAFT,
    )
    source = ResearchSource(id="s1", topic_id="t-1", title="Rep", url="http://x", publisher="P")
    claim = FactualClaim(id="c1", topic_id="t-1", claim_text="100%", verification_status=VerificationStatus.VERIFIED)
    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        sensational_script, sources=[source], verified_claims=[claim]
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("sensationalist" in r.lower() for r in reasons)


# -----------------------------------------------------------------------------
# 6. Idempotency & Workflow Diagnostics
# -----------------------------------------------------------------------------

def test_daily_pipeline_dry_run_end_to_end(wcx_service):
    result = wcx_service.run_daily_pipeline(dry_run=True)
    assert result["dry_run"] is True
    assert result["selected_topic"]["title"]
    assert result["claims_summary"]["total"] >= 1
    assert result["script"]["full_text"]
    assert result["quality_gate_passed"] is True
    assert result["next_step"] == "Demo Approved (Mock fixture — Strictly blocked from production publishing)"
    assert result["can_produce_media"] is False
    assert result["data_mode"] == "mock_demo"
    assert "notice" in result


def test_inspect_content_returns_complete_package(wcx_service):
    topics = wcx_service.discover_topics()
    topic = topics[0]
    wcx_service.research_topic(topic.id)
    wcx_service.generate_script(topic.id)

    pkg = wcx_service.inspect_content(topic.id)
    assert pkg["topic"]["id"] == topic.id
    assert len(pkg["sources"]) >= 1
    assert len(pkg["claims"]) >= 1
    assert pkg["script"]["status"] == "demo_approved"
    assert pkg["script"]["is_mock"] is True
    assert len(pkg["quality_checks"]) == 10
    assert pkg["can_produce_media"] is False
    assert pkg["production_eligible"] is False
    assert pkg["data_mode"] == "mock_demo"
    assert "notice" in pkg
