"""Deterministic acceptance tests for Milestone 2 Research Integrity Acceptance (Step 02.4).

Verifies:
1. Headline origin provenance and circular self-verification prevention.
2. Independent corroboration for headlines vs untracked discovery provenance.
3. Socket-level pinned IP HTTP/HTTPS connection manager closing DNS rebinding / TOCTOU.
4. SSRF redirect validation and re-pinning.
5. TLS SNI and server certificate validation preservation.
6. Script-wide factual grounding and quarantine of unmapped assertions/numbers.
7. Separation of trusted authoritative domains from factual claim verification (irrelevant / contradictory content).
"""
from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import pytest

from aarohi.skills.wealthcodex.article_retriever import PinnedIPConnectionManager
from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    AssertionType,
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
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine

# -----------------------------------------------------------------------------
# 1. Headline Origin Provenance & Self-Verification Prevention
# -----------------------------------------------------------------------------

def test_headline_originating_from_rss_cannot_self_verify():
    """An RSS or discovery source headline cannot verify itself even if article text is present."""
    topic = TopicCandidate(
        id="top-rss-01",
        title="Gaming Publisher Announces 50% Budget Cut in Studio Expansion",
        summary="Major publisher scales back capital expenditure by 50% following market correction.",
        category=TopicCategory.GAMING,
        source_url="https://feeds.example.com/rss/item/101",
        is_mock=False,
    )
    # Origin source that supplied the headline
    origin_source = ResearchSource(
        id="src-origin-101",
        topic_id=topic.id,
        title="Gaming Publisher Announces 50% Budget Cut in Studio Expansion",
        url="https://feeds.example.com/rss/item/101",
        publisher="Daily Gaming Wire",
        content_snippet="Gaming Publisher Announces 50% Budget Cut in Studio Expansion across all domestic divisions.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )

    claims = ClaimVerificationEngine.extract_claims(topic, [origin_source])
    headline_claim = next(c for c in claims if c.claim_text == topic.title)

    # Prove origin_source_id is accurately tracked
    assert headline_claim.origin_source_id == "src-origin-101"

    # Verify against only the originating source
    verified = ClaimVerificationEngine.verify_claim(headline_claim, [origin_source])

    # Must NOT self-verify to VERIFIED
    assert verified.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "[SELF-EXTRACTED]" in verified.evidence_text
    assert "cannot self-verify" in verified.evidence_text


def test_headline_with_independent_corroborating_evidence_can_be_verified():
    """A headline backed by a distinct independent article source successfully verifies."""
    topic = TopicCandidate(
        id="top-rss-02",
        title="Gaming Publisher Announces 50% Budget Cut in Studio Expansion",
        summary="Major publisher scales back capital expenditure by 50%.",
        category=TopicCategory.GAMING,
        source_url="https://dailygamingwire.example.org/rss/item/101",
        is_mock=False,
    )
    origin_source = ResearchSource(
        id="src-origin-101",
        topic_id=topic.id,
        title="Gaming Publisher Announces 50% Budget Cut in Studio Expansion",
        url="https://dailygamingwire.example.org/rss/item/101",
        publisher="Daily Gaming Wire",
        content_snippet="Gaming Publisher Announces 50% Budget Cut in Studio Expansion.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    # Distinct independent source
    independent_source = ResearchSource(
        id="src-reuters-202",
        topic_id=topic.id,
        title="Global Entertainment Financial Review",
        url="https://independentwire.example.net/article/555",
        publisher="Independent Financial Wire",
        content_snippet="Industry audits confirm gaming publisher announces 50% budget cut in studio expansion projects.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )

    claims = ClaimVerificationEngine.extract_claims(topic, [origin_source, independent_source])
    headline_claim = next(c for c in claims if c.claim_text == topic.title)

    verified = ClaimVerificationEngine.verify_claim(headline_claim, [origin_source, independent_source])
    assert verified.verification_status == VerificationStatus.VERIFIED
    assert verified.source_id == "src-reuters-202"
    assert "Verified via retrieved article content" in verified.evidence_text


def test_headline_with_untracked_provenance_requires_two_sources_or_primary():
    """Untracked discovery provenance cannot assume independence from a single regular source."""
    topic = TopicCandidate(
        id="top-untracked-01",
        title="Global Microchip Output Surges 32% Year-Over-Year",
        summary="Semiconductor manufacturers report 32% increase in global output.",
        category=TopicCategory.BUSINESS,
        source_url=None,  # Untracked URL provenance
        is_mock=False,
    )
    single_source = ResearchSource(
        id="src-single-1",
        topic_id=topic.id,
        title="Semiconductor Quarterly",
        url="https://chipnews.example.org/story/1",
        publisher="ChipNews",
        content_snippet="Global microchip output surges 32% year-over-year in latest foundry tallies.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )

    # 1. Single source with untracked headline provenance -> PARTIALLY_VERIFIED
    claims = ClaimVerificationEngine.extract_claims(topic, [single_source])
    headline_claim = next(c for c in claims if c.claim_text == topic.title)
    assert headline_claim.origin_source_id.startswith("discovery_provenance_untracked")

    verified_single = ClaimVerificationEngine.verify_claim(headline_claim, [single_source])
    assert verified_single.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert "[UNVERIFIED PROVENANCE]" in verified_single.evidence_text

    # 2. Two distinct sources -> VERIFIED
    second_source = ResearchSource(
        id="src-second-2",
        topic_id=topic.id,
        title="Electronics Weekly Analysis",
        url="https://electronicsweekly.example.net/2",
        publisher="Electronics Weekly",
        content_snippet="Independent reports show global microchip output surges 32% year-over-year.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    verified_dual = ClaimVerificationEngine.verify_claim(headline_claim, [single_source, second_source])
    assert verified_dual.verification_status == VerificationStatus.VERIFIED

    # 3. Single authoritative primary source -> VERIFIED
    primary_source = ResearchSource(
        id="src-gov-pib",
        topic_id=topic.id,
        title="Ministry of Electronics Announcement",
        url="https://meity.gov.in/releases/output",
        publisher="Ministry of Electronics",
        content_snippet="Official government data confirms global microchip output surges 32% year-over-year.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    verified_primary = ClaimVerificationEngine.verify_claim(headline_claim, [primary_source])
    assert verified_primary.verification_status == VerificationStatus.VERIFIED


# -----------------------------------------------------------------------------
# 2. Pinned IP Transport & DNS Rebinding (TOCTOU) Closure
# -----------------------------------------------------------------------------

def test_pinned_ip_connects_socket_directly_to_validated_ip():
    """Verify socket.create_connection receives the pre-validated numeric IP, closing TOCTOU."""
    test_url = "http://example.com/articles/news"
    validated_public_ip = "93.184.216.34"

    mock_sock = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.getheaders.return_value = [("content-type", "text/html; charset=utf-8")]
    mock_resp.read.return_value = b"<html><body><p>Clean substantive article content</p></body></html>"

    with patch("socket.getaddrinfo") as mock_gai, \
         patch("socket.create_connection", return_value=mock_sock) as mock_create_conn, \
         patch("http.client.HTTPConnection") as mock_http_conn:

        mock_gai.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (validated_public_ip, 80))
        ]
        conn_instance = mock_http_conn.return_value
        conn_instance.getresponse.return_value = mock_resp

        result = PinnedIPConnectionManager.fetch(test_url, timeout=5.0)

        assert result.status_code == 200
        assert result.pinned_ip == validated_public_ip
        # Crucial check: socket was established directly to the numeric IP string, NOT the hostname
        mock_create_conn.assert_called_once_with((validated_public_ip, 80), timeout=5.0)


def test_dns_rebinding_attempt_to_private_ip_is_blocked():
    """Verify that if DNS resolution returns a prohibited private/loopback IP, connection is rejected."""
    prohibited_ips = ["127.0.0.1", "192.168.1.50", "10.0.0.1", "169.254.169.254", "::1"]

    for bad_ip in prohibited_ips:
        with patch("socket.getaddrinfo") as mock_gai, \
             patch("socket.create_connection") as mock_create_conn:
            mock_gai.return_value = [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (bad_ip, 80))
            ]

            with pytest.raises(ValueError, match="prohibited"):
                PinnedIPConnectionManager.fetch("http://malicious-rebinding.example.com/test")

            # Socket connection must NEVER be attempted to prohibited IP
            mock_create_conn.assert_not_called()


def test_redirects_re_validate_and_re_pin_destinations():
    """Every HTTP redirect target must be re-validated and pinned to its own public IP."""
    initial_url = "http://legit.example.com/start"
    bad_redirect_url = "http://internal-metadata.example.com/keys"

    mock_sock = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 302
    mock_resp.getheader.side_effect = lambda h: bad_redirect_url if h.lower() == "location" else None

    with patch("socket.getaddrinfo") as mock_gai, \
         patch("socket.create_connection", return_value=mock_sock), \
         patch("http.client.HTTPConnection") as mock_http_conn:

        def gai_side_effect(host, port, proto=0):
            if host == "legit.example.com":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
            if host == "internal-metadata.example.com":
                # Attacker tries to redirect to internal cloud metadata IP
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 80))]
            return []

        mock_gai.side_effect = gai_side_effect
        conn_instance = mock_http_conn.return_value
        conn_instance.getresponse.return_value = mock_resp

        with pytest.raises(ValueError, match="SSRF security policy blocked redirect"):
            PinnedIPConnectionManager.fetch(initial_url, timeout=5.0)


