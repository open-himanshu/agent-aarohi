"""Deterministic tests for evidence integrity hardening (Step 02.3).

Covers:
- Self-verification elimination (source sentences cannot verify themselves).
- Independent source corroboration requirement.
- Authoritative primary source support without arbitrary quotas.
- Rejection of claims with contradictory negation or opposite directional trends.
- Exact primary-source domain & subdomain recognition (rejection of deceptive hostnames).
- SSRF prevention (IP validation, loopback/private/link-local/IPv6 rejection).
- Redirect destination SSRF revalidation.
- Substantive article content eligibility (rejection of error pages, login walls, short texts).
- Preservation of mock and RSS production gating rules.
"""
from __future__ import annotations

import urllib.error
import urllib.request
from unittest.mock import MagicMock

import pytest

from aarohi.skills.wealthcodex.article_retriever import (
    SafeArticleRetriever,
    SSRFSafeRedirectHandler,
    is_safe_ip,
    validate_url_and_destination,
)
from aarohi.skills.wealthcodex.models import (
    ClaimType,
    EvidenceLevel,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptStatus,
    TopicCandidate,
    TopicCategory,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine

# -----------------------------------------------------------------------------
# 1. Self-Verification Elimination
# -----------------------------------------------------------------------------

def test_source_sentence_cannot_verify_itself():
    """A claim copied from source A cannot achieve VERIFIED status using source A alone."""
    source_a = ResearchSource(
        id="src-orig-1",
        topic_id="top-1",
        title="Gaming Report 2026",
        url="https://example.com/gaming",
        publisher="Gaming Analytics",
        content_snippet="India esports viewership surged 45% reaching 120 million unique monthly viewers.",
        credibility_score=0.92,
        evidence_level=EvidenceLevel.ARTICLE,
    )

    # Claim copied directly from source_a: origin_source_id is set to source_a.id
    copied_claim = FactualClaim(
        id="clm-self-1",
        topic_id="top-1",
        claim_text="India esports viewership surged 45% reaching 120 million unique monthly viewers",
        source_id=source_a.id,
        origin_source_id=source_a.id,
        claim_type=ClaimType.STATISTIC,
    )

    result = ClaimVerificationEngine.verify_claim(copied_claim, [source_a])

    # Must NOT be VERIFIED (it is self-extracted from this single source)
    assert result.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "[SELF-EXTRACTED]" in result.evidence_text
    assert result.confidence <= 0.45
    assert result.source_id == source_a.id


def test_independent_source_evidence_can_verify_claim():
    """An independent source agreeing on the entity and metrics can verify an asserted or extracted claim."""
    source_a = ResearchSource(
        id="src-orig-1",
        topic_id="top-1",
        title="Original Wire",
        url="https://wireoutlet.example.org/wire",
        publisher="Wire Outlet",
        content_snippet="India esports viewership surged 45% reaching 120 million unique monthly viewers.",
        credibility_score=0.90,
        evidence_level=EvidenceLevel.ARTICLE,
    )
    source_b = ResearchSource(
        id="src-indep-2",
        topic_id="top-1",
        title="Independent Industry Census",
        url="https://researchbureau.example.net/census",
        publisher="Independent Research Bureau",
        content_snippet="National esports metrics confirm viewership surged 45% across mobile platforms.",
        credibility_score=0.95,
        evidence_level=EvidenceLevel.ARTICLE,
    )

    # Claim originated from source_a
    claim = FactualClaim(
        id="clm-corrob-1",
        topic_id="top-1",
        claim_text="India esports viewership surged 45%",
        source_id=source_a.id,
        origin_source_id=source_a.id,
        claim_type=ClaimType.STATISTIC,
    )

    # When both sources are evaluated, source_b provides independent corroboration
    result = ClaimVerificationEngine.verify_claim(claim, [source_a, source_b])

    assert result.verification_status == VerificationStatus.VERIFIED
    assert result.source_id == source_b.id
    assert "Independent Research Bureau" in result.evidence_text
    assert "viewership surged 45%" in result.evidence_text


def test_primary_source_supports_claim_without_arbitrary_quotas():
    """A single authoritative primary source can verify an asserted claim directly."""
    primary_source = ResearchSource(
        id="src-sec-1",
        topic_id="top-1",
        title="Form 10-K Annual Regulatory Filing",
        url="https://data.sec.gov/submissions/edgar123",
        publisher="U.S. Securities and Exchange Commission",
        content_snippet="Total enterprise revenue reached $24.5 billion representing 18% annual growth.",
        credibility_score=0.99,
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
    )

    # Asserted claim (not extracted from a source)
    claim = FactualClaim(
        id="clm-sec-1",
        topic_id="top-1",
        claim_text="Total enterprise revenue reached $24.5 billion representing 18% annual growth",
        source_id=None,
        origin_source_id=None,
        claim_type=ClaimType.STATISTIC,
    )

    result = ClaimVerificationEngine.verify_claim(claim, [primary_source])

    assert result.verification_status == VerificationStatus.VERIFIED
    assert result.confidence >= 0.85
    assert result.source_id == primary_source.id
    assert "primary authoritative source" in result.evidence_text
    assert "$24.5 billion" in result.evidence_text


# -----------------------------------------------------------------------------
# 2. Contradictory Meaning & Negation Detection
# -----------------------------------------------------------------------------

def test_claim_with_contradictory_negation_fails():
    """A claim with matching entity keywords but contradictory negation words cannot pass."""
    source_denial = ResearchSource(
        id="src-denial",
        topic_id="top-1",
        title="Spokesperson Press Conference",
        url="https://example.com/press",
        publisher="Tech Daily",
        content_snippet="Company executives denied reports of 40% user growth in Q4, stating figures were completely false.",
        credibility_score=0.92,
        evidence_level=EvidenceLevel.ARTICLE,
    )

    affirmative_claim = FactualClaim(
        id="clm-growth",
        topic_id="top-1",
        claim_text="Company executives reported 40% user growth in Q4",
        claim_type=ClaimType.STATISTIC,
    )

    result = ClaimVerificationEngine.verify_claim(affirmative_claim, [source_denial])

    assert result.verification_status == VerificationStatus.CONFLICTING
    assert "negation qualifier" in result.conflict_notes.lower()


def test_claim_with_opposite_directional_trend_fails():
    """A claim asserting growth/profit contradicts a source reporting drop/loss."""
    source_drop = ResearchSource(
        id="src-drop",
        topic_id="top-1",
        title="Financial Quarterly Summary",
        url="https://example.com/earnings",
        publisher="Market Gazette",
        content_snippet="Consolidated operating profit dropped 25% following supply chain disruptions.",
        credibility_score=0.90,
        evidence_level=EvidenceLevel.ARTICLE,
    )

    growth_claim = FactualClaim(
        id="clm-growth-opposite",
        topic_id="top-1",
        claim_text="Consolidated operating profit surged 25% to record levels",
        claim_type=ClaimType.STATISTIC,
    )

    result = ClaimVerificationEngine.verify_claim(growth_claim, [source_drop])

    assert result.verification_status == VerificationStatus.CONFLICTING
    assert "opposite directional trend" in result.conflict_notes.lower()


# -----------------------------------------------------------------------------
# 3. Exact Primary-Source Domain Recognition
# -----------------------------------------------------------------------------

def test_deceptive_primary_source_hostnames_rejected():
    """Exact hostname recognition rejects subdomain spoofing and deceptive hostnames."""
    retriever = SafeArticleRetriever()

    # Negative cases (deceptive / spoofed hostnames)
    deceptive_urls = [
        "https://sec.gov.attacker.com/filing",
        "https://fake-sec.gov.example.com/report",
        "https://attacker.com/sec.gov",
        "https://arxiv.org.phishing.io/abs/123",
        "https://rbi.org.in.malicious.net/circular",
        "https://who.int.subdomain.attacker.com",
        "https://example.com?target=.gov",
        "https://notgov.com/statement",
        "https://bseindia.com.spoofed.org",
        "https://fake-nseindia.com",
    ]
    for url in deceptive_urls:
        assert retriever.is_primary_source(url) is False, f"Expected deceptive URL to be rejected: {url}"

    # Positive cases (genuine authoritative domains and proper subdomains)
    authentic_urls = [
        "https://sec.gov/edgar/searchedgar/companysearch",
        "https://data.sec.gov/submissions/edgar123",
        "https://pib.gov.in/PressReleasePage.aspx?PRID=123",
        "https://rbi.org.in/scripts/BS_PressReleaseDisplay.aspx",
        "https://arxiv.org/abs/2401.00001",
        "https://bseindia.com/corporates/ann.html",
        "https://nseindia.com/market-data",
        "https://subdomain.defense.gov/announcements",
        "https://who.int/news/item/2026",
        "https://un.org/en/statements",
    ]
    for url in authentic_urls:
        assert retriever.is_primary_source(url) is True, f"Expected authentic URL to be accepted: {url}"


# -----------------------------------------------------------------------------
# 4. SSRF Defense & IP Validation
# -----------------------------------------------------------------------------

def test_is_safe_ip_rejects_private_loopback_and_special_addresses():
    """Verify is_safe_ip detects and rejects all restricted IPv4 and IPv6 ranges."""
    # Loopback
    assert is_safe_ip("127.0.0.1")[0] is False
    assert is_safe_ip("127.0.0.2")[0] is False
    assert is_safe_ip("127.255.255.255")[0] is False
    assert is_safe_ip("::1")[0] is False

    # Private
    assert is_safe_ip("10.0.0.1")[0] is False
    assert is_safe_ip("172.16.0.1")[0] is False
    assert is_safe_ip("192.168.1.1")[0] is False
    assert is_safe_ip("fc00::1")[0] is False

    # Link-local / Cloud metadata (AWS/GCP/Azure)
    assert is_safe_ip("169.254.169.254")[0] is False
    assert is_safe_ip("fe80::1")[0] is False

    # Unspecified / Multicast / Reserved
    assert is_safe_ip("0.0.0.0")[0] is False
    assert is_safe_ip("::")[0] is False
    assert is_safe_ip("224.0.0.1")[0] is False
    assert is_safe_ip("240.0.0.1")[0] is False

    # IPv4-mapped IPv6
    assert is_safe_ip("::ffff:127.0.0.1")[0] is False
    assert is_safe_ip("::ffff:192.168.1.1")[0] is False

    # Public safe IPs
    assert is_safe_ip("8.8.8.8")[0] is True
    assert is_safe_ip("1.1.1.1")[0] is True
    assert is_safe_ip("93.184.216.34")[0] is True


def test_validate_url_and_destination_rejects_prohibited_targets():
    """Direct URL validation rejects loopback, private IPs, local names, and invalid schemes."""
    invalid_urls = [
        "http://127.0.0.1:8080/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/secret",
        "http://10.0.0.1/dashboard",
        "http://localhost:5000/api",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<html>attack</html>",
        "ftp://example.com/file",
    ]
    for url in invalid_urls:
        safe, reason = validate_url_and_destination(url)
        assert safe is False, f"Expected URL to be rejected: {url}"
        assert reason is not None


def test_ssrf_safe_redirect_handler_blocks_private_destinations():
    """SSRFSafeRedirectHandler intercepts redirects and blocks redirects to private addresses."""
    handler = SSRFSafeRedirectHandler(max_redirects=5)
    mock_req = MagicMock(spec=urllib.request.Request)
    mock_req.full_url = "https://safe.example.com/redirect"

    # Destination pointing to private IPv4 loopback
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        handler.redirect_request(
            req=mock_req,
            fp=None,
            code=302,
            msg="Found",
            headers={},
            newurl="http://127.0.0.1:8080/secret",
        )
    assert "SSRF security policy blocked" in str(exc_info.value)

    # Destination pointing to AWS/GCP metadata service
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        handler.redirect_request(
            req=mock_req,
            fp=None,
            code=301,
            msg="Moved Permanently",
            headers={},
            newurl="http://169.254.169.254/latest/meta-data/",
        )
    assert "SSRF security policy blocked" in str(exc_info.value)


# -----------------------------------------------------------------------------
# 5. Substantive Article Content Eligibility
# -----------------------------------------------------------------------------

def test_evaluate_content_rejects_error_pages_and_login_walls():
    """evaluate_content rejects generic 404/403 pages, login walls, and short text."""
    # 404 error page
    error_404 = (
        "404 Not Found. The page you requested could not be found on our server. "
        "Please check the URL or use our site navigation to find related topics."
    )
    eligible, status, msg = SafeArticleRetriever.evaluate_content(error_404)
    assert eligible is False
    assert status in ("insufficient_content", "error_page")

    # Login wall
    login_wall = (
        "Please sign in to continue reading this story. Enter your password or credentials. "
        "Create an account to access unlimited daily news and market analysis."
    )
    eligible, status, msg = SafeArticleRetriever.evaluate_content(login_wall)
    assert eligible is False
    assert status in ("insufficient_content", "login_wall")

    # Navigation-heavy directory without narrative prose
    menu_directory = (
        "Home\nWorld News\nBusiness\nMarkets\nTechnology\n"
        "Politics\nSports\nOpinion\nContact Us\nPrivacy Policy"
    )
    eligible, status, msg = SafeArticleRetriever.evaluate_content(menu_directory)
    assert eligible is False
    assert status in ("insufficient_content", "navigation_only")

    # Substantive article
    substantive_article = (
        "Autonomous artificial intelligence agents are transforming enterprise supply chain planning. "
        "According to comprehensive industry filings, major manufacturing organizations reduced cycle times by 32%. "
        "Economic analysts expect productivity gains to accelerate through the next four operating quarters across global logistics hubs."
    )
    eligible, status, msg = SafeArticleRetriever.evaluate_content(substantive_article)
    assert eligible is True
    assert status == "success"
    assert msg is None


def test_trusted_domain_with_error_page_does_not_qualify_as_primary_source():
    """Even on a trusted domain like sec.gov, an error page must not qualify as a primary source."""
    retriever = SafeArticleRetriever()
    error_page_html = (
        "<html><body>"
        "<h1>404 Page Not Found</h1>"
        "<p>The requested document does not exist in the EDGAR archives.</p>"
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
    with patch("urllib.request.urlopen", return_value=FakeResponse(error_page_html.encode("utf-8"))):
        result = retriever.retrieve("https://sec.gov/filing-not-found-404")

    # Must NOT be labeled PRIMARY_SOURCE; must report error/insufficient content and remain RSS_SNIPPET
    assert result.evidence_level == EvidenceLevel.RSS_SNIPPET
    assert result.status in ("error_page", "insufficient_content")
    assert result.is_success is False


# -----------------------------------------------------------------------------
# 6. Production Quality Gate Enforcement
# -----------------------------------------------------------------------------

def test_quality_gate_quarantines_script_with_only_self_extracted_claims():
    """A script backed only by self-extracted single-source claims is quarantined."""
    topic = TopicCandidate(
        id="top-self-1",
        title="Gaming Market Insights",
        summary="Overview of market trends.",
        category=TopicCategory.GAMING,
        is_mock=False,
    )
    source = ResearchSource(
        id="src-single-1",
        topic_id=topic.id,
        title="Single Report",
        url="https://news.example.com/story",
        publisher="Single Source Outlet",
        content_snippet="Gaming sector revenue reached $5.2 billion with 14% annual growth.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )

    # Claim was copied directly from source: self-extracted
    self_claim = FactualClaim(
        id="clm-self",
        topic_id=topic.id,
        claim_text="Gaming sector revenue reached $5.2 billion with 14% annual growth",
        source_id=source.id,
        origin_source_id=source.id,
        claim_type=ClaimType.STATISTIC,
        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
        confidence=0.40,
        evidence_text="[SELF-EXTRACTED] Single source claim",
        is_mock=False,
    )

    script = HinglishScript(
        id="scr-self",
        topic_id=topic.id,
        version=1,
        hook="Gaming market ka naya revenue data release ho gaya hai dosto.",
        setup="Total market size is saal 5.2 billion dollars tak pahunch chuka hai.",
        core_insight="Ye 14% growth mobile gaming monetization aur in-app purchases ki wajah se aayi hai.",
        takeaway="Market expansion steady hai aur long-term investors ke liye strong signals dikha raha hai.",
        call_to_action="AI presenter ke saath update rehne ke liye WealthCodeX subscribe karein.",
        full_text="Gaming market ka naya revenue data release ho gaya hai dosto. Total market size is saal 5.2 billion dollars tak pahunch chuka hai. Ye 14% growth mobile gaming monetization aur in-app purchases ki wajah se aayi hai. Market expansion steady hai aur long-term investors ke liye strong signals dikha raha hai. AI presenter ke saath update rehne ke liye WealthCodeX subscribe karein.",
        word_count=68,
        estimated_duration_sec=48.0,
        is_mock=False,
    )

    status, _checks, quarantine_reasons = ScriptQualityGate.run_all_checks(
        script=script,
        sources=[source],
        verified_claims=[self_claim],
    )

    assert status == ScriptStatus.QUARANTINED
    assert any("self-extracted" in r.lower() or "independently corroborated" in r.lower() for r in quarantine_reasons)
