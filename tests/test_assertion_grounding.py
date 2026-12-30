"""Deterministic adversarial test matrix for Step 02.5 Assertion-Level Grounding.

Covers all 20 adversarial scenarios:
1. Circular self-verification rejection.
2. Untracked headline provenance handling.
3. Primary source self-support with actual evidence.
4. Primary source domain irrelevance.
5. Primary source contradiction.
6. DNS rebinding transport defense (pinned IP).
7. Redirect SSRF defense.
8. Transport-proxy decoupling safety.
9. Blanket claim mapping rejection.
10. Unmapped factual assertion rejection.
11. Non-existent claim mapping rejection.
12. Non-verified claim mapping rejection.
13. Unsupported number in factual assertion.
14. Contradictory factual assertion.
15. Opinion assertion with unverified factual premise.
16. Unlabelled speculation rejection.
17. Labelled speculation accepted.
18. Insufficient verified material quarantine.
19. Historical script rejection (assertions=()).
20. End-to-end grounded script approval and DB assertion persistence.
"""
from __future__ import annotations

import io
import json
import socket
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from aarohi.database import connect, initialise
from aarohi.skills.wealthcodex.article_retriever import (
    PinnedIPConnectionManager,
    SafeArticleRetriever,
)
from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    AssertionType,
    CheckSeverity,
    ClaimType,
    EvidenceLevel,
    FactualClaim,
    HinglishScript,
    QualityCheckResult,
    ResearchSource,
    ScriptAssertion,
    ScriptStatus,
    TopicCandidate,
    TopicCategory,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.providers import MockTopicResearchProvider
from aarohi.skills.wealthcodex.quality_gates import QualityGateSummary, ScriptQualityGate
from aarohi.skills.wealthcodex.script_generator import (
    MockScriptGenerationProvider,
    OllamaScriptGenerationProvider,
)
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


@pytest.fixture
def test_db(tmp_path):
    db_path = tmp_path / "test_assertions.db"
    initialise(db_path)
    return db_path


# -----------------------------------------------------------------------------
# 1. Circular Self-Verification Rejection
# -----------------------------------------------------------------------------

def test_circular_self_verification_rejection():
    """A claim derived from source A cannot be verified by source A alone."""
    source_a = ResearchSource(
        id="src-daily-1",
        topic_id="top-1",
        title="AI Startup Funding Report",
        url="https://techdaily.example.com/ai-seed",
        publisher="Tech Daily",
        content_snippet="Bengaluru AI chipmaker secures $45 million in series A round.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-1",
        topic_id="top-1",
        claim_text="Bengaluru AI chipmaker secures $45 million in series A round.",
        origin_source_id="src-daily-1",
        claim_type=ClaimType.FACT,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [source_a])
    assert verified.verification_status != VerificationStatus.VERIFIED
    assert verified.verification_status in (
        VerificationStatus.PARTIALLY_VERIFIED,
        VerificationStatus.UNVERIFIED,
    )


# -----------------------------------------------------------------------------
# 2. Untracked Headline Provenance Handling
# -----------------------------------------------------------------------------

def test_untracked_headline_provenance_handling():
    """Untracked origin cannot verify via single secondary source; requires 2 independent or 1 primary."""
    claim = FactualClaim(
        id="clm-headline",
        topic_id="top-untracked",
        claim_text="Global cloud gaming revenue hits $8.2 billion in 2026",
        origin_source_id="discovery_provenance_untracked_top-untracked",
        claim_type=ClaimType.STATISTIC,
    )
    sec_source_1 = ResearchSource(
        id="src-sec-1",
        topic_id="top-untracked",
        title="Gaming Analysis",
        url="https://marketwatcher.example.org/1",
        publisher="Market Watcher",
        content_snippet="Global cloud gaming revenue hits $8.2 billion in 2026 with strong mobile adoption.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )

    # 1 secondary source is insufficient for untracked headline
    v1 = ClaimVerificationEngine.verify_claim(claim, [sec_source_1])
    assert v1.verification_status in (
        VerificationStatus.PARTIALLY_VERIFIED,
        VerificationStatus.UNVERIFIED,
    )

    # 2 independent secondary sources verify the claim
    sec_source_2 = ResearchSource(
        id="src-sec-2",
        topic_id="top-untracked",
        title="Industry Report",
        url="https://cloudtimes.example.net/2",
        publisher="Cloud Times",
        content_snippet="Cloud gaming market crossed $8.2 billion revenue milestone in 2026.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    v2 = ClaimVerificationEngine.verify_claim(claim, [sec_source_1, sec_source_2])
    assert v2.verification_status == VerificationStatus.VERIFIED


# -----------------------------------------------------------------------------
# 3. Primary Source Self-Support with Actual Evidence
# -----------------------------------------------------------------------------

def test_primary_source_self_support_with_actual_evidence():
    """An authoritative primary source can verify its own announcement when evidence is present."""
    primary_source = ResearchSource(
        id="src-pib-gov",
        topic_id="top-gov",
        title="PIB Cabinet Resolution",
        url="https://pib.gov.in/press/supercomputing",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion budget for national supercomputing infrastructure.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-pib",
        topic_id="top-gov",
        claim_text="Cabinet approves $1.2 billion budget for national supercomputing infrastructure",
        origin_source_id="src-pib-gov",
        claim_type=ClaimType.FACT,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [primary_source])
    assert verified.verification_status == VerificationStatus.VERIFIED
    assert "primary authoritative source" in verified.evidence_text.lower()


# -----------------------------------------------------------------------------
# 4. Primary Source Domain Irrelevance
# -----------------------------------------------------------------------------

def test_primary_source_domain_irrelevance():
    """Source on authoritative domain (.gov.in) with unrelated content leaves claim UNVERIFIED."""
    unrelated_pib = ResearchSource(
        id="src-pib-crops",
        topic_id="top-semi",
        title="Crop Procurement Status",
        url="https://pib.gov.in/press/crops",
        publisher="Press Information Bureau",
        content_snippet="Wheat procurement crossed 25 million metric tonnes during recent kharif season.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-semi",
        topic_id="top-semi",
        claim_text="Semiconductor fabrication facility approved for 50000 square feet cleanroom in Dholera",
        origin_source_id=None,
        claim_type=ClaimType.FACT,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [unrelated_pib])
    assert verified.verification_status == VerificationStatus.UNVERIFIED
    assert verified.confidence <= 0.35


# -----------------------------------------------------------------------------
# 5. Primary Source Contradiction
# -----------------------------------------------------------------------------

def test_primary_source_contradiction():
    """Authoritative source contradicting the claim marks it CONFLICTING."""
    sec_source = ResearchSource(
        id="src-rumor",
        topic_id="top-fin",
        title="Tech Rumors",
        url="https://rumors.example.com/fin",
        publisher="Blog",
        content_snippet="Fintech unicorn profits grew by 35% in recent annual audits.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    primary_sec_filing = ResearchSource(
        id="src-sec-filing",
        topic_id="top-fin",
        title="SEC Annual 10-K Filing",
        url="https://sec.gov/edgar/data/10k",
        publisher="US SEC",
        content_snippet="Fintech unicorn recorded severe net loss and profits declined by 35% in audited statements.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-profit",
        topic_id="top-fin",
        claim_text="Fintech unicorn profits grew by 35% in recent annual audits",
        origin_source_id=None,
        claim_type=ClaimType.FACT,
    )

    verified = ClaimVerificationEngine.verify_claim(claim, [sec_source, primary_sec_filing])
    assert verified.verification_status == VerificationStatus.CONFLICTING
    assert (
        "opposite directional trend" in verified.conflict_notes.lower()
        or "conflict" in verified.conflict_notes.lower()
    )


# -----------------------------------------------------------------------------
# 6. DNS Rebinding Transport Defense (Pinned IP)
# -----------------------------------------------------------------------------

def test_dns_rebinding_transport_defense():
    """Socket-level connection manager rejects private IP and connects directly to validated numeric IP."""
    with patch("socket.getaddrinfo") as mock_gai, patch("socket.create_connection") as mock_create_conn:
        mock_gai.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))
        ]
        with pytest.raises(ValueError, match="prohibited"):
            PinnedIPConnectionManager.fetch("http://sensitive.internal.corp/admin")
        mock_create_conn.assert_not_called()