def test_tls_sni_and_hostname_preserved_with_pinned_ip():
    """Verify HTTPS requests preserve server_hostname in TLS wrap_socket and Host header."""
    test_url = "https://secure.example.com/api/data"
    pinned_ip = "93.184.216.34"

    mock_sock = MagicMock()
    mock_ssl_sock = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.getheaders.return_value = [("content-type", "text/html")]
    mock_resp.read.return_value = b"<html><body>Clean secure response</body></html>"

    with patch("socket.getaddrinfo") as mock_gai, \
         patch("socket.create_connection", return_value=mock_sock), \
         patch("ssl.create_default_context") as mock_ssl_ctx, \
         patch("http.client.HTTPSConnection") as mock_https_conn:

        mock_gai.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (pinned_ip, 443))
        ]
        ssl_ctx_inst = mock_ssl_ctx.return_value
        ssl_ctx_inst.wrap_socket.return_value = mock_ssl_sock
        conn_inst = mock_https_conn.return_value
        conn_inst.getresponse.return_value = mock_resp

        result = PinnedIPConnectionManager.fetch(test_url, timeout=5.0)
        assert result.status_code == 200

        # SNI extension must have the original hostname
        ssl_ctx_inst.wrap_socket.assert_called_once_with(mock_sock, server_hostname="secure.example.com")
        # Host header must match original hostname
        conn_inst.request.assert_called_once()
        headers_sent = conn_inst.request.call_args[1]["headers"]
        assert headers_sent["Host"] == "secure.example.com"


