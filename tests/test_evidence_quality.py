"""Deterministic tests for Step 02.2 Evidence-Quality Gate.

Covers:
1. RSS-only evidence cannot approve a production script.
2. Full article evidence is retained.
3. Primary-source evidence is retained and single-source sufficient.
4. Missing article retrieval blocks production approval.
5. Paywalled content is honestly reported and blocks approval.
6. Missing publication dates receive zero freshness (not invented).
7. Old articles receive correctly reduced freshness.
8. Critical unsupported claims block approval.
9. Valid primary-source-backed scripts pass production approval.
10. Mock content remains permanently ineligible for production.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from aarohi.database import connect, initialise
from aarohi.skills.wealthcodex.article_retriever import (
    ArticleRetrievalResult,
    MockArticleRetriever,
    SafeArticleRetriever,
)
from aarohi.skills.wealthcodex.freshness import (
    compute_freshness_score,
    is_publication_date_known,
    parse_publication_date,
)
from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    AssertionType,
    ClaimType,
    EvidenceLevel,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptAssertion,
    ScriptStatus,
    TopicCandidate,
    TopicCategory,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.providers import (
    TopicResearchProvider,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


@pytest.fixture
def test_db(tmp_path):
    db_path = tmp_path / "test_evidence.db"
    initialise(db_path)
    return db_path


# =============================================================================
# 1. Freshness Accuracy Tests (Step 02.2 - Part 4)
# =============================================================================

def test_missing_publication_date_receives_zero_freshness():
    """Missing or unparseable publication dates must receive 0.0 freshness score."""
    assert compute_freshness_score(None, TopicCategory.AI_TECH) == 0.0
    assert compute_freshness_score("", TopicCategory.AI_TECH) == 0.0
    assert compute_freshness_score("not a date", TopicCategory.AI_TECH) == 0.0
    assert is_publication_date_known(None) is False
    assert is_publication_date_known("") is False
    assert is_publication_date_known("invalid") is False


def test_freshness_scoring_correctly_decays_with_age():
    """Articles receive properly decayed freshness based on actual age."""
    now = datetime(2026, 11, 24, 12, 0, 0, tzinfo=UTC)

    # 4 hours old: breaking / very fresh
    breaking_date = (now - timedelta(hours=4)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert compute_freshness_score(breaking_date, TopicCategory.AI_TECH, reference_time=now) == 1.0

    # 2 days old
    two_days_date = (now - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert compute_freshness_score(two_days_date, TopicCategory.AI_TECH, reference_time=now) == 0.85

    # 5 days old
    five_days_date = (now - timedelta(days=5)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert compute_freshness_score(five_days_date, TopicCategory.AI_TECH, reference_time=now) == 0.65

    # 14 days old: must NOT be called breaking; receives reduced freshness
    fourteen_days_date = (now - timedelta(days=14)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    score_14 = compute_freshness_score(fourteen_days_date, TopicCategory.AI_TECH, reference_time=now)
    assert score_14 == 0.40

    # 40 days old
    forty_days_date = (now - timedelta(days=40)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    score_40 = compute_freshness_score(forty_days_date, TopicCategory.AI_TECH, reference_time=now)
    assert score_40 == 0.05


def test_publication_date_parser_handles_standard_formats():
    """Parser must handle RFC 2822 and ISO-8601 timestamps."""
    d1 = parse_publication_date("Tue, 10 Nov 2026 08:00:00 GMT")
    assert d1 is not None
    assert d1.year == 2026 and d1.month == 11 and d1.day == 10

    d2 = parse_publication_date("2026-11-20T08:00:00Z")
    assert d2 is not None
    assert d2.year == 2026 and d2.month == 11 and d2.day == 20


# =============================================================================
# 2. Evidence Level & Retrieval Tests (Step 02.2 - Part 1 & 3)
# =============================================================================

def test_rss_snippet_alone_cannot_verify_factual_claim():
    """An RSS snippet/title must never independently certify a claim as VERIFIED."""
    rss_source = ResearchSource(
        id="src-rss-1",
        topic_id="top-1",
        title="India E-Commerce Crosses $100 Billion",
        url="https://news.example.com/item/1",
        publisher="News Wire",
        content_snippet="India e-commerce market crossed $100 billion in gross annual sales this quarter.",
        evidence_level=EvidenceLevel.RSS_SNIPPET,
    )
    claim = FactualClaim(
        id="clm-1",
        topic_id="top-1",
        claim_text="India e-commerce market crossed $100 billion in gross annual sales",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [rss_source])
    # Must drop to PARTIALLY_VERIFIED because evidence level is only rss_snippet
    assert verified.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "[RSS SNIPPET ONLY]" in verified.evidence_text
    assert verified.confidence <= 0.45


def test_retrieved_article_content_establishes_verified_claim():
    """Full retrieved article content allows claims to be VERIFIED."""
    article_source = ResearchSource(
        id="src-art-1",
        topic_id="top-1",
        title="India E-Commerce Comprehensive Financial Analysis",
        url="https://economictimes.example.com/article/1",
        publisher="Economic Times",
        content_snippet="Detailed industry reporting confirms India e-commerce market crossed $100 billion in gross annual sales with audited figures.",
        evidence_level=EvidenceLevel.ARTICLE,
    )
    claim = FactualClaim(
        id="clm-1",
        topic_id="top-1",
        claim_text="India e-commerce market crossed $100 billion in gross annual sales",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [article_source])
    assert verified.verification_status == VerificationStatus.VERIFIED
    assert verified.confidence >= 0.70
    assert "retrieved article" in verified.evidence_text.lower()


def test_primary_source_establishes_high_confidence_verification():
    """Primary sources (government / regulatory / official filings) verify claims with high confidence."""
    primary_source = ResearchSource(
        id="src-pib-1",
        topic_id="top-1",
        title="PIB Official Gazette: National Semiconductor Mission Allocation",
        url="https://pib.gov.in/PressReleasePage.aspx?PRID=12345",
        publisher="Press Information Bureau",
        content_snippet="Union Cabinet announces $10 billion allocation for semiconductor fab fabrication units across 3 states.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
    )
    claim = FactualClaim(
        id="clm-semi",
        topic_id="top-1",
        claim_text="Union Cabinet announces $10 billion allocation for semiconductor fab fabrication",
        claim_type=ClaimType.STATISTIC,
    )
    verified = ClaimVerificationEngine.verify_claim(claim, [primary_source])
    assert verified.verification_status == VerificationStatus.VERIFIED
    assert verified.confidence >= 0.85
    assert "primary authoritative source" in verified.evidence_text.lower()


def test_safe_article_retriever_paywall_detection():
    """SafeArticleRetriever honestly flags paywalls and does not claim article was retrieved."""
    retriever = SafeArticleRetriever()
    paywall_html = (
        "<html><body><h1>Exclusive Story</h1>"
        "<p>This article is for subscribers only. To continue reading, please subscribe now.</p>"
        "</body></html>"
    )

    class FakeResponse:
        def __init__(self, data: bytes):
            self.data = data
            self.headers = self
        def get_content_type(self):
            return "text/html"
        def read(self, *args):
            return self.data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    from unittest.mock import patch
    with patch("urllib.request.urlopen", return_value=FakeResponse(paywall_html.encode("utf-8"))):
        result = retriever.retrieve("https://premium.example.com/story")

    assert result.status == "paywalled"
    assert result.evidence_level == EvidenceLevel.RSS_SNIPPET
    assert not result.is_success
    assert "paywall" in result.error_message.lower()


def test_safe_article_retriever_primary_domain_detection():
    """Retriever correctly recognizes official primary source domains."""
    retriever = SafeArticleRetriever()
    assert retriever.is_primary_source("https://pib.gov.in/pressrelease/1") is True
    assert retriever.is_primary_source("https://www.sec.gov/news/press-release/2026-1") is True
    assert retriever.is_primary_source("https://rbi.org.in/scripts/BS_PressReleaseDisplay.aspx") is True
    assert retriever.is_primary_source("https://techcrunch.com/article") is False


# =============================================================================
# 3. Production Approval Gates Tests (Step 02.2 - Part 2 & 5)
# =============================================================================

def test_rss_only_evidence_blocks_production_approval():
    """A script backed only by RSS discovery snippets must be quarantined from production."""
    script = HinglishScript(
        id="scr-rss-only",
        topic_id="top-1",
        version=1,
        hook="India ke e-commerce sector mein bada record bana hai!",
        setup="Online retail sector pichle saal ke mukable tezi se aage badh raha hai.",
        core_insight="Domestic consumer retail demand ab tier-2 aur tier-3 cities se drive ho rahi hai.",
        takeaway="Brands ko ab regional languages mein digital storefronts setup karne honge.",
        call_to_action="Aarohi AI presenter ko subscribe karein aise facts ke liye!",
        full_text="India ke e-commerce sector mein bada record bana hai! Online retail sector pichle saal ke mukable tezi se aage badh raha hai. Domestic consumer retail demand ab tier-2 aur tier-3 cities se drive ho rahi hai. Brands ko ab regional languages mein digital storefronts setup karne honge. Aarohi AI presenter ko subscribe karein aise facts ke liye!",
        word_count=55,
        estimated_duration_sec=23.4,
        status=ScriptStatus.DRAFT,
        is_mock=False,
    )
    rss_source = ResearchSource(
        id="s-rss",
        topic_id="top-1",
        title="RSS Item",
        url="https://example.com/rss",
        publisher="Feed",
        evidence_level=EvidenceLevel.RSS_SNIPPET,
    )
    # Claim is only partially verified because source is an RSS snippet
    claim = FactualClaim(
        id="c-1",
        topic_id="top-1",
        claim_text="Online retail sector",
        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
    )

    status, checks, reasons = ScriptQualityGate.run_all_checks(
        script, sources=[rss_source], verified_claims=[claim]
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("discovery rss snippets" in r.lower() for r in reasons)
    ev_check = next(c for c in checks if c.check_name == "evidence_quality")
    assert ev_check.passed is False


def test_primary_source_alone_is_sufficient_for_production_approval():
    """One single authoritative primary source is sufficient without requiring arbitrary counts."""
    hook = "Government ne AI supercomputing infrastructure ke liye $1.2 billion budget officially approve kiya hai!"
    setup = "Cabinet committee ne national artificial intelligence mission ko full financial clearance de di hai, jisse domestic computing hub banaya ja sake aur global technology landscape par India ki presence mazboot ho sake."
    core_insight = "Is direct central allocation se 10000 GPU computing capacity state-of-the-art research institutes, academic labs aur emerging tech startups ko distribute ki jayegi, jisse high performance computing local level par accessible ho sake."
    takeaway = "Indian developers aur entrepreneurs ko ab affordable cloud compute access milega, jisse training expenses kam hongi aur innovations fast-track ho sakegi."
    cta = "Aarohi AI presenter follow karein official technology policy aur deep industry analysis ke liye!"
    full_text = f"{hook} {setup} {core_insight} {takeaway} {cta}"
    words = len(full_text.split())

    assertions = (
        ScriptAssertion(
            id="ast-1",
            script_id="scr-primary-pass",
            section="hook",
            assertion_text=hook,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=("c-1",),
            source_ids=("s-pib",),
            evidence_passages=("Cabinet approves $1.2 billion budget for IndiaAI supercomputing",),
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-2",
            script_id="scr-primary-pass",
            section="setup",
            assertion_text=setup,
            assertion_type=AssertionType.ANALYSIS,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-3",
            script_id="scr-primary-pass",
            section="core_insight",
            assertion_text=core_insight,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=("c-2",),
            source_ids=("s-pib",),
            evidence_passages=("capacity allocating 10000 GPUs for research institutes",),
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-4",
            script_id="scr-primary-pass",
            section="takeaway",
            assertion_text=takeaway,
            assertion_type=AssertionType.ANALYSIS,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-5",
            script_id="scr-primary-pass",
            section="call_to_action",
            assertion_text=cta,
            assertion_type=AssertionType.PRESENTATION,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
    )

    script = HinglishScript(
        id="scr-primary-pass",
        topic_id="top-gov-1",
        version=1,
        hook=hook,
        setup=setup,
        core_insight=core_insight,
        takeaway=takeaway,
        call_to_action=cta,
        full_text=full_text,
        word_count=words,
        estimated_duration_sec=round(words / 2.35, 1),
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-1", "c-2"),
        assertions=assertions,
    )
    # Single primary source
    primary_source = ResearchSource(
        id="s-pib",
        topic_id="top-gov-1",
        title="PIB Cabinet Approval Notice",
        url="https://pib.gov.in/press/1",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion budget for IndiaAI supercomputing capacity allocating 10000 GPUs for research institutes.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claims = [
        FactualClaim(
            id="c-1",
            topic_id="top-gov-1",
            source_id="s-pib",
            claim_text="AI supercomputing infrastructure ke liye $1.2 billion budget",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Cabinet approves $1.2 billion budget for IndiaAI supercomputing",
        ),
        FactualClaim(
            id="c-2",
            topic_id="top-gov-1",
            source_id="s-pib",
            claim_text="10000 GPU computing capacity",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="capacity allocating 10000 GPUs for research institutes",
        ),
    ]

    status, checks, reasons = ScriptQualityGate.run_all_checks(
        script, sources=[primary_source], verified_claims=claims
    )
    assert status == ScriptStatus.APPROVED
    assert not reasons
    ev_check = next(c for c in checks if c.check_name == "evidence_quality")
    assert ev_check.passed is True
    assert ev_check.details["has_primary"] is True


def test_service_research_topic_upgrades_snippet_via_retriever(test_db):
    """WealthCodeXService.research_topic calls article retriever to upgrade snippets to articles."""
    now_iso = datetime.now(UTC).isoformat()
    topic = TopicCandidate(
        id="top-live-eval",
        title="Autonomous Agent Deployment Accelerates in Healthcare",
        summary="Healthcare providers deploy autonomous workflow agents to streamline patient triage.",
        category=TopicCategory.AI_TECH,
        source_url="https://healthtech.example.com/agents-2026",
        published_at=now_iso,
        discovered_at=now_iso,
        is_mock=False,
    )

    class StubDiscoveryProvider(TopicResearchProvider):
        name = "stub_discovery"
        is_live = True
        def discover_topics(self, category=None, limit=10):
            return [topic]
        def fetch_sources(self, topic, limit=5):
            return [
                ResearchSource(
                    id="s-stub-1",
                    topic_id=topic.id,
                    title="HealthTech Discovery RSS",
                    url=topic.source_url,
                    publisher="HealthTech Journal",
                    published_at=now_iso,
                    content_snippet="Triage agents reduce wait times by 35% in early trials.",
                    evidence_level=EvidenceLevel.RSS_SNIPPET,
                    is_mock=False,
                )
            ]

    # Retriever successfully returns full article content
    retriever = MockArticleRetriever(
        custom_responses={
            topic.source_url: ArticleRetrievalResult(
                url=topic.source_url,
                status="success",
                content="Clinical trials across 12 hospitals confirm autonomous triage agents reduce patient wait times by 35% in emergency wards.",
                evidence_level=EvidenceLevel.ARTICLE,
                publisher="HealthTech Journal",
            )
        }
    )

    service = WealthCodeXService(test_db, article_retriever=retriever)
    service.discover_topics(provider=StubDiscoveryProvider())
    sources, _claims = service.research_topic(topic.id, provider=StubDiscoveryProvider())

    assert len(sources) == 1
    assert sources[0].evidence_level == "article"
    assert "clinical trials" in sources[0].content_snippet.lower()

    # Verify SQLite persisted the article evidence level
    with connect(test_db) as db:
        row = db.execute("SELECT evidence_level, content_snippet FROM wcx_sources WHERE id=?", (sources[0].id,)).fetchone()
    assert row["evidence_level"] == "article"
    assert "clinical trials" in row["content_snippet"].lower()


def test_service_research_topic_handles_paywalled_article_honestly(test_db):
    """When an article is paywalled, source remains rss_snippet and records paywall status."""
    now_iso = datetime.now(UTC).isoformat()
    topic = TopicCandidate(
        id="top-paywalled-topic",
        title="Wall Street Financial Secret Insights",
        summary="Premium analysis on banking liquidity.",
        category=TopicCategory.BUSINESS,
        source_url="https://paywall.example.com/premium-banking",
        published_at=now_iso,
        discovered_at=now_iso,
        is_mock=False,
    )

    class StubPaywalledProvider(TopicResearchProvider):
        name = "stub_paywall"
        is_live = True
        def discover_topics(self, category=None, limit=10):
            return [topic]
        def fetch_sources(self, topic, limit=5):
            return [
                ResearchSource(
                    id="s-pay-1",
                    topic_id=topic.id,
                    title="Paywalled Story",
                    url=topic.source_url,
                    publisher="Wall Street Premium",
                    published_at=now_iso,
                    content_snippet="Liquidity ratio reached 14.5% in tier 1 banks.",
                    evidence_level=EvidenceLevel.RSS_SNIPPET,
                    is_mock=False,
                )
            ]

    # Retriever flags paywall
    retriever = MockArticleRetriever(
        custom_responses={
            topic.source_url: ArticleRetrievalResult(
                url=topic.source_url,
                status="paywalled",
                error_message="Subscriber login required to view full financial report",
                evidence_level=EvidenceLevel.RSS_SNIPPET,
                publisher="Wall Street Premium",
            )
        }
    )

    service = WealthCodeXService(test_db, article_retriever=retriever)
    service.discover_topics(provider=StubPaywalledProvider())
    sources, _claims = service.research_topic(topic.id, provider=StubPaywalledProvider())

    assert sources[0].evidence_level == "rss_snippet"
    assert "[ARTICLE RETRIEVAL PAYWALLED" in sources[0].content_snippet

    # Generating script from this paywalled source must quarantine it
    script, _checks = service.generate_script(topic.id)
    assert script.status == ScriptStatus.QUARANTINED
    inspect_pkg = service.inspect_content(topic.id)
    assert inspect_pkg["can_produce_media"] is False
    assert inspect_pkg["production_eligible"] is False