# -----------------------------------------------------------------------------
# 7. Redirect SSRF Defense
# -----------------------------------------------------------------------------

def test_redirect_ssrf_defense():
    """Redirect target resolving to internal/loopback range is strictly rejected."""
    initial_url = "http://attacker.example.com/start"
    bad_redirect_url = "http://internal-metadata.example.com/keys"

    mock_sock = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 302
    mock_resp.getheader.side_effect = lambda h: bad_redirect_url if h.lower() == "location" else None

    with patch("socket.getaddrinfo") as mock_gai, \
         patch("socket.create_connection", return_value=mock_sock), \
         patch("http.client.HTTPConnection") as mock_http_conn:

        def gai_side_effect(host, port, proto=0):
            if host == "attacker.example.com":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
            if host == "internal-metadata.example.com":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 80))]
            return []

        mock_gai.side_effect = gai_side_effect
        conn_instance = mock_http_conn.return_value
        conn_instance.getresponse.return_value = mock_resp

        with pytest.raises(ValueError, match="SSRF security policy blocked redirect"):
            PinnedIPConnectionManager.fetch(initial_url, timeout=5.0)


# -----------------------------------------------------------------------------
# 8. Transport-Proxy Decoupling Safety
# -----------------------------------------------------------------------------

def test_transport_proxy_decoupling_safety():
    """Proxy environment configuration does not bypass pinned IP SSRF validation."""
    retriever = SafeArticleRetriever()
    with patch.dict(
        "os.environ", {"http_proxy": "http://10.0.0.100:8080", "https_proxy": "http://10.0.0.100:8080"}
    ), patch("socket.getaddrinfo") as mock_gai:
        mock_gai.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.100", 8080))
        ]
        result = retriever.retrieve("http://metadata.google.internal/computeMetadata/v1/")
        assert result.is_success is False
        assert "prohibited: Private address blocked" in result.error_message


# -----------------------------------------------------------------------------
# 9. Blanket Claim Mapping Rejection
# -----------------------------------------------------------------------------