# -----------------------------------------------------------------------------
# 3. Script-Wide Factual Grounding & Quality Gate
# -----------------------------------------------------------------------------

def test_script_with_verified_claim_and_unmapped_assertion_is_quarantined():
    """Script containing numbers or factual claims not mapped to verified claims is quarantined."""
    verified_claim = FactualClaim(
        id="c-v1",
        topic_id="top-g1",
        claim_text="Data centers consumed 450 terawatt-hours in 2025",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="450 terawatt-hours",
    )

    hook = "Tech industry ke power dynamics badal rahe hain dosto."
    # Setup uses verified 450 terawatt-hours, but adds ungrounded $85 billion and 72% statistics
    setup = "Reports ke mutabiq data centers consumed 450 terawatt-hours in 2025 aur unmapped revenue $85 billion ho gaya."
    core_insight = "Ye growth 72% annual surge represent karta hai jo kisi ne pehle verify nahi kiya."
    takeaway = "Engineers ko energy efficient algorithms implement karne honge."
    cta = "Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!"
    full_text = f"{hook} {setup} {core_insight} {takeaway} {cta}"
    words = len(full_text.split())

    script = HinglishScript(
        id="scr-unmapped-assert",
        topic_id="top-g1",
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
        claim_mappings=("c-v1",),  # Only maps c-v1
    )

    source = ResearchSource(
        id="s-primary",
        topic_id="top-g1",
        title="Energy Report",
        url="https://energy.gov/report",
        publisher="Department of Energy",
        content_snippet="Data centers consumed 450 terawatt-hours in 2025.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )

    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        script, sources=[source], verified_claims=[verified_claim]
    )

    assert status == ScriptStatus.QUARANTINED
    assert any("unverified numbers or statistics unmapped" in r.lower() for r in reasons)