def test_blanket_claim_mapping_rejection():
    """Script that blanket-maps unassociated claims is flagged with violations."""
    c1 = FactualClaim(
        id="c-used",
        topic_id="top-b",
        claim_text="Digital gaming market reached $3.8 billion",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="$3.8 billion",
    )
    c2 = FactualClaim(
        id="c-unassociated",
        topic_id="top-b",
        claim_text="Electric scooter sales crossed 50000 units",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="50000 units",
    )

    ast_factual = ScriptAssertion(
        id="ast-1",
        script_id="scr-b",
        section="setup",
        assertion_text="Digital gaming market reached $3.8 billion in audited revenue.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=("c-used",),
        evidence_passages=("$3.8 billion",),
        verification_status=VerificationStatus.VERIFIED,
        review_status=AssertionReviewStatus.APPROVED,
    )
    script = HinglishScript(
        id="scr-b",
        topic_id="top-b",
        version=1,
        hook="Hook title",
        setup="Setup text",
        core_insight="Insight text",
        takeaway="Takeaway text",
        call_to_action="Aarohi AI presenter follow karein!",
        full_text="Digital gaming market reached $3.8 billion in audited revenue.",
        word_count=50,
        estimated_duration_sec=21.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-used", "c-unassociated"),  # Blanket unmapped c-unassociated!
        assertions=(ast_factual,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(
        script, [c1, c2]
    )
    assert safe is False
    assert any("blanket claim mappings not associated with any specific assertion" in v for v in violations)


# -----------------------------------------------------------------------------
# 10. Unmapped Factual Assertion Rejection
# -----------------------------------------------------------------------------

def test_unmapped_factual_assertion_rejection():
    """Factual assertion lacking claim mappings is rejected and quarantined."""
    ast_unmapped = ScriptAssertion(
        id="ast-unmapped",
        script_id="scr-unmapped",
        section="setup",
        assertion_text="Domestic cloud compute usage doubled across metropolitan clusters.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(),  # Missing mapping!
    )
    script = HinglishScript(
        id="scr-unmapped",
        topic_id="top-unmapped",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Domestic cloud compute usage doubled across metropolitan clusters.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_unmapped,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [])
    assert safe is False
    assert any("has no mapped claim IDs" in v for v in violations)


# -----------------------------------------------------------------------------
# 11. Non-Existent Claim Mapping Rejection
# -----------------------------------------------------------------------------

def test_non_existent_claim_mapping_rejection():
    """Assertion referencing a non-existent claim ID triggers quarantine."""
    ast_invalid_cid = ScriptAssertion(
        id="ast-fake-cid",
        script_id="scr-bad",
        section="setup",
        assertion_text="Revenue crossed $2.5 billion in annual returns.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=("c-phantom-999",),
    )
    script = HinglishScript(
        id="scr-bad",
        topic_id="top-bad",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Revenue crossed $2.5 billion in annual returns.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-phantom-999",),
        assertions=(ast_invalid_cid,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [])
    assert safe is False
    assert any("references non-existent claim ID: c-phantom-999" in v for v in violations)


# -----------------------------------------------------------------------------
# 12. Non-Verified Claim Mapping Rejection
# -----------------------------------------------------------------------------

def test_non_verified_claim_mapping_rejection():
    """Assertion mapping to an UNVERIFIED or PARTIALLY_VERIFIED claim triggers quarantine."""
    unv_claim = FactualClaim(
        id="c-unv-1",
        topic_id="top-unv",
        claim_text="Autonomous drone delivery permits granted nationwide",
        verification_status=VerificationStatus.UNVERIFIED,
    )
    ast = ScriptAssertion(
        id="ast-unv",
        script_id="scr-unv",
        section="setup",
        assertion_text="Autonomous drone delivery permits granted nationwide across all states.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=("c-unv-1",),
    )
    script = HinglishScript(
        id="scr-unv",
        topic_id="top-unv",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Autonomous drone delivery permits granted nationwide across all states.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-unv-1",),
        assertions=(ast,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [unv_claim])
    assert safe is False
    assert any("maps to non-verified claim c-unv-1" in v for v in violations)


# -----------------------------------------------------------------------------
# 13. Unsupported Number in Factual Assertion
# -----------------------------------------------------------------------------

def test_unsupported_number_in_factual_assertion():
    """Factual assertion inventing unsupported numbers/percentages triggers quarantine."""
    claim = FactualClaim(
        id="c-verified-num",
        topic_id="top-num",
        claim_text="Digital payments volume reached $1.5 billion",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="$1.5 billion",
    )
    # Assertion claims $89.5 billion instead of $1.5 billion
    ast = ScriptAssertion(
        id="ast-fake-num",
        script_id="scr-num",
        section="setup",
        assertion_text="Digital payments volume skyrocketed to $89.5 billion in total transaction value.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=("c-verified-num",),
    )
    script = HinglishScript(
        id="scr-num",
        topic_id="top-num",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Digital payments volume skyrocketed to $89.5 billion in total transaction value.",
        word_count=45,
        estimated_duration_sec=19.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-verified-num",),
        assertions=(ast,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [claim])
    assert safe is False
    assert any("contains numbers not substantiated by mapped claims: 89.5" in v for v in violations)


# -----------------------------------------------------------------------------
# 14. Contradictory Factual Assertion
# -----------------------------------------------------------------------------

def test_contradictory_factual_assertion():
    """Factual assertion asserting the opposite of mapped claim triggers CONFLICTING and quarantine."""
    claim = FactualClaim(
        id="c-growth",
        topic_id="top-contra",
        claim_text="Quarterly export volume grew by 25%",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="grew by 25%",
    )
    # Assertion asserts decline instead of growth
    ast_contra = ScriptAssertion(
        id="ast-contra",
        script_id="scr-contra",
        section="setup",
        assertion_text="Quarterly export volume collapsed and dropped by 25%.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=("c-growth",),
    )
    script = HinglishScript(
        id="scr-contra",
        topic_id="top-contra",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Quarterly export volume collapsed and dropped by 25%.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=("c-growth",),
        assertions=(ast_contra,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [claim])
    assert safe is False
    assert any("contradicts mapped claim c-growth" in v for v in violations)


# -----------------------------------------------------------------------------
# 15. Opinion Assertion with Unverified Factual Premise
# -----------------------------------------------------------------------------

def test_opinion_assertion_with_unverified_factual_premise():
    """Opinion assertion embedding an unverified statistic triggers review/quarantine."""
    claim = FactualClaim(
        id="c-known",
        topic_id="top-op",
        claim_text="Gaming revenue reached $3.8 billion",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="$3.8 billion",
    )
    # Opinion assertion introduces unverified 78% drop premise
    ast_opinion = ScriptAssertion(
        id="ast-op",
        script_id="scr-op",
        section="core_insight",
        assertion_text="In our opinion, this 78% customer churn rate is devastating for legacy operators.",
        assertion_type=AssertionType.OPINION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-op",
        topic_id="top-op",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="In our opinion, this 78% customer churn rate is devastating for legacy operators.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_opinion,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [claim])
    assert safe is False
    assert any("Opinion assertion introduces unverified numerical premises: 78%" in v for v in violations)


# -----------------------------------------------------------------------------
# 16. Unlabelled Speculation Rejection
# -----------------------------------------------------------------------------

def test_unlabelled_speculation_rejection():
    """Speculative assertion lacking explicit speculative markers is rejected."""
    ast_unlabelled_spec = ScriptAssertion(
        id="ast-spec-bad",
        script_id="scr-spec",
        section="takeaway",
        assertion_text="The startup will dominate the entire European automotive market next year.",
        assertion_type=AssertionType.SPECULATION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-spec",
        topic_id="top-spec",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="The startup will dominate the entire European automotive market next year.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_unlabelled_spec,),
    )

    safe, violations = ClaimVerificationEngine.validate_script_against_claims(script, [])
    assert safe is False
    assert any("lacks explicit speculative labelling" in v for v in violations)


# -----------------------------------------------------------------------------
# 17. Labelled Speculation Accepted
# -----------------------------------------------------------------------------

def test_labelled_speculation_accepted():
    """Speculative assertion with proper markers is approved without claim mapping."""
    ast_labelled_spec = ScriptAssertion(
        id="ast-spec-ok",
        script_id="scr-spec-ok",
        section="takeaway",
        assertion_text="Market analysts believe potential future expansion ho sakta hai across tier-2 cities.",
        assertion_type=AssertionType.SPECULATION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-spec-ok",
        topic_id="top-spec-ok",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Market analysts believe potential future expansion ho sakta hai across tier-2 cities.",
        word_count=40,
        estimated_duration_sec=17.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_labelled_spec,),
    )

    is_valid, violations, annotated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is True
    assert len(violations) == 0
    assert annotated[0].review_status == AssertionReviewStatus.APPROVED


# -----------------------------------------------------------------------------
# 18. Insufficient Verified Material Quarantine
# -----------------------------------------------------------------------------

def test_insufficient_verified_material_quarantine():
    """When topic lacks verified claims, script generator refuses fabrication and quarantines draft."""
    provider = MockScriptGenerationProvider()
    topic = TopicCandidate(
        id="top-empty",
        title="Unverified Rumors Topic",
        category=TopicCategory.AI_TECH,
        summary="Unconfirmed rumors on internet forums.",
        source_url="https://forum.example.com",
        freshness_score=0.8,
        is_mock=False,
    )

    script = provider.generate(topic, sources=[], verified_claims=[])
    assert script.status == ScriptStatus.QUARANTINED
    assert any("Insufficient verified material" in r for r in script.quarantine_reasons)
    assert script.assertions == ()
    assert script.claim_mappings == ()


# -----------------------------------------------------------------------------
# 19. Historical Script Rejection
# -----------------------------------------------------------------------------

def test_historical_script_rejection():
    """An old script without assertion-level provenance (assertions=()) cannot receive production approval."""
    hook = "Cabinet ne supercomputing mission ke liye $1.2 billion budget officially approve kiya hai!"
    setup = "National artificial intelligence mission ko full financial clearance de di hai, jisse domestic computing hub banaya ja sake."
    core_insight = "Is central allocation se 10000 GPU computing capacity state-of-the-art research institutes ko allocate ki jayegi."
    takeaway = "Indian developers aur tech startups ko ab affordable cloud compute access milega, jisse research aur development fast-track hoga."
    cta = "Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!"
    full_text = f"{hook} {setup} {core_insight} {takeaway} {cta}"
    words = len(full_text.split())

    legacy_script = HinglishScript(
        id="scr-legacy-1",
        topic_id="top-leg",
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
        claim_mappings=("c-leg-1", "c-leg-2"),
        assertions=(),  # Legacy script lacking assertions!
    )

    source = ResearchSource(
        id="src-pib-leg",
        topic_id="top-leg",
        title="PIB Notice",
        url="https://pib.gov.in/press/1",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion budget with 10000 GPUs.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claims = [
        FactualClaim(
            id="c-leg-1",
            topic_id="top-leg",
            claim_text="Cabinet approves $1.2 billion budget",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="$1.2 billion",
        ),
        FactualClaim(
            id="c-leg-2",
            topic_id="top-leg",
            claim_text="10000 GPU computing capacity",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="10000 GPUs",
        ),
    ]

    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        legacy_script, sources=[source], verified_claims=claims
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("Script lacks assertion-level provenance. Production approval blocked." in r for r in reasons)


# -----------------------------------------------------------------------------
# 20. End-to-End Grounded Script Approval & DB Assertion Persistence
# -----------------------------------------------------------------------------

def test_end_to_end_grounded_script_approval_and_persistence(test_db):
    """End-to-end grounded script achieves APPROVED status and persists assertions to SQLite."""
    service = WealthCodeXService(database_path=test_db)

    # 1. Insert a live topic candidate
    topic = TopicCandidate(
        id="top-e2e-live",
        title="Cabinet Approves IndiaAI Supercomputing Mission",
        category=TopicCategory.AI_TECH,
        summary="Government approves $1.2 billion budget allocating 10000 GPUs.",
        source_url="https://pib.gov.in/press/indiaai",
        freshness_score=0.95,
        is_mock=False,
    )

    # 2. Add primary source and verified claims
    primary_source = ResearchSource(
        id="src-e2e-pib",
        topic_id=topic.id,
        title="PIB Official Cabinet Notification",
        url="https://pib.gov.in/press/indiaai",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion budget allocating 10000 GPUs for national supercomputing infrastructure.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim1 = FactualClaim(
        id="clm-e2e-1",
        topic_id=topic.id,
        source_id=primary_source.id,
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        origin_source_id=primary_source.id,
        claim_type=ClaimType.FACT,
        verification_status=VerificationStatus.VERIFIED,
        confidence=0.98,
        evidence_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        is_mock=False,
    )
    claim2 = FactualClaim(
        id="clm-e2e-2",
        topic_id=topic.id,
        source_id=primary_source.id,
        claim_text="Supercomputing infrastructure provisions 10000 GPUs for research",
        origin_source_id=primary_source.id,
        claim_type=ClaimType.FACT,
        verification_status=VerificationStatus.VERIFIED,
        confidence=0.98,
        evidence_text="allocating 10000 GPUs for national supercomputing infrastructure",
        is_mock=False,
    )

    now = datetime.now(UTC).isoformat()
    with connect(test_db) as db:
        db.execute(
            """INSERT INTO wcx_topics (
                id, title, summary, category, source_url, published_at,
                discovered_at, relevance_score, freshness_score, dedup_hash,
                is_mock, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                topic.id, topic.title, topic.summary, topic.category.value,
                topic.source_url, topic.published_at, topic.discovered_at,
                topic.relevance_score, topic.freshness_score, topic.dedup_hash,
                0, topic.status.value, now, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_sources (
                id, topic_id, title, url, publisher, published_at,
                retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                primary_source.id, primary_source.topic_id, primary_source.title,
                primary_source.url, primary_source.publisher, now,
                now, primary_source.content_snippet, primary_source.credibility_score,
                0, primary_source.evidence_level.value, now,
            ),
        )
        for c in (claim1, claim2):
            db.execute(
                """INSERT INTO wcx_claims (
                    id, topic_id, source_id, origin_source_id, claim_text,
                    claim_type, verification_status, confidence, evidence_text,
                    conflict_notes, is_mock, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    c.id, c.topic_id, c.source_id, c.origin_source_id, c.claim_text,
                    c.claim_type.value, c.verification_status.value, c.confidence,
                    c.evidence_text, c.conflict_notes, 0, now, now,
                ),
            )

    # 3. Generate script via service
    script, _checks = service.generate_script(topic.id)

    # Verify production approval
    assert script.status == ScriptStatus.APPROVED
    assert len(script.quarantine_reasons) == 0
    assert 40.0 <= script.estimated_duration_sec <= 65.0
    assert len(script.assertions) == 5
    assert len(script.claim_mappings) >= 1

    # Verify assertion persistence in DB
    persisted_assertions = service.get_assertions_for_script(script.id)
    assert len(persisted_assertions) == 5
    assert any(a.assertion_type == AssertionType.FACTUAL for a in persisted_assertions)
    assert any(a.section == "hook" for a in persisted_assertions)
    assert any(a.section == "setup" for a in persisted_assertions)
    assert any(a.section == "core_insight" for a in persisted_assertions)
    assert any(a.section == "takeaway" for a in persisted_assertions)
    assert any(a.section == "call_to_action" for a in persisted_assertions)

    # Verify retrieval via get_script_by_topic includes assertions
    retrieved_script = service.get_script_by_topic(topic.id)
    assert retrieved_script is not None
    assert len(retrieved_script.assertions) == 5
    assert retrieved_script.assertions[0].section == "hook"


# =============================================================================
# Step 02.6 Regression Tests: Premise Grounding & Evidence Semantic Integrity
# =============================================================================


def test_unsupported_factual_statement_classified_as_opinion():
    """An assertion labelled OPINION containing an ungrounded factual event premise is quarantined."""
    ast = ScriptAssertion(
        id="ast-op-premise",
        script_id="scr-op-premise",
        section="core_insight",
        assertion_text="In our opinion, Google acquired DuckDuckGo to monopolize secure privacy search.",
        assertion_type=AssertionType.OPINION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-op-premise",
        topic_id="top-1",
        version=1,
        hook="Hook text for testing.",
        setup="Setup text for testing.",
        core_insight="Insight text for testing.",
        takeaway="Takeaway text for testing.",
        call_to_action="Call to action for testing.",
        full_text="In our opinion, Google acquired DuckDuckGo to monopolize secure privacy search.",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert any("Opinion assertion contains ungrounded factual premise but lacks mapped verified claims" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
    assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


def test_unsupported_factual_statement_classified_as_analysis():
    """An assertion labelled ANALYSIS asserting an ungrounded event premise is quarantined."""
    ast = ScriptAssertion(
        id="ast-an-premise",
        script_id="scr-an-premise",
        section="core_insight",
        assertion_text="Our detailed market analysis confirms that Reliance shut down 5G networks in rural areas.",
        assertion_type=AssertionType.ANALYSIS,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-an-premise",
        topic_id="top-2",
        version=1,
        hook="Hook text",
        setup="Setup text",
        core_insight="Insight text",
        takeaway="Takeaway text",
        call_to_action="Call to action",
        full_text="Our detailed market analysis confirms that Reliance shut down 5G networks in rural areas.",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert any("Analysis assertion contains ungrounded factual premise but lacks mapped verified claims" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
    assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


def test_unsupported_factual_statement_hidden_in_presentation():
    """A PRESENTATION assertion asserting a factual event is quarantined if not grounded."""
    ast = ScriptAssertion(
        id="ast-pres-premise",
        script_id="scr-pres-premise",
        section="setup",
        assertion_text="Look at this announcement: Apple launched a free iPhone for all developers worldwide.",
        assertion_type=AssertionType.PRESENTATION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-pres-premise",
        topic_id="top-3",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Look at this announcement: Apple launched a free iPhone for all developers worldwide.",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert any("Presentation assertion in section 'setup' contains ungrounded factual statement" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_unsupported_factual_hook():
    """A hook asserting a factual event without verified claim grounding triggers quarantine."""
    ast_hook = ScriptAssertion(
        id="ast-hook-ungrounded",
        script_id="scr-hook-ungrounded",
        section="hook",
        assertion_text="Breaking news: Tata Motors bought Tesla yesterday for $100 billion!",
        assertion_type=AssertionType.PRESENTATION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-hook-ungrounded",
        topic_id="top-4",
        version=1,
        hook="Breaking news: Tata Motors bought Tesla yesterday for $100 billion!",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Breaking news: Tata Motors bought Tesla yesterday for $100 billion!",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_hook,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert any("Presentation assertion in section 'hook' contains ungrounded factual statement" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_unsupported_factual_cta():
    """A CTA asserting an ungrounded promotional event triggers quarantine."""
    ast_cta = ScriptAssertion(
        id="ast-cta-ungrounded",
        script_id="scr-cta-ungrounded",
        section="call_to_action",
        assertion_text="Sign up right now because Tesla is giving away 500 free electric cars!",
        assertion_type=AssertionType.PRESENTATION,
        claim_ids=(),
    )
    script = HinglishScript(
        id="scr-cta-ungrounded",
        topic_id="top-5",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="Sign up right now because Tesla is giving away 500 free electric cars!",
        full_text="Sign up right now because Tesla is giving away 500 free electric cars!",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=(ast_cta,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert any("Presentation assertion in section 'call_to_action' contains ungrounded factual statement" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_one_shared_keyword_incorrectly_treated_as_evidence():
    """Sharing only one substantive keyword between assertion and claim is rejected as insufficient support."""
    claim = FactualClaim(
        id="clm-airport",
        topic_id="top-6",
        claim_text="Government opens new international airport terminal in Delhi",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Government opens new international airport terminal in Delhi",
    )
    ast = ScriptAssertion(
        id="ast-ev-safety",
        script_id="scr-ev-safety",
        section="setup",
        assertion_text="Government announces electric vehicle battery safety standards",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
    )
    script = HinglishScript(
        id="scr-ev-safety",
        topic_id="top-6",
        version=1,
        hook="Hook",
        setup="Government announces electric vehicle battery safety standards",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Government announces electric vehicle battery safety standards",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is False
    assert any("only 1 shared keyword" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
    assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


def test_correct_number_but_incorrect_meaning():
    """Matching numbers with unrelated substantive meaning fails validation."""
    claim = FactualClaim(
        id="clm-gpu-alloc",
        topic_id="top-7",
        claim_text="Cabinet approves national mission allocating 10000 GPUs",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves national mission allocating 10000 GPUs",
    )
    ast = ScriptAssertion(
        id="ast-ev-recall",
        script_id="scr-ev-recall",
        section="setup",
        assertion_text="Automaker recalled 10000 electric delivery vans due to steering defects",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
    )
    script = HinglishScript(
        id="scr-ev-recall",
        topic_id="top-7",
        version=1,
        hook="Hook",
        setup="Automaker recalled 10000 electric delivery vans due to steering defects",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Automaker recalled 10000 electric delivery vans due to steering defects",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is False
    assert any("matching numbers but incorrect meaning" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
    assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


def test_verified_claim_mapped_to_unrelated_assertion():
    """Factual assertion mapped to a completely unrelated verified claim is quarantined."""
    claim = FactualClaim(
        id="clm-satellite",
        topic_id="top-8",
        claim_text="ISRO successfully launched ocean monitoring satellite into orbit",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="ISRO successfully launched ocean monitoring satellite into orbit",
    )
    ast = ScriptAssertion(
        id="ast-bank-rates",
        script_id="scr-bank-rates",
        section="setup",
        assertion_text="State Bank raised fixed deposit interest rates by half percent",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
    )
    script = HinglishScript(
        id="scr-bank-rates",
        topic_id="top-8",
        version=1,
        hook="Hook",
        setup="State Bank raised fixed deposit interest rates by half percent",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="State Bank raised fixed deposit interest rates by half percent",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is False
    assert any("lacks demonstrable support from mapped claims" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_assertion_evidence_passage_does_not_support_assertion():
    """Attached evidence passage that does not support assertion text triggers quarantine."""
    claim = FactualClaim(
        id="clm-semicon",
        topic_id="top-9",
        claim_text="Government sanctions semiconductor manufacturing plant subsidies",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="sanctions semiconductor manufacturing plant subsidies",
    )
    ast = ScriptAssertion(
        id="ast-semicon",
        script_id="scr-semicon",
        section="setup",
        assertion_text="Government sanctions semiconductor manufacturing plant subsidies",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
        evidence_passages=("Cricket board announces national team squad for upcoming tournament",),
    )
    script = HinglishScript(
        id="scr-semicon",
        topic_id="top-9",
        version=1,
        hook="Hook",
        setup="Government sanctions semiconductor manufacturing plant subsidies",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Government sanctions semiconductor manufacturing plant subsidies",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is False
    assert any("Assertion evidence passage does not support the assertion" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_generator_attempting_to_attach_unrelated_verified_claims():
    """Generator attempting to map an unrelated claim to disguise unsupported content is blocked."""
    claim = FactualClaim(
        id="clm-ai-budget",
        topic_id="top-10",
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="$1.2 billion budget allocating 10000 GPUs",
    )
    # Generator fabricates unrelated micro-transaction insight and attaches clm-ai-budget
    ast_core = ScriptAssertion(
        id="ast-core-fabrication",
        script_id="scr-core-fabrication",
        section="core_insight",
        assertion_text="Mobile games generate 90% revenue from recurring digital micro-transactions",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
    )
    script = HinglishScript(
        id="scr-core-fabrication",
        topic_id="top-10",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Mobile games generate 90% revenue from recurring digital micro-transactions",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Mobile games generate 90% revenue from recurring digital micro-transactions",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast_core,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is False
    assert any("contains numbers not substantiated by mapped claims: 90%" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED


def test_unvalidated_draft_assertion_persisted_with_validated_status(test_db):
    """Assertions generated as draft NEEDS_REVIEW are persisted with validated review status (APPROVED or QUARANTINED)."""
    service = WealthCodeXService(database_path=test_db)

    topic = TopicCandidate(
        id="top-status-test",
        title="Cabinet Approves IndiaAI Supercomputing Mission",
        category=TopicCategory.AI_TECH,
        summary="Government approves $1.2 billion budget allocating 10000 GPUs.",
        source_url="https://pib.gov.in/press/indiaai",
        freshness_score=0.95,
        is_mock=False,
    )
    primary_source = ResearchSource(
        id="src-pib-status",
        topic_id=topic.id,
        title="PIB Notification",
        url="https://pib.gov.in/press/indiaai",
        publisher="Press Information Bureau",
        content_snippet="Cabinet approves $1.2 billion budget allocating 10000 GPUs for national supercomputing infrastructure.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim1 = FactualClaim(
        id="clm-status-1",
        topic_id=topic.id,
        source_id=primary_source.id,
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        origin_source_id=primary_source.id,
        claim_type=ClaimType.FACT,
        verification_status=VerificationStatus.VERIFIED,
        confidence=0.98,
        evidence_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        is_mock=False,
    )

    now = datetime.now(UTC).isoformat()
    with connect(test_db) as db:
        db.execute(
            """INSERT INTO wcx_topics (
                id, title, summary, category, source_url, published_at,
                discovered_at, relevance_score, freshness_score, dedup_hash,
                is_mock, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                topic.id, topic.title, topic.summary, topic.category.value,
                topic.source_url, topic.published_at, topic.discovered_at,
                topic.relevance_score, topic.freshness_score, topic.dedup_hash,
                0, topic.status.value, now, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_sources (
                id, topic_id, title, url, publisher, published_at,
                retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                primary_source.id, primary_source.topic_id, primary_source.title,
                primary_source.url, primary_source.publisher, now,
                now, primary_source.content_snippet, primary_source.credibility_score,
                0, primary_source.evidence_level.value, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_claims (
                id, topic_id, source_id, origin_source_id, claim_text,
                claim_type, verification_status, confidence, evidence_text,
                conflict_notes, is_mock, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                claim1.id, claim1.topic_id, claim1.source_id, claim1.origin_source_id, claim1.claim_text,
                claim1.claim_type.value, claim1.verification_status.value, claim1.confidence,
                claim1.evidence_text, claim1.conflict_notes, 0, now, now,
            ),
        )

    # Generate script via service
    script, _ = service.generate_script(topic.id)

    # 1. Assertions on returned script are APPROVED, not raw draft NEEDS_REVIEW
    assert all(a.review_status == AssertionReviewStatus.APPROVED for a in script.assertions)

    # 2. Relational assertions in SQLite are APPROVED
    relational_assertions = service.get_assertions_for_script(script.id)
    assert len(relational_assertions) == 5
    assert all(a.review_status == AssertionReviewStatus.APPROVED for a in relational_assertions)

    # 3. Assertions in assertions_json are consistent with relational assertions
    with connect(test_db) as db:
        row = db.execute("SELECT assertions_json FROM wcx_scripts WHERE id=?", (script.id,)).fetchone()
    json_assertions = json.loads(row["assertions_json"])
    assert len(json_assertions) == 5
    assert all(a["review_status"] == AssertionReviewStatus.APPROVED.value for a in json_assertions)


def test_valid_opinion_clearly_distinguished_from_unsupported_factual_premise():
    """Pure opinions and grounded opinions are accepted and distinguished from ungrounded factual premises."""
    claim = FactualClaim(
        id="clm-valid-op",
        topic_id="top-12",
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
    )

    # Pure opinion: no numbers, no factual action terms
    pure_opinion = ScriptAssertion(
        id="ast-pure-op",
        script_id="scr-valid-op",
        section="takeaway",
        assertion_text="In our view, long-term focus and customer trust are essential for enduring brand equity.",
        assertion_type=AssertionType.OPINION,
        claim_ids=(),
    )

    # Grounded opinion: contains factual premise (10000 GPUs, allocate) but is grounded in verified claim
    grounded_opinion = ScriptAssertion(
        id="ast-grounded-op",
        script_id="scr-valid-op",
        section="core_insight",
        assertion_text="In our analysis, the decision allocating 10000 GPUs provides domestic researchers a crucial advantage.",
        assertion_type=AssertionType.ANALYSIS,
        claim_ids=(claim.id,),
    )

    script = HinglishScript(
        id="scr-valid-op",
        topic_id="top-12",
        version=1,
        hook="Hook text",
        setup="Setup text",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Full text content for script testing.",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(pure_opinion, grounded_opinion),
    )

    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [claim])
    assert is_valid is True
    assert len(violations) == 0
    assert validated[0].review_status == AssertionReviewStatus.APPROVED
    assert validated[1].review_status == AssertionReviewStatus.APPROVED


# =============================================================================
# Step 02.6.1 Adversarial Regression Tests: Closing Remaining Bypasses
# =============================================================================


def test_unmapped_factual_assertion_with_number_from_unrelated_verified_claim():
    """Matching number in an unrelated verified claim must NEVER excuse missing assertion mapping."""
    unrelated_claim = FactualClaim(
        id="clm-unrel-10k",
        topic_id="top-bypass-num",
        source_id="src-unrel-10k",
        claim_text="Cabinet approves national mission allocating 10000 GPUs for universities",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves national mission allocating 10000 GPUs for universities",
    )

    assertions = (
        ScriptAssertion(
            id="ast-num-op",
            script_id="scr-bypass-num",
            section="core_insight",
            assertion_text="In our opinion, recalling 10000 electric scooters damaged commuter confidence.",
            assertion_type=AssertionType.OPINION,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-num-an",
            script_id="scr-bypass-num",
            section="takeaway",
            assertion_text="Analysis suggests 10000 delivery vans stalled due to battery fires.",
            assertion_type=AssertionType.ANALYSIS,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-num-pres",
            script_id="scr-bypass-num",
            section="hook",
            assertion_text="Share below: 10000 subscribers received free laptops yesterday.",
            assertion_type=AssertionType.PRESENTATION,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-num-spec",
            script_id="scr-bypass-num",
            section="takeaway",
            assertion_text="Shayad competitor closed 10000 retail stores next quarter.",
            assertion_type=AssertionType.SPECULATION,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-num-fact",
            script_id="scr-bypass-num",
            section="setup",
            assertion_text="Automaker recalled 10000 electric vans across major showrooms.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(),
        ),
    )

    script = HinglishScript(
        id="scr-bypass-num",
        topic_id="top-bypass-num",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Full text mentioning 10000.",
        word_count=50,
        estimated_duration_sec=21.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=assertions,
    )

    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
        script, [unrelated_claim]
    )
    assert is_valid is False
    assert len(validated) == 5
    for v_ast in validated:
        assert v_ast.review_status == AssertionReviewStatus.QUARANTINED
        assert v_ast.verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED
    assert any("Opinion assertion" in v and "lacks mapped verified claims" in v for v in violations)
    assert any("Analysis assertion" in v and "lacks mapped verified claims" in v for v in violations)
    assert any("Presentation assertion" in v and "lacks mapped verified claims" in v for v in violations)
    assert any("Speculation assertion" in v and "lacks mapped verified claims" in v for v in violations)
    assert any("has no mapped claim IDs" in v for v in violations)


def test_unmapped_factual_assertion_with_no_number():
    """Unmapped non-numeric factual premises across all assertion types are quarantined."""
    assertions = (
        ScriptAssertion(
            id="ast-nonum-fact",
            script_id="scr-nonum",
            section="setup",
            assertion_text="Tata Motors acquired a European solid-state battery supplier.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-nonum-op",
            script_id="scr-nonum",
            section="core_insight",
            assertion_text="In our opinion, Reliance suspended broadband access across rural hubs.",
            assertion_type=AssertionType.OPINION,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-nonum-an",
            script_id="scr-nonum",
            section="takeaway",
            assertion_text="Strategic analysis confirms Apple discontinued desktop hardware permanently.",
            assertion_type=AssertionType.ANALYSIS,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-nonum-pres",
            script_id="scr-nonum",
            section="call_to_action",
            assertion_text="Subscribe now because Microsoft filed an emergency patent lawsuit today.",
            assertion_type=AssertionType.PRESENTATION,
            claim_ids=(),
        ),
        ScriptAssertion(
            id="ast-nonum-spec",
            script_id="scr-nonum",
            section="takeaway",
            assertion_text="Possibly the logistics giant filed for insolvency protection last night.",
            assertion_type=AssertionType.SPECULATION,
            claim_ids=(),
        ),
    )
    script = HinglishScript(
        id="scr-nonum",
        topic_id="top-nonum",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Non-numeric unmapped factual premises.",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(),
        assertions=assertions,
    )

    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(script, [])
    assert is_valid is False
    assert len(validated) == 5
    for v_ast in validated:
        assert v_ast.review_status == AssertionReviewStatus.QUARANTINED
        assert v_ast.verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED
    assert any("has no mapped claim IDs" in v for v in violations)
    assert any("lacks mapped verified claims" in v for v in violations)


def test_evidence_passage_sharing_only_one_generic_word():
    """Evidence passage sharing only a single generic or isolated keyword is rejected."""
    source = ResearchSource(
        id="src-gen-1",
        topic_id="top-gen-1",
        title="Market Brief",
        url="https://example.com/brief",
        publisher="Example News",
        content_snippet="Market report covered seasonal agricultural rainfall.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-gen-1",
        topic_id="top-gen-1",
        source_id=source.id,
        claim_text="Market approved semiconductor fabrication subsidy rollout",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Market report covered seasonal agricultural rainfall.",
    )
    ast_generic = ScriptAssertion(
        id="ast-ep-generic",
        script_id="scr-ep-generic",
        section="setup",
        assertion_text="Market expanded semiconductor fabrication subsidies",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
        source_ids=(source.id,),
        evidence_passages=("Market report covered seasonal agricultural rainfall.",),
    )
    script = HinglishScript(
        id="scr-ep-generic",
        topic_id="top-gen-1",
        version=1,
        hook="Hook",
        setup="Market expanded semiconductor fabrication subsidies",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Market expanded semiconductor fabrication subsidies",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast_generic,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
        script, [claim], sources=[source]
    )
    assert is_valid is False
    assert any("shares only generic word(s)" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
    assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


def test_evidence_passage_sharing_only_a_number():
    """Evidence passage sharing only a number or bare numeric quantity never qualifies as support."""
    source = ResearchSource(
        id="src-num-only",
        topic_id="top-ep-num",
        title="Scholarship Notice",
        url="https://example.gov/scholarships",
        publisher="Education Ministry",
        content_snippet="Ministry approved 10000 scholarships for coastal universities.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-num-only",
        topic_id="top-ep-num",
        source_id=source.id,
        claim_text="Ministry approved 10000 scholarships for coastal universities",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Ministry approved 10000 scholarships for coastal universities.",
    )
    ast = ScriptAssertion(
        id="ast-ep-num",
        script_id="scr-ep-num",
        section="setup",
        assertion_text="Automaker recalled 10000 delivery vans due to steering defects",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
        source_ids=(source.id,),
        evidence_passages=("Ministry approved 10000 scholarships for coastal universities.",),
    )
    script = HinglishScript(
        id="scr-ep-num",
        topic_id="top-ep-num",
        version=1,
        hook="Hook",
        setup="Automaker recalled 10000 delivery vans",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Automaker recalled 10000 delivery vans due to steering defects",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast,),
    )
    is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
        script, [claim], sources=[source]
    )
    assert is_valid is False
    assert any("shares only matching number(s)" in v for v in violations)
    assert validated[0].review_status == AssertionReviewStatus.QUARANTINED

    # Also ensure bare number+magnitude string like '$1.2 billion' never passes
    src_b = ResearchSource(
        id="src-b",
        topic_id="top-b2",
        title="Budget",
        url="https://pib.gov.in/b",
        publisher="PIB",
        content_snippet="Cabinet approves $1.2 billion budget for AI supercomputing mission.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    clm_b = FactualClaim(
        id="clm-b",
        topic_id="top-b2",
        source_id=src_b.id,
        claim_text="Cabinet approves $1.2 billion budget for AI supercomputing mission",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves $1.2 billion budget for AI supercomputing mission.",
    )
    ast_b = ScriptAssertion(
        id="ast-b",
        script_id="scr-b2",
        section="setup",
        assertion_text="Cabinet approves $1.2 billion budget for AI supercomputing mission",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(clm_b.id,),
        source_ids=(src_b.id,),
        evidence_passages=("$1.2 billion",),
    )
    scr_b = HinglishScript(
        id="scr-b2",
        topic_id="top-b2",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="CTA",
        full_text="Cabinet approves $1.2 billion budget for AI supercomputing mission",
        word_count=45,
        estimated_duration_sec=20.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(clm_b.id,),
        assertions=(ast_b,),
    )
    valid_b, viol_b, val_b = ClaimVerificationEngine.validate_assertion_grounding(
        scr_b, [clm_b], sources=[src_b]
    )
    assert valid_b is False
    assert val_b[0].review_status == AssertionReviewStatus.QUARANTINED
    assert any("shares only matching number(s)" in v for v in viol_b)


def test_empty_evidence_passage_on_factual_assertion():
    """Factual assertions with empty tuple or whitespace-only evidence passages are quarantined."""
    source = ResearchSource(
        id="src-empty-ep",
        topic_id="top-empty-ep",
        title="Official Policy",
        url="https://pib.gov.in/policy",
        publisher="PIB",
        content_snippet="Reserve Bank kept benchmark repo rate steady at 6.5% today.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-empty-ep",
        topic_id="top-empty-ep",
        source_id=source.id,
        claim_text="Reserve Bank kept benchmark repo rate steady at 6.5%",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Reserve Bank kept benchmark repo rate steady at 6.5% today.",
    )

    for idx, passages in enumerate(((), ("",), ("   ",))):
        ast = ScriptAssertion(
            id=f"ast-empty-{idx}",
            script_id=f"scr-empty-{idx}",
            section="setup",
            assertion_text="Reserve Bank kept benchmark repo rate steady at 6.5%",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(claim.id,),
            source_ids=(source.id,),
            evidence_passages=passages,
        )
        script = HinglishScript(
            id=f"scr-empty-{idx}",
            topic_id="top-empty-ep",
            version=1,
            hook="Hook text",
            setup="Reserve Bank kept benchmark repo rate steady at 6.5%",
            core_insight="Insight text",
            takeaway="Takeaway text",
            call_to_action="Aarohi AI presenter",
            full_text=" ".join(["word"] * 105 + ["6.5%", "Aarohi", "AI", "presenter"]),
            word_count=109,
            estimated_duration_sec=46.4,
            status=ScriptStatus.DRAFT,
            is_mock=False,
            claim_mappings=(claim.id,),
            assertions=(ast,),
        )
        is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
            script, [claim], sources=[source]
        )
        assert is_valid is False
        assert validated[0].review_status == AssertionReviewStatus.QUARANTINED
        assert validated[0].verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED
        assert any("empty" in v.lower() for v in violations)


def test_evidence_passage_unrelated_to_mapped_source():
    """Evidence passage sharing assertion words but untraceable to mapped source fails verification."""
    src_ai = ResearchSource(
        id="src-ai",
        topic_id="top-src-trace",
        title="AI Mission",
        url="https://pib.gov.in/ai",
        publisher="PIB",
        content_snippet="Cabinet approves $1.2 billion AI supercomputing mission allocating 10000 GPUs.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    src_other = ResearchSource(
        id="src-other",
        topic_id="top-src-trace",
        title="Unrelated Defense Report",
        url="https://example.com/defense",
        publisher="Daily Portal",
        content_snippet="Cabinet approves $1.2 billion orbital telemetry program.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=False,
    )
    claim = FactualClaim(
        id="clm-ai",
        topic_id="top-src-trace",
        source_id=src_ai.id,
        claim_text="Cabinet approves $1.2 billion AI supercomputing mission allocating 10000 GPUs",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Cabinet approves $1.2 billion AI supercomputing mission allocating 10000 GPUs.",
    )
    # Forged passage repeats assertion words cleanly, so keyword check vs assertion alone would pass,
    # YET this passage does not trace to claim.evidence_text or src_ai.content_snippet!
    ast_forged = ScriptAssertion(
        id="ast-forged-ep",
        script_id="scr-forged-ep",
        section="setup",
        assertion_text="Cabinet approves $1.2 billion AI supercomputing mission allocating 10000 GPUs",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim.id,),
        source_ids=(src_ai.id,),
        evidence_passages=("Blog claims Cabinet approves $1.2 billion AI supercomputing mission for private banks.",),
    )
    script = HinglishScript(
        id="scr-forged-ep",
        topic_id="top-src-trace",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="Aarohi AI presenter",
        full_text="Cabinet approves $1.2 billion AI supercomputing mission allocating 10000 GPUs Aarohi AI presenter "
        + " ".join(["text"] * 100),
        word_count=115,
        estimated_duration_sec=48.9,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim.id,),
        assertions=(ast_forged,),
    )
    status, _checks, reasons = ScriptQualityGate.run_all_checks(
        script, sources=[src_ai, src_other], verified_claims=[claim]
    )
    assert status == ScriptStatus.QUARANTINED
    assert any("not traceable to any mapped claim" in r for r in reasons)

    # Now supply evidence_text in claim copied from outside src_ai (stale/mismatched source)
    claim_bad_src = FactualClaim(
        id="clm-bad-src",
        topic_id="top-src-trace",
        source_id=src_ai.id,
        claim_text="Cabinet approves $1.2 billion AI supercomputing mission",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Orbital telemetry defense budget approvals totaled $1.2 billion.",
    )
    ast_bad_src = ScriptAssertion(
        id="ast-bad-src",
        script_id="scr-bad-src",
        section="setup",
        assertion_text="Orbital telemetry defense budget approvals totaled $1.2 billion.",
        assertion_type=AssertionType.FACTUAL,
        claim_ids=(claim_bad_src.id,),
        source_ids=(src_ai.id,),
        evidence_passages=("Orbital telemetry defense budget approvals totaled $1.2 billion.",),
    )
    scr_bad_src = HinglishScript(
        id="scr-bad-src",
        topic_id="top-src-trace",
        version=1,
        hook="Hook",
        setup="Setup",
        core_insight="Insight",
        takeaway="Takeaway",
        call_to_action="Aarohi AI presenter",
        full_text="Orbital telemetry defense budget approvals totaled $1.2 billion. Aarohi AI presenter "
        + " ".join(["text"] * 100),
        word_count=112,
        estimated_duration_sec=47.7,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=(claim_bad_src.id,),
        assertions=(ast_bad_src,),
    )
    is_valid2, viol2, val2 = ClaimVerificationEngine.validate_assertion_grounding(
        scr_bad_src, [claim_bad_src], sources=[src_ai, src_other]
    )
    assert is_valid2 is False
    assert val2[0].review_status == AssertionReviewStatus.QUARANTINED
    assert any("unrelated to mapped source" in v for v in viol2)


def test_empty_validation_result_must_not_persist_draft_assertions(test_db):
    """When quality gate returns empty validation result, draft assertions must NOT be persisted."""
    service = WealthCodeXService(database_path=test_db)
    topic = TopicCandidate(
        id="top-empty-val",
        title="Cabinet Approves IndiaAI Supercomputing Mission",
        category=TopicCategory.AI_TECH,
        summary="Government approves $1.2 billion budget allocating 10000 GPUs.",
        source_url="https://pib.gov.in/press/indiaai",
        freshness_score=0.95,
        is_mock=False,
    )
    primary_source = ResearchSource(
        id="src-empty-val",
        topic_id=topic.id,
        title="PIB Notice",
        url="https://pib.gov.in/press/indiaai",
        publisher="PIB",
        content_snippet="Cabinet approves $1.2 billion budget allocating 10000 GPUs.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim1 = FactualClaim(
        id="clm-empty-val-1",
        topic_id=topic.id,
        source_id=primary_source.id,
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        origin_source_id=primary_source.id,
        claim_type=ClaimType.FACT,
        verification_status=VerificationStatus.VERIFIED,
        confidence=0.98,
        evidence_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs.",
        is_mock=False,
    )
    now = datetime.now(UTC).isoformat()
    with connect(test_db) as db:
        db.execute(
            """INSERT INTO wcx_topics (
                id, title, summary, category, source_url, published_at,
                discovered_at, relevance_score, freshness_score, dedup_hash,
                is_mock, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                topic.id, topic.title, topic.summary, topic.category.value,
                topic.source_url, topic.published_at, topic.discovered_at,
                topic.relevance_score, topic.freshness_score, topic.dedup_hash,
                0, topic.status.value, now, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_sources (
                id, topic_id, title, url, publisher, published_at,
                retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                primary_source.id, primary_source.topic_id, primary_source.title,
                primary_source.url, primary_source.publisher, now,
                now, primary_source.content_snippet, primary_source.credibility_score,
                0, primary_source.evidence_level.value, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_claims (
                id, topic_id, source_id, origin_source_id, claim_text,
                claim_type, verification_status, confidence, evidence_text,
                conflict_notes, is_mock, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                claim1.id, claim1.topic_id, claim1.source_id, claim1.origin_source_id, claim1.claim_text,
                claim1.claim_type.value, claim1.verification_status.value, claim1.confidence,
                claim1.evidence_text, claim1.conflict_notes, 0, now, now,
            ),
        )

    # Simulate broken/plain 3-tuple return from ScriptQualityGate without validated_assertions
    def fake_plain_gate(draft, *_args, **_kwargs):
        chk = QualityCheckResult(
            id="chk-stub",
            script_id=draft.id,
            check_name="stub",
            passed=True,
            severity=CheckSeverity.CRITICAL,
            details={},
        )
        return (ScriptStatus.APPROVED, [chk], [])

    with patch.object(ScriptQualityGate, "run_all_checks", side_effect=fake_plain_gate):
        script, _checks = service.generate_script(topic.id)

    assert script.status == ScriptStatus.QUARANTINED
    assert script.assertions == ()
    assert any("missing or incomplete validated assertion" in r.lower() for r in script.quarantine_reasons)
    assert service.get_assertions_for_script(script.id) == []

    with connect(test_db) as db:
        row = db.execute("SELECT status, assertions_json FROM wcx_scripts WHERE id=?", (script.id,)).fetchone()
    assert row["status"] == "quarantined"
    assert json.loads(row["assertions_json"]) == []


def test_missing_validated_assertion_records_quarantines_production_output(test_db):
    """Missing or incomplete validated_assertions on a production script forces QUARANTINED status."""
    service = WealthCodeXService(database_path=test_db)
    topic = TopicCandidate(
        id="top-miss-val",
        title="Cabinet Approves IndiaAI Supercomputing Mission",
        category=TopicCategory.AI_TECH,
        summary="Government approves $1.2 billion budget allocating 10000 GPUs.",
        source_url="https://pib.gov.in/press/indiaai",
        freshness_score=0.95,
        is_mock=False,
    )
    primary_source = ResearchSource(
        id="src-miss-val",
        topic_id=topic.id,
        title="PIB Notice",
        url="https://pib.gov.in/press/indiaai",
        publisher="PIB",
        content_snippet="Cabinet approves $1.2 billion budget allocating 10000 GPUs.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    claim1 = FactualClaim(
        id="clm-miss-val-1",
        topic_id=topic.id,
        source_id=primary_source.id,
        claim_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs",
        origin_source_id=primary_source.id,
        claim_type=ClaimType.FACT,
        verification_status=VerificationStatus.VERIFIED,
        confidence=0.98,
        evidence_text="Cabinet approves $1.2 billion budget allocating 10000 GPUs.",
        is_mock=False,
    )
    now = datetime.now(UTC).isoformat()
    with connect(test_db) as db:
        db.execute(
            """INSERT INTO wcx_topics (
                id, title, summary, category, source_url, published_at,
                discovered_at, relevance_score, freshness_score, dedup_hash,
                is_mock, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                topic.id, topic.title, topic.summary, topic.category.value,
                topic.source_url, topic.published_at, topic.discovered_at,
                topic.relevance_score, topic.freshness_score, topic.dedup_hash,
                0, topic.status.value, now, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_sources (
                id, topic_id, title, url, publisher, published_at,
                retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                primary_source.id, primary_source.topic_id, primary_source.title,
                primary_source.url, primary_source.publisher, now,
                now, primary_source.content_snippet, primary_source.credibility_score,
                0, primary_source.evidence_level.value, now,
            ),
        )
        db.execute(
            """INSERT INTO wcx_claims (
                id, topic_id, source_id, origin_source_id, claim_text,
                claim_type, verification_status, confidence, evidence_text,
                conflict_notes, is_mock, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                claim1.id, claim1.topic_id, claim1.source_id, claim1.origin_source_id, claim1.claim_text,
                claim1.claim_type.value, claim1.verification_status.value, claim1.confidence,
                claim1.evidence_text, claim1.conflict_notes, 0, now, now,
            ),
        )

    # QualityGateSummary returning partial validated_assertions (1 of 5) despite claiming APPROVED
    def fake_partial_gate(draft, *_args, **_kwargs):
        partial_ast = ScriptAssertion(
            id="ast-partial-only",
            script_id=draft.id,
            section="hook",
            assertion_text="Partial hook",
            assertion_type=AssertionType.PRESENTATION,
            verification_status=VerificationStatus.VERIFIED,
            review_status=AssertionReviewStatus.APPROVED,
        )
        return QualityGateSummary(ScriptStatus.APPROVED, [], [], (partial_ast,))

    with patch.object(ScriptQualityGate, "run_all_checks", side_effect=fake_partial_gate):
        script, _checks = service.generate_script(topic.id)

    assert script.status == ScriptStatus.QUARANTINED
    assert len(script.assertions) == 1
    assert script.assertions[0].id == "ast-partial-only"
    assert len(service.get_assertions_for_script(script.id)) == 1
    with connect(test_db) as db:
        row = db.execute("SELECT status, assertions_json FROM wcx_scripts WHERE id=?", (script.id,)).fetchone()
    assert row["status"] == "quarantined"
    json_list = json.loads(row["assertions_json"])
    assert len(json_list) == 1
    assert json_list[0]["id"] == "ast-partial-only"


def test_mock_generator_no_generic_unsupported_industry_claims(test_db):
    """Mock and Ollama generators emit NEEDS_REVIEW drafts with zero generic industry claims or disguised premises."""
    service = WealthCodeXService(database_path=test_db)
    research_provider = MockTopicResearchProvider()
    mock_gen = MockScriptGenerationProvider()

    banned_phrases = (
        "micro-transactions",
        "market dynamic",
        "financial landscape",
        "tezi se shift",
        "naya rulebook",
        "ecosystem development",
        "sustainable growth impossible",
        "market analysts aur digital creators",
    )

    for cat in (TopicCategory.GAMING, TopicCategory.AI_TECH, TopicCategory.BUSINESS):
        topics = service.discover_topics(provider=research_provider, category=cat)
        for t in topics:
            sources, claims = service.research_topic(t.id, provider=research_provider)
            draft = mock_gen.generate(t, sources, claims)
            lowered = draft.full_text.lower()
            for phrase in banned_phrases:
                assert phrase not in lowered, f"Banned generic phrase {phrase!r} found in {t.id}"

            assert len(draft.assertions) == 5
            for a in draft.assertions:
                assert a.review_status == AssertionReviewStatus.NEEDS_REVIEW
                assert a.verification_status == VerificationStatus.UNVERIFIED
                if a.assertion_type == AssertionType.ANALYSIS:
                    assert not ClaimVerificationEngine.has_factual_premise(a.assertion_text)
                if a.assertion_type == AssertionType.FACTUAL or ClaimVerificationEngine.has_factual_premise(a.assertion_text):
                    assert len(a.claim_ids) >= 1
                    assert len(a.evidence_passages) >= 1

    # Single verified claim case: core_insight must not invent generic unsupported claims or downgrade facts to ANALYSIS
    single_topic = TopicCandidate(
        id="top-single-hyg",
        title="RBI Announces Policy Rate Decision",
        category=TopicCategory.BUSINESS,
        summary="RBI kept repo rate unchanged.",
        source_url="https://rbi.org.in/1",
        is_mock=False,
    )
    single_src = ResearchSource(
        id="src-single-hyg",
        topic_id=single_topic.id,
        title="RBI Bulletin",
        url="https://rbi.org.in/1",
        publisher="RBI",
        content_snippet="Reserve Bank kept policy repo rate unchanged at 6.5% today.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )
    single_claim = FactualClaim(
        id="clm-single-hyg",
        topic_id=single_topic.id,
        source_id=single_src.id,
        claim_text="Reserve Bank kept policy repo rate unchanged at 6.5%",
        verification_status=VerificationStatus.VERIFIED,
        evidence_text="Reserve Bank kept policy repo rate unchanged at 6.5% today.",
    )
    single_draft = mock_gen.generate(single_topic, [single_src], [single_claim])
    for phrase in banned_phrases:
        assert phrase not in single_draft.full_text.lower()
    for a in single_draft.assertions:
        assert a.review_status == AssertionReviewStatus.NEEDS_REVIEW
        assert a.verification_status == VerificationStatus.UNVERIFIED
        if a.assertion_type == AssertionType.ANALYSIS:
            assert not ClaimVerificationEngine.has_factual_premise(a.assertion_text)

    # Verify Ollama provider does not mask LLM-hallucinated factual premise in core_insight as ANALYSIS
    llm_json = {
        "hook": "Namaste! Aaj hum verified banking facts dekhenge.",
        "setup": "Reserve Bank kept policy repo rate unchanged at 6.5%.",
        "core_insight": "Google acquired DuckDuckGo for $5 billion in secret talks.",
        "takeaway": "Source verify karna zaroori hai.",
        "call_to_action": "Main hoon Aarohi, aapki AI presenter. Follow karein!",
    }
    fake_resp_bytes = json.dumps({"message": {"content": json.dumps(llm_json)}}).encode("utf-8")

    class FakeHttpResponse(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    ollama_gen = OllamaScriptGenerationProvider()
    with patch("urllib.request.urlopen", return_value=FakeHttpResponse(fake_resp_bytes)):
        ollama_draft = ollama_gen.generate(single_topic, [single_src], [single_claim])

    core_ast = next(a for a in ollama_draft.assertions if a.section == "core_insight")
    assert core_ast.assertion_type == AssertionType.FACTUAL
    assert core_ast.review_status == AssertionReviewStatus.NEEDS_REVIEW
    assert core_ast.verification_status == VerificationStatus.UNVERIFIED
    status, _checks, _reasons = ScriptQualityGate.run_all_checks(
        ollama_draft, sources=[single_src], verified_claims=[single_claim]
    )
    assert status == ScriptStatus.QUARANTINED