def test_script_with_complete_verified_claim_mapping_passes():
    """Script with complete verified claim mapping and supported numbers achieves APPROVED status."""
    c1 = FactualClaim(
        id="c-v1",
        topic_id="top-pass-1",
        source_id="s-pib-1",
        claim_text="Cabinet approves $1.2 billion AI mission budget",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves $1.2 billion AI mission budget",
    )
    c2 = FactualClaim(
        id="c-v2",
        topic_id="top-pass-1",
        source_id="s-pib-1",
        claim_text="Allocation provisions 10000 GPU computing capacity",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="allocating 10000 GPUs for national research institutes",
    )

    hook = "Government ne AI supercomputing infrastructure ke liye $1.2 billion budget officially approve kiya hai!"
    setup = "Cabinet committee ne national artificial intelligence mission ko full financial clearance de di hai, jisse domestic computing hub banaya ja sake aur global technology landscape par India ki presence mazboot ho sake."
    core_insight = "Is direct central allocation se 10000 GPU computing capacity state-of-the-art research institutes, academic labs aur emerging tech startups ko distribute ki jayegi, jisse high performance computing local level par accessible ho sake."
    takeaway = "Indian developers aur entrepreneurs ko ab affordable cloud compute access milega, jisse training expenses kam hongi aur innovations fast-track ho sakegi."
    cta = "Aarohi AI presenter follow karein official technology policy aur deep industry analysis ke liye!"
    full_text = f"{hook} {setup} {core_insight} {takeaway} {cta}"
    words = len(full_text.split())

    assertions = (
        ScriptAssertion(
            id="ast-v1",
            script_id="scr-complete-pass",
            section="hook",
            assertion_text=hook,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=("c-v1",),
            source_ids=("s-pib-1",),
            evidence_passages=("Cabinet approves $1.2 billion AI mission budget",),
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-v2",
            script_id="scr-complete-pass",
            section="setup",
            assertion_text=setup,
            assertion_type=AssertionType.ANALYSIS,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-v3",
            script_id="scr-complete-pass",
            section="core_insight",
            assertion_text=core_insight,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=("c-v2",),
            source_ids=("s-pib-1",),
            evidence_passages=("allocating 10000 GPUs for national research institutes",),
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-v4",
            script_id="scr-complete-pass",
            section="takeaway",
            assertion_text=takeaway,
            assertion_type=AssertionType.ANALYSIS,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
        ScriptAssertion(
            id="ast-v5",
            script_id="scr-complete-pass",
            section="call_to_action",
            assertion_text=cta,
            assertion_type=AssertionType.PRESENTATION,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        ),
    )

    script = HinglishScript(
        id="scr-complete-pass",
        topic_id="top-pass-1",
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
        claim_mappings=("c-v1", "c-v2"),
        assertions=assertions,
    )

    source = ResearchSource(
        id="s-pib-1",
        topic_id="top-pass-1",
        title="PIB Official Release",
        url="https://pib.gov.in/press/1",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion AI mission budget allocating 10000 GPUs for national research institutes.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )

    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        script, sources=[source], verified_claims=[c1, c2]
    )

    assert status == ScriptStatus.APPROVED
    assert len(reasons) == 0


# -----------------------------------------------------------------------------
# 4. Separation of Domain Trust from Factual Truth
# -----------------------------------------------------------------------------

def test_authoritative_domain_with_irrelevant_content_cannot_verify_claim():
    """An authoritative primary domain with irrelevant content results in UNVERIFIED status."""
    claim = FactualClaim(
        id="clm-semicon-01",
        topic_id="top-irrel",
        claim_text="Semiconductor fabrication unit to construct 50000 square feet cleanroom in Gujarat",
        verification_status=VerificationStatus.UNVERIFIED,
    )

    # Primary authoritative source (.gov.in) but content is completely irrelevant (agricultural crops)
    irrelevant_primary_source = ResearchSource(
        id="src-pib-wheat",
        topic_id="top-irrel",
        title="Kharif Season Crop Procurement Update",
        url="https://pib.gov.in/pressrelease/9999",
        publisher="Press Information Bureau",
        content_snippet="Wheat and rice procurement targets met across Punjab and Haryana state storage mandis.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [irrelevant_primary_source])

    # Must remain UNVERIFIED because authoritative domain did not contain supporting evidence
    assert verified.verification_status == VerificationStatus.UNVERIFIED
    assert "could not be matched" in verified.conflict_notes.lower()


def test_authoritative_domain_with_contradictory_content_yields_conflicting():
    """An authoritative primary domain with contradictory statements yields CONFLICTING status."""
    claim = FactualClaim(
        id="clm-semicon-02",
        topic_id="top-contra",
        claim_text="Semiconductor venture allocated 50000 crores subsidy for factory setup",
        verification_status=VerificationStatus.UNVERIFIED,
    )

    # Primary authoritative source with opposing numbers
    contradictory_primary_source = ResearchSource(
        id="src-pib-clarification",
        topic_id="top-contra",
        title="Clarification on Factory Subsidies",
        url="https://pib.gov.in/pressrelease/8888",
        publisher="Press Information Bureau",
        content_snippet="Ministry clarifies semiconductor venture was allocated 12000 crores subsidy, refuting incorrect reports of 50000 crores.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [contradictory_primary_source])

    # Must be marked CONFLICTING due to contradictory number qualifiers
    assert verified.verification_status == VerificationStatus.CONFLICTING
    assert "conflicting numbers" in verified.conflict_notes.lower() or "negation" in verified.conflict_notes.lower()
