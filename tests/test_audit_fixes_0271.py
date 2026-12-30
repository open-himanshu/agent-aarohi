"""Adversarial regression tests for STEP 02.7.1 — High-Priority Phase 2 Audit Fixes (WCX-01..WCX-04)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from aarohi.cli import main
from aarohi.database import initialise
from aarohi.skills.wealthcodex.article_retriever import ArticleRetrievalResult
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
    TopicStatus,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.script_generator import (
    MockScriptGenerationProvider,
    estimate_duration_seconds,
)
from aarohi.skills.wealthcodex.service import WealthCodeXService
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine


@pytest.fixture
def wcx_test_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "audit_0271.db"
    initialise(db_path)
    return db_path


def _make_five_section_script(
    *,
    topic_id: str = "top-0271",
    hook: str = "Namaste! Aaj hum AI supercomputing mission ke official figures dekhenge.",
    setup: str = "Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
    core_insight: str = "Yeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.",
    takeaway: str = "Verified government policies se local startups ko sahara milta hai.",
    cta: str = "Main hoon Aarohi, aapki AI presenter. Verified updates ke liye WealthCodeX ko follow karein!",
    setup_assertion_override: ScriptAssertion | None = None,
    core_assertion_override: ScriptAssertion | None = None,
    takeaway_assertion_override: ScriptAssertion | None = None,
    full_text_override: str | None = None,
    omit_sections: tuple[str, ...] = (),
    extra_assertions: tuple[ScriptAssertion, ...] = (),
    claim_mappings: tuple[str, ...] | None = None,
) -> HinglishScript:
    script_id = f"scr-{uuid4().hex[:12]}"
    sections = {
        "hook": hook,
        "setup": setup,
        "core_insight": core_insight,
        "takeaway": takeaway,
        "call_to_action": cta,
    }
    defaults = {
        "hook": ScriptAssertion(
            id=f"ast-{uuid4().hex[:8]}",
            script_id=script_id,
            section="hook",
            assertion_text=hook,
            assertion_type=AssertionType.PRESENTATION,
        ),
        "setup": setup_assertion_override
        or ScriptAssertion(
            id=f"ast-{uuid4().hex[:8]}",
            script_id=script_id,
            section="setup",
            assertion_text=setup,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=("clm-valid",),
            source_ids=("src-pib",),
            evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster.",),
        ),
        "core_insight": core_assertion_override
        or ScriptAssertion(
            id=f"ast-{uuid4().hex[:8]}",
            script_id=script_id,
            section="core_insight",
            assertion_text=core_insight,
            assertion_type=AssertionType.ANALYSIS,
        ),
        "takeaway": takeaway_assertion_override
        or ScriptAssertion(
            id=f"ast-{uuid4().hex[:8]}",
            script_id=script_id,
            section="takeaway",
            assertion_text=takeaway,
            assertion_type=AssertionType.OPINION,
        ),
        "call_to_action": ScriptAssertion(
            id=f"ast-{uuid4().hex[:8]}",
            script_id=script_id,
            section="call_to_action",
            assertion_text=cta,
            assertion_type=AssertionType.PRESENTATION,
        ),
    }

    assertions_list = [
        ScriptAssertion(
            id=a.id,
            script_id=script_id,
            section=a.section,
            assertion_text=a.assertion_text,
            assertion_type=a.assertion_type,
            claim_ids=a.claim_ids,
            source_ids=a.source_ids,
            evidence_passages=a.evidence_passages,
            verification_status=a.verification_status,
            review_status=a.review_status,
            unsupported_reasons=a.unsupported_reasons,
        )
        for sec, a in defaults.items()
        if sec not in omit_sections
    ]
    for ex in extra_assertions:
        assertions_list.append(
            ScriptAssertion(
                id=ex.id,
                script_id=script_id,
                section=ex.section,
                assertion_text=ex.assertion_text,
                assertion_type=ex.assertion_type,
                claim_ids=ex.claim_ids,
                source_ids=ex.source_ids,
                evidence_passages=ex.evidence_passages,
            )
        )

    assertions = tuple(assertions_list)
    computed_mappings = (
        claim_mappings
        if claim_mappings is not None
        else tuple(sorted({cid for a in assertions for cid in a.claim_ids if cid}))
    )

    full_text = (
        full_text_override
        if full_text_override is not None
        else f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{cta}"
    )
    # Pad takeaway cleanly ONLY if duration needs to stay safely in [40s, 65s] for ScriptQualityGate tests
    words = len(full_text.split())
    return HinglishScript(
        id=script_id,
        topic_id=topic_id,
        version=1,
        hook=sections["hook"],
        setup=sections["setup"],
        core_insight=sections["core_insight"],
        takeaway=sections["takeaway"],
        call_to_action=sections["call_to_action"],
        full_text=full_text,
        word_count=words,
        estimated_duration_sec=50.0,
        status=ScriptStatus.DRAFT,
        is_mock=False,
        claim_mappings=computed_mappings,
        assertions=assertions,
    )


def _valid_primary_source(topic_id: str = "top-0271") -> ResearchSource:
    return ResearchSource(
        id="src-pib",
        topic_id=topic_id,
        title="PIB Cabinet Approval Notice",
        url="https://pib.gov.in/press/ai-cluster",
        publisher="Press Information Bureau",
        content_snippet="Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=False,
    )


def _valid_primary_claim(topic_id: str = "top-0271") -> FactualClaim:
    return FactualClaim(
        id="clm-valid",
        topic_id=topic_id,
        source_id="src-pib",
        origin_source_id="src-pib",
        claim_text="Union Cabinet approved $1.2 billion allocation for AI compute cluster",
        claim_type=ClaimType.STATISTIC,
        verification_status=VerificationStatus.VERIFIED,
        evidence_text='Verified via primary authoritative source (Press Information Bureau): "Union Cabinet approved $1.2 billion allocation for AI compute cluster across India."',
        is_mock=False,
    )


# =============================================================================
# WCX-01 — Source Independence Verification Bypass Tests
# =============================================================================


class TestWCX01SourceIndependence:
    def test_verify_claim_rejects_same_domain_subdomain_corroboration(self):
        origin = ResearchSource(
            id="src-orig",
            topic_id="top-subdom",
            title="Cloud Report",
            url="https://news.megacorpmedia.org/cloud-1",
            publisher="Mega News",
            content_snippet="Domestic cloud spending hit $9.4 billion in Q2 2026.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        subdomain_sib = ResearchSource(
            id="src-sib",
            topic_id="top-subdom",
            title="Markets Desk",
            url="https://markets.megacorpmedia.org/cloud-2",
            publisher="Mega Markets Desk",
            content_snippet="Audits show domestic cloud spending hit $9.4 billion in Q2 2026.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        claim = FactualClaim(
            id="clm-subdom",
            topic_id="top-subdom",
            claim_text="Domestic cloud spending hit $9.4 billion in Q2 2026",
            origin_source_id=origin.id,
            claim_type=ClaimType.STATISTIC,
        )

        verified = ClaimVerificationEngine.verify_claim(claim, [origin, subdomain_sib])
        assert verified.verification_status == VerificationStatus.PARTIALLY_VERIFIED
        assert "independence not established" in verified.evidence_text.lower()

    def test_verify_claim_rejects_same_publisher_different_domains(self):
        origin = ResearchSource(
            id="src-p1",
            topic_id="top-pub",
            title="Original",
            url="https://wire-alpha.example.org/story",
            publisher="The Economic Dispatch",
            content_snippet="Electric bus fleet grew by 40% across tier-1 cities.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        same_pub = ResearchSource(
            id="src-p2",
            topic_id="top-pub",
            title="Syndicated",
            url="https://portal-beta.example.net/story",
            publisher="Economic Dispatch!",
            content_snippet="Transit records show electric bus fleet grew by 40% across tier-1 cities.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        claim = FactualClaim(
            id="clm-pub",
            topic_id="top-pub",
            claim_text="Electric bus fleet grew by 40% across tier-1 cities",
            origin_source_id=origin.id,
            claim_type=ClaimType.STATISTIC,
        )

        verified = ClaimVerificationEngine.verify_claim(claim, [origin, same_pub])
        assert verified.verification_status == VerificationStatus.PARTIALLY_VERIFIED

    def test_verify_claim_rejects_untracked_provenance_on_same_domain_or_publisher(self):
        s1 = ResearchSource(
            id="src-u1",
            topic_id="top-u",
            title="Wire A",
            url="https://tech.samemedia.org/a",
            publisher="Tech Division",
            content_snippet="Battery manufacturing capacity expanded by 15 gigawatts in 2026.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        s2_same_dom = ResearchSource(
            id="src-u2",
            topic_id="top-u",
            title="Wire B",
            url="https://finance.samemedia.org/b",
            publisher="Finance Division",
            content_snippet="Sector reports confirm battery manufacturing capacity expanded by 15 gigawatts in 2026.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        s3_indep = ResearchSource(
            id="src-u3",
            topic_id="top-u",
            title="Independent Daily",
            url="https://independentenergy.example.net/c",
            publisher="Independent Energy Review",
            content_snippet="Audited filings show battery manufacturing capacity expanded by 15 gigawatts in 2026.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        claim = FactualClaim(
            id="clm-u",
            topic_id="top-u",
            claim_text="Battery manufacturing capacity expanded by 15 gigawatts in 2026",
            origin_source_id="discovery_provenance_untracked_top-u",
            claim_type=ClaimType.STATISTIC,
        )

        v_same = ClaimVerificationEngine.verify_claim(claim, [s1, s2_same_dom])
        assert v_same.verification_status == VerificationStatus.PARTIALLY_VERIFIED
        assert "[UNVERIFIED PROVENANCE]" in v_same.evidence_text

        v_indep = ClaimVerificationEngine.verify_claim(claim, [s1, s3_indep])
        assert v_indep.verification_status == VerificationStatus.VERIFIED

    def test_verify_claim_rejects_missing_or_invalid_origin_identity_and_bad_metadata(self):
        corr = ResearchSource(
            id="src-corr",
            topic_id="top-inv",
            title="Corroborator",
            url="https://bloomberg.example.net/a",
            publisher="Bloomberg Desk",
            content_snippet="Solar capacity crossed 100 gigawatts nationally.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        origin_ok = ResearchSource(
            id="src-orig-ok",
            topic_id="top-inv",
            title="Origin",
            url="https://reuters.example.org/b",
            publisher="Reuters Wire",
            content_snippet="Different unrelated sentence.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        bad_url_corr = ResearchSource(
            id="src-bad-url",
            topic_id="top-inv",
            title="Bad URL",
            url="javascript:alert(1)",
            publisher="Other Desk",
            content_snippet="Solar capacity crossed 100 gigawatts nationally.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )

        # Missing origin source record in supplied sources
        c_missing = FactualClaim(
            id="c-miss",
            topic_id="top-inv",
            claim_text="Solar capacity crossed 100 gigawatts nationally",
            origin_source_id="src-nonexistent",
        )
        assert (
            ClaimVerificationEngine.verify_claim(c_missing, [corr]).verification_status
            == VerificationStatus.PARTIALLY_VERIFIED
        )

        # Empty string origin identity
        c_empty = FactualClaim(
            id="c-empty",
            topic_id="top-inv",
            claim_text="Solar capacity crossed 100 gigawatts nationally",
            origin_source_id="   ",
        )
        assert (
            ClaimVerificationEngine.verify_claim(c_empty, [corr]).verification_status
            == VerificationStatus.PARTIALLY_VERIFIED
        )

        # Malformed corroborator URL
        c_bad_url = FactualClaim(
            id="c-badurl",
            topic_id="top-inv",
            claim_text="Solar capacity crossed 100 gigawatts nationally",
            origin_source_id=origin_ok.id,
        )
        assert (
            ClaimVerificationEngine.verify_claim(c_bad_url, [origin_ok, bad_url_corr]).verification_status
            == VerificationStatus.PARTIALLY_VERIFIED
        )

    def test_unrelated_primary_claim_cannot_validate_script_mapping_uncorroborated_claim(self):
        """Even if verified_claims contains a valid primary claim, a script mapping an
        uncorroborated (or same-domain/null-origin) VERIFIED claim MUST fail ScriptQualityGate."""
        primary_src = _valid_primary_source("top-mix")
        same_dom_orig = ResearchSource(
            id="src-sd-orig",
            topic_id="top-mix",
            title="Wire 1",
            url="https://news.outletx.org/1",
            publisher="Outlet X",
            content_snippet="Startup revenue touched $450 million across enterprise clients.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        same_dom_corr = ResearchSource(
            id="src-sd-corr",
            topic_id="top-mix",
            title="Wire 2",
            url="https://blog.outletx.org/2",
            publisher="Outlet X Markets",
            content_snippet="Startup revenue touched $450 million across enterprise clients.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )

        valid_primary_claim = _valid_primary_claim("top-mix")
        uncorr_claim = FactualClaim(
            id="clm-uncorr",
            topic_id="top-mix",
            source_id=same_dom_corr.id,
            origin_source_id=same_dom_orig.id,  # Same registrable domain outletx.org!
            claim_text="Startup revenue touched $450 million across enterprise clients",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Startup revenue touched $450 million across enterprise clients.",
            is_mock=False,
        )

        ast_core = ScriptAssertion(
            id="ast-core-uncorr",
            script_id="placeholder",
            section="core_insight",
            assertion_text="Enterprise records show startup revenue touched $450 million across enterprise clients.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(uncorr_claim.id,),
            source_ids=(same_dom_corr.id,),
            evidence_passages=("Startup revenue touched $450 million across enterprise clients.",),
        )
        script = _make_five_section_script(
            topic_id="top-mix",
            core_insight=ast_core.assertion_text,
            core_assertion_override=ast_core,
        )

        summary = ScriptQualityGate.run_all_checks(
            script,
            sources=[primary_src, same_dom_orig, same_dom_corr],
            verified_claims=[valid_primary_claim, uncorr_claim],
        )
        assert summary.status == ScriptStatus.QUARANTINED
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.details["has_independent_or_primary_verified"] is True
        assert ev_check.details["uncorroborated_mapped_claims"] == [uncorr_claim.id]
        assert ev_check.passed is False
        core_val = next(a for a in summary.validated_assertions if a.section == "core_insight")
        assert core_val.review_status == AssertionReviewStatus.QUARANTINED
        assert core_val.verification_status == VerificationStatus.HUMAN_REVIEW_REQUIRED


# =============================================================================
# WCX-02 — Negation Contradiction Bypass Tests
# =============================================================================


class TestWCX02NegationContradiction:
    @pytest.mark.parametrize(
        "contradicting_setup",
        [
            "Union Cabinet never approved the $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet did not approve $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet didn't approve the $1.2 billion allocation for AI compute cluster.",
            "There was no approval of the $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet denied the $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet rejected the $1.2 billion allocation for AI compute cluster.",
            "Report claiming Union Cabinet approved $1.2 billion allocation for AI compute cluster is false.",
            "Union Cabinet ne $1.2 billion allocation for AI compute cluster approve nahi kiya.",
            "Official release ne $1.2 billion AI compute cluster allocation khabar ko galat aur kharij bataya.",
            "Ministry ne $1.2 billion allocation for AI compute cluster se inkaar kiya.",
        ],
    )
    def test_negation_and_denial_contradictions_are_quarantined(self, contradicting_setup: str):
        src = _valid_primary_source("top-neg")
        claim = _valid_primary_claim("top-neg")

        ast_setup = ScriptAssertion(
            id="ast-neg-setup",
            script_id="placeholder",
            section="setup",
            assertion_text=contradicting_setup,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(claim.id,),
            source_ids=(src.id,),
            evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster.",),
        )
        script = _make_five_section_script(
            topic_id="top-neg",
            setup=contradicting_setup,
            setup_assertion_override=ast_setup,
        )

        is_valid, violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
            script, [claim], sources=[src]
        )
        assert is_valid is False
        assert any("contradict" in v.lower() for v in violations)
        setup_val = next(a for a in validated if a.section == "setup")
        assert setup_val.verification_status == VerificationStatus.CONFLICTING
        assert setup_val.review_status == AssertionReviewStatus.QUARANTINED

        summary = ScriptQualityGate.run_all_checks(script, sources=[src], verified_claims=[claim])
        assert summary.status == ScriptStatus.QUARANTINED

    def test_affirmative_assertion_on_negative_claim_rejected(self):
        src = ResearchSource(
            id="src-pib",
            topic_id="top-neg2",
            title="Company Clarifies",
            url="https://rbi.org.in/clarification",
            publisher="Reserve Bank",
            content_snippet="Bank did not cut the 6.5% policy repo rate in Q4 review.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        neg_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-neg2",
            source_id=src.id,
            origin_source_id=src.id,
            claim_text="Bank did not cut the 6.5% policy repo rate in Q4 review",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Bank did not cut the 6.5% policy repo rate in Q4 review.",
            is_mock=False,
        )
        # Affirmative reversal omits negation
        ast_setup = ScriptAssertion(
            id="ast-aff",
            script_id="placeholder",
            section="setup",
            assertion_text="Bank slashed and cut the 6.5% policy repo rate in Q4 review.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(neg_claim.id,),
            source_ids=(src.id,),
            evidence_passages=("Bank did not cut the 6.5% policy repo rate in Q4 review.",),
        )
        script = _make_five_section_script(
            topic_id="top-neg2",
            setup=ast_setup.assertion_text,
            setup_assertion_override=ast_setup,
        )
        is_valid, _violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
            script, [neg_claim], sources=[src]
        )
        assert is_valid is False
        assert validated[1].verification_status == VerificationStatus.CONFLICTING

    def test_legitimate_paraphrase_and_single_claim_disclaimer_remain_accepted(self):
        src = _valid_primary_source("top-par")
        claim = _valid_primary_claim("top-par")

        # 1. Legitimate Hinglish paraphrase with single-claim MockScriptGenerationProvider disclaimer
        single_gen_script = MockScriptGenerationProvider().generate(
            TopicCandidate(
                id="top-par",
                title="AI Compute Mission",
                summary="Summary",
                category=TopicCategory.AI_TECH,
                is_mock=False,
            ),
            [src],
            [claim],
        )
        # Replace generated ID with matching non-mock claim + source check
        is_valid, violations, _val = ClaimVerificationEngine.validate_assertion_grounding(
            single_gen_script, [claim], sources=[src]
        )
        assert is_valid is True, f"Unexpected violations: {violations}"

        # 2. Symmetric negative paraphrase ("did not" <-> "nahi")
        neg_src = ResearchSource(
            id="src-rbi",
            topic_id="top-neg-sym",
            title="RBI Policy",
            url="https://rbi.org.in/policy",
            publisher="Reserve Bank of India",
            content_snippet="Reserve Bank did not hike the 6.5% repo rate during policy meeting.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        neg_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-neg-sym",
            source_id=neg_src.id,
            origin_source_id=neg_src.id,
            claim_text="Reserve Bank did not hike the 6.5% repo rate during policy meeting",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Reserve Bank did not hike the 6.5% repo rate during policy meeting.",
            is_mock=False,
        )
        ast_sym = ScriptAssertion(
            id="ast-sym",
            script_id="placeholder",
            section="setup",
            assertion_text="Reserve Bank ne policy meeting mein 6.5% repo rate hike nahi kiya.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(neg_claim.id,),
            source_ids=(neg_src.id,),
            evidence_passages=("Reserve Bank did not hike the 6.5% repo rate during policy meeting.",),
        )
        sym_script = _make_five_section_script(
            topic_id="top-neg-sym",
            setup=ast_sym.assertion_text,
            setup_assertion_override=ast_sym,
        )
        ok_sym, viol_sym, _ = ClaimVerificationEngine.validate_assertion_grounding(
            sym_script, [neg_claim], sources=[neg_src]
        )
        assert ok_sym is True, f"Symmetric negative paraphrase failed: {viol_sym}"


# =============================================================================
# WCX-03 — Missing Assertion Coverage & Script-Text Reconciliation Tests
# =============================================================================


class TestWCX03CoverageAndReconciliation:
    def test_missing_section_assertion_is_quarantined(self):
        """Production script omitting assertions for any section (e.g. core_insight) fails closed."""
        src = _valid_primary_source("top-cov")
        claim = _valid_primary_claim("top-cov")

        script = _make_five_section_script(
            topic_id="top-cov",
            core_insight="Fabricated unverified merger between TechA and TechB announced yesterday.",
            omit_sections=("core_insight",),
        )
        summary = ScriptQualityGate.run_all_checks(script, sources=[src], verified_claims=[claim])
        assert summary.status == ScriptStatus.QUARANTINED
        assert any("omit required section 'core_insight'" in r for r in summary.quarantine_reasons)

    def test_section_assertion_text_mismatch_is_quarantined(self):
        """Benign assertion text cannot cover a section whose spoken text contains ungrounded text."""
        src = _valid_primary_source("top-mis")
        claim = _valid_primary_claim("top-mis")

        ast_benign = ScriptAssertion(
            id="ast-ben",
            script_id="placeholder",
            section="core_insight",
            assertion_text="Verified policies help local innovation ecosystems grow steadily.",
            assertion_type=AssertionType.ANALYSIS,
        )
        script = _make_five_section_script(
            topic_id="top-mis",
            core_insight="Google acquired Perplexity in a secret weekend buyout deal.",
            core_assertion_override=ast_benign,
        )
        summary = ScriptQualityGate.run_all_checks(script, sources=[src], verified_claims=[claim])
        assert summary.status == ScriptStatus.QUARANTINED
        assert any("does not reconcile with script section text" in r for r in summary.quarantine_reasons)

    def test_extra_unvalidated_text_in_full_text_is_quarantined(self):
        """Extra narrative injected into full_text beyond validated sections is blocked."""
        src = _valid_primary_source("top-ft")
        claim = _valid_primary_claim("top-ft")
        base = _make_five_section_script(topic_id="top-ft")
        tampered_full = f"{base.full_text}\n\nApple bought Disney outright in secret talks yesterday."
        tampered = _make_five_section_script(
            topic_id="top-ft",
            full_text_override=tampered_full,
        )

        summary = ScriptQualityGate.run_all_checks(tampered, sources=[src], verified_claims=[claim])
        assert summary.status == ScriptStatus.QUARANTINED
        assert any("full_text does not reconcile" in r for r in summary.quarantine_reasons)

    def test_valid_and_invalid_mixed_assertion_types_end_to_end_through_custom_generator(self, wcx_test_db: Path):
        """Valid complete 5-section script with OPINION/SPECULATION/ANALYSIS passes;
        sneaking a factual premise into OPINION quarantines through service.generate_script."""
        service = WealthCodeXService(wcx_test_db)
        src = _valid_primary_source("top-mix-gen")
        claim = _valid_primary_claim("top-mix-gen")
        topic = TopicCandidate(
            id="top-mix-gen",
            title="AI Cluster Approval",
            summary="Cabinet AI mission",
            category=TopicCategory.AI_TECH,
            source_url=src.url,
            is_mock=False,
        )

        # Persist topic, source, claim directly to simulate researched production topic
        now = "2026-11-25T10:00:00Z"
        with sqlite3.connect(wcx_test_db) as conn:
            conn.execute(
                """INSERT INTO wcx_topics (id, title, summary, category, source_url, published_at, discovered_at, relevance_score, freshness_score, dedup_hash, is_mock, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (topic.id, topic.title, topic.summary, topic.category.value, topic.source_url, now, now, 0.9, 0.9, topic.dedup_hash, 0, TopicStatus.RESEARCHED.value, now, now),
            )
            conn.execute(
                """INSERT INTO wcx_sources (id, topic_id, title, url, publisher, published_at, retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (src.id, topic.id, src.title, src.url, src.publisher, now, now, src.content_snippet, 0.95, 0, EvidenceLevel.PRIMARY_SOURCE.value, now),
            )
            conn.execute(
                """INSERT INTO wcx_claims (id, topic_id, source_id, origin_source_id, claim_text, claim_type, verification_status, confidence, evidence_text, conflict_notes, is_mock, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (claim.id, topic.id, src.id, src.id, claim.claim_text, ClaimType.STATISTIC.value, VerificationStatus.VERIFIED.value, 0.95, claim.evidence_text, "", 0, now, now),
            )

        class _MixedValidGenerator:
            def generate(self, topic_arg, sources_arg, claims_arg) -> HinglishScript:
                hook = "Namaste! Aaj hum national AI mission par official cabinet nirnay samajhne ja rahe hain."
                setup = "Union Cabinet approved $1.2 billion allocation for AI compute cluster across India."
                core = "Shayad future mein yeh compute capacity aur startups ke liye kaafi helpful lagta hai."
                takeaway = "Mere vichar se yeh ek strong long-term digital policy kadam ho sakta hai."
                cta = "Main hoon Aarohi, aapki AI presenter. Verified updates ke liye WealthCodeX ko follow karein!"
                full = f"{hook}\n\n{setup}\n\n{core}\n\n{takeaway}\n\n{cta}"
                sid = f"scr-{uuid4().hex[:10]}"
                asts = (
                    ScriptAssertion(id="a1", script_id=sid, section="hook", assertion_text=hook, assertion_type=AssertionType.PRESENTATION),
                    ScriptAssertion(
                        id="a2",
                        script_id=sid,
                        section="setup",
                        assertion_text=setup,
                        assertion_type=AssertionType.FACTUAL,
                        claim_ids=(claim.id,),
                        source_ids=(src.id,),
                        evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",),
                    ),
                    ScriptAssertion(id="a3", script_id=sid, section="core_insight", assertion_text=core, assertion_type=AssertionType.SPECULATION),
                    ScriptAssertion(id="a4", script_id=sid, section="takeaway", assertion_text=takeaway, assertion_type=AssertionType.OPINION),
                    ScriptAssertion(id="a5", script_id=sid, section="call_to_action", assertion_text=cta, assertion_type=AssertionType.PRESENTATION),
                )
                return HinglishScript(
                    id=sid,
                    topic_id=topic_arg.id,
                    version=1,
                    hook=hook,
                    setup=setup,
                    core_insight=core,
                    takeaway=takeaway,
                    call_to_action=cta,
                    full_text=full,
                    word_count=len(full.split()),
                    estimated_duration_sec=max(48.0, estimate_duration_seconds(full)),
                    status=ScriptStatus.DRAFT,
                    is_mock=False,
                    claim_mappings=(claim.id,),
                    assertions=asts,
                )

        # Pad words slightly if needed -> test both ScriptQualityGate and service.generate_script end-to-end
        valid_script = _MixedValidGenerator().generate(topic, [src], [claim])
        assert ScriptQualityGate.run_all_checks(valid_script, [src], [claim]).status == ScriptStatus.APPROVED
        svc_valid, _ = service.generate_script(topic.id, generator=_MixedValidGenerator())
        assert svc_valid.status == ScriptStatus.APPROVED

        # Now sneak an ungrounded factual premise into takeaway OPINION assertion via a custom generator
        topic_bad = TopicCandidate(
            id="top-mix-bad",
            title="AI Compute Cluster Budget Breakdown",
            summary="Cabinet approves budget",
            category=TopicCategory.AI_TECH,
            source_url=src.url,
            is_mock=False,
        )
        src_bad = _valid_primary_source("top-mix-bad")
        claim_bad = FactualClaim(
            id="clm-valid-bad",
            topic_id="top-mix-bad",
            source_id="src-pib-bad",
            origin_source_id="src-pib-bad",
            claim_text=claim.claim_text,
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text=claim.evidence_text,
            is_mock=False,
        )
        with sqlite3.connect(wcx_test_db) as conn:
            conn.execute(
                """INSERT INTO wcx_topics (id, title, summary, category, source_url, published_at, discovered_at, relevance_score, freshness_score, dedup_hash, is_mock, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (topic_bad.id, topic_bad.title, topic_bad.summary, topic_bad.category.value, topic_bad.source_url, now, now, 0.9, 0.9, topic_bad.dedup_hash, 0, TopicStatus.RESEARCHED.value, now, now),
            )
            conn.execute(
                """INSERT INTO wcx_sources (id, topic_id, title, url, publisher, published_at, retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("src-pib-bad", topic_bad.id, src_bad.title, src_bad.url, src_bad.publisher, now, now, src_bad.content_snippet, 0.95, 0, EvidenceLevel.PRIMARY_SOURCE.value, now),
            )
            conn.execute(
                """INSERT INTO wcx_claims (id, topic_id, source_id, origin_source_id, claim_text, claim_type, verification_status, confidence, evidence_text, conflict_notes, is_mock, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (claim_bad.id, topic_bad.id, "src-pib-bad", "src-pib-bad", claim_bad.claim_text, ClaimType.STATISTIC.value, VerificationStatus.VERIFIED.value, 0.95, claim_bad.evidence_text, "", 0, now, now),
            )

        class _SneakyOpinionGenerator:
            def generate(self, topic_arg, sources_arg, claims_arg) -> HinglishScript:
                bad_takeaway = "Amazon acquired three Bengaluru chipmakers yesterday."
                bad_full = f"{valid_script.hook}\n\n{valid_script.setup}\n\n{valid_script.core_insight}\n\n{bad_takeaway}\n\n{valid_script.call_to_action}"
                sid = f"scr-{uuid4().hex[:10]}"
                asts = tuple(
                    ScriptAssertion(
                        id=f"bad-{a.id}",
                        script_id=sid,
                        section=a.section,
                        assertion_text=bad_takeaway if a.section == "takeaway" else a.assertion_text,
                        assertion_type=a.assertion_type,
                        claim_ids=(claim_bad.id,) if a.claim_ids else (),
                        source_ids=("src-pib-bad",) if a.source_ids else (),
                        evidence_passages=a.evidence_passages,
                    )
                    for a in valid_script.assertions
                )
                return HinglishScript(
                    id=sid,
                    topic_id=topic_arg.id,
                    version=1,
                    hook=valid_script.hook,
                    setup=valid_script.setup,
                    core_insight=valid_script.core_insight,
                    takeaway=bad_takeaway,
                    call_to_action=valid_script.call_to_action,
                    full_text=bad_full,
                    word_count=len(bad_full.split()),
                    estimated_duration_sec=50.0,
                    status=ScriptStatus.DRAFT,
                    is_mock=False,
                    claim_mappings=(claim_bad.id,),
                    assertions=asts,
                )

        svc_bad, _ = service.generate_script(topic_bad.id, generator=_SneakyOpinionGenerator())
        assert svc_bad.status == ScriptStatus.QUARANTINED
        assert any("ungrounded factual premise" in r.lower() for r in svc_bad.quarantine_reasons)


# =============================================================================
# WCX-04 — Duplicate Source URLs & Repeated Daily Pipeline DB Idempotency Tests
# =============================================================================


class TestWCX04DatabaseAndDailyIdempotency:
    def test_research_topic_handles_duplicate_source_urls_within_and_across_runs(self, wcx_test_db: Path):
        class _DuplicateURLProvider:
            name = "dup_url_provider"
            is_live = True

            def __init__(self):
                self.call_count = 0

            def discover_topics(self, category: TopicCategory, limit: int = 10) -> list[TopicCandidate]:
                return [
                    TopicCandidate(
                        id="top-dup-url",
                        title="SEBI Announces T+0 Instant Settlement Guidelines",
                        summary="SEBI launches instant settlement framework across major equities.",
                        category=category,
                        source_url="https://sebi.gov.in/press/t0-settlement",
                        is_mock=False,
                    )
                ]

            def fetch_sources(self, topic: TopicCandidate, limit: int = 5) -> list[ResearchSource]:
                self.call_count += 1
                dup_url = "https://sebi.gov.in/press/t0-settlement"
                if self.call_count == 1:
                    # Two entries with the exact same URL in the same batch!
                    return [
                        ResearchSource(
                            id=f"src-a-{uuid4().hex[:6]}",
                            topic_id=topic.id,
                            title="SEBI RSS",
                            url=dup_url,
                            publisher="SEBI",
                            content_snippet="SEBI announces T+0 instant settlement guidelines.",
                            evidence_level=EvidenceLevel.RSS_SNIPPET,
                            is_mock=False,
                        ),
                        ResearchSource(
                            id=f"src-b-{uuid4().hex[:6]}",
                            topic_id=topic.id,
                            title="SEBI Official Duplicate",
                            url=dup_url,
                            publisher="SEBI",
                            content_snippet="SEBI announces T+0 instant settlement guidelines for top equities.",
                            evidence_level=EvidenceLevel.RSS_SNIPPET,
                            is_mock=False,
                        ),
                    ]
                # Second call returns the same URL AGAIN with new random UUIDs and another independent source
                return [
                    ResearchSource(
                        id=f"src-c-{uuid4().hex[:6]}",
                        topic_id=topic.id,
                        title="SEBI Official",
                        url=dup_url,
                        publisher="SEBI",
                        content_snippet="SEBI announces T+0 instant settlement guidelines for top 25 stocks.",
                        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
                        is_mock=False,
                    ),
                    ResearchSource(
                        id=f"src-d-{uuid4().hex[:6]}",
                        topic_id=topic.id,
                        title="Market Analysis",
                        url="https://finwire.example.net/sebi-t0",
                        publisher="Financial Wire",
                        content_snippet="SEBI announces T+0 instant settlement guidelines for top 25 stocks.",
                        evidence_level=EvidenceLevel.ARTICLE,
                        is_mock=False,
                    ),
                ]

        class _PrimaryStubRetriever:
            def is_primary_source(self, url: str) -> bool:
                return "sebi.gov.in" in url

            def retrieve(self, url: str, publisher: str | None = None) -> ArticleRetrievalResult:
                return ArticleRetrievalResult(
                    status="success",
                    url=url,
                    content="SEBI announces T+0 instant settlement guidelines for top 25 stocks effective Q1.",
                    evidence_level=EvidenceLevel.PRIMARY_SOURCE,
                )

        provider = _DuplicateURLProvider()
        service = WealthCodeXService(wcx_test_db, article_retriever=_PrimaryStubRetriever())
        topics = service.discover_topics(provider=provider, category=TopicCategory.BUSINESS)
        topic = topics[0]

        # Run 1 + Run 2 + Run 3 with duplicate (topic_id, url) rows must never fail FK or UNIQUE
        sources_1, claims_1 = service.research_topic(topic.id, provider=provider)
        sources_2, claims_2 = service.research_topic(topic.id, provider=provider)
        sources_3, claims_3 = service.research_topic(topic.id, provider=provider)

        assert len(sources_1) == 1
        assert len(sources_2) == 2
        assert len(sources_3) == 2
        persisted_ids = {s.id for s in service.get_sources_for_topic(topic.id)}
        assert len(persisted_ids) == 2
        for c in claims_1 + claims_2 + claims_3:
            if c.source_id is not None:
                assert c.source_id in persisted_ids

        # Generate script multiple times on same topic must increment version instead of UNIQUE failure
        s_v1, _ = service.generate_script(topic.id)
        s_v2, _ = service.generate_script(topic.id)
        assert s_v1.version == 1
        assert s_v2.version == 2

        with sqlite3.connect(wcx_test_db) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def test_repeated_daily_pipeline_runs_and_dry_run_semantics(self, tmp_path: Path, monkeypatch, capsys):
        db_path = tmp_path / "storage" / "aarohi.db"
        monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
        initialise(db_path)

        service = WealthCodeXService(db_path)

        # Single-category repeated runs: 2 gaming topics -> 3rd & 4th must stay idempotent without crashing
        r1 = service.run_daily_pipeline(category=TopicCategory.GAMING, dry_run=True)
        r2 = service.run_daily_pipeline(category=TopicCategory.GAMING, dry_run=True)
        r3 = service.run_daily_pipeline(category=TopicCategory.GAMING, dry_run=True)
        assert r1["selected_topic"]["id"] != r2["selected_topic"]["id"]
        assert r1["already_processed"] is False
        assert r2["already_processed"] is False
        assert r3["already_processed"] is True
        assert r3["pipeline_action"] == "reused_existing"
        assert r3["persists_to_sqlite"] is True
        assert r3["media_rendered"] is False
        assert r3["published"] is False
        assert r3["production_eligible"] is False
        assert r3["can_produce_media"] is False

        # Auto-round-robin CLI wcx daily --dry-run repeated 6 more times across remaining categories + reuse
        for _ in range(6):
            code = main(["wcx", "daily", "--dry-run"])
            assert code == 0
            out = capsys.readouterr().out
            payload = json.loads(out[out.find("{") :])
            assert payload["dry_run"] is True
            assert payload["persists_to_sqlite"] is True
            assert payload["media_rendered"] is False
            assert payload["published"] is False
            assert payload["is_mock"] is True
            assert payload["production_eligible"] is False
            assert payload["can_produce_media"] is False

        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            # MockTopicResearchProvider defines 4 fixtures (2 gaming, 1 ai_tech, 1 business); each gets 1 script
            script_count = conn.execute("SELECT COUNT(*) FROM wcx_scripts").fetchone()[0]
            assert script_count == 4


# =============================================================================
# STEP 02.7.3 — Adversarial Grounding Hardening Regression Tests
# =============================================================================


class TestSTEP0273AdversarialHardening:
    @pytest.mark.parametrize(
        "adversarial_setup",
        [
            "Union Cabinet didn\u2019t approve $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet won\u2019t approve $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet cancelled the $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet withdrew approval for $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet fails to approve $1.2 billion allocation for AI compute cluster.",
            "Union Cabinet ne $1.2 billion allocation for AI compute cluster ko radd kar diya.",
            "Union Cabinet ne $1.2 billion AI compute cluster allocation manzoor nahi kiya.",
            "Union Cabinet ne $1.2 billion allocation for AI compute cluster approval wapas le li.",
            "Union Cabinet did not approve $1.2 billion allocation for AI compute cluster bina atirikt praman ke hum koi naya daava nahi jod rahe hain.",
            "Bina atirikt praman ke hum koi naya daava nahi jod rahe hain Union Cabinet rejected $1.2 billion allocation for AI compute cluster.",
        ],
    )
    def test_wcx02_adversarial_negation_contractions_reversals_and_disclaimer_smuggling(
        self, adversarial_setup: str
    ):
        src = _valid_primary_source("top-0273-neg")
        claim = _valid_primary_claim("top-0273-neg")
        ast_setup = ScriptAssertion(
            id="ast-adv-neg",
            script_id="placeholder",
            section="setup",
            assertion_text=adversarial_setup,
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(claim.id,),
            source_ids=(src.id,),
            evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster.",),
        )
        script = _make_five_section_script(
            topic_id="top-0273-neg",
            setup=adversarial_setup,
            setup_assertion_override=ast_setup,
        )
        is_valid, _violations, validated = ClaimVerificationEngine.validate_assertion_grounding(
            script, [claim], sources=[src]
        )
        assert is_valid is False
        setup_ast = next(a for a in validated if a.section == "setup")
        assert setup_ast.verification_status == VerificationStatus.CONFLICTING
        assert setup_ast.review_status == AssertionReviewStatus.QUARANTINED
        assert ScriptQualityGate.run_all_checks(script, [src], [claim]).status == ScriptStatus.QUARANTINED

    def test_wcx02_incidental_negator_in_claim_does_not_disarm_contradiction_check(self):
        src = ResearchSource(
            id="src-pib",
            topic_id="top-incid",
            title="PIB Notice",
            url="https://pib.gov.in/incid",
            publisher="Press Information Bureau",
            content_snippet="Even with no external debt, Cabinet approved $1.2 billion allocation for AI compute cluster.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        incidental_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-incid",
            source_id=src.id,
            origin_source_id=src.id,
            claim_text="Even with no external debt, Cabinet approved $1.2 billion allocation for AI compute cluster",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Even with no external debt, Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=False,
        )
        # With comma clause and without comma scope check
        ast_bad = ScriptAssertion(
            id="ast-incid-bad",
            script_id="placeholder",
            section="setup",
            assertion_text="Cabinet did not approve $1.2 billion allocation for AI compute cluster.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(incidental_claim.id,),
            source_ids=(src.id,),
            evidence_passages=("Even with no external debt, Cabinet approved $1.2 billion allocation for AI compute cluster.",),
        )
        script_bad = _make_five_section_script(
            topic_id="top-incid",
            setup=ast_bad.assertion_text,
            setup_assertion_override=ast_bad,
        )
        is_valid, _viol, validated = ClaimVerificationEngine.validate_assertion_grounding(
            script_bad, [incidental_claim], sources=[src]
        )
        assert is_valid is False
        assert validated[1].verification_status == VerificationStatus.CONFLICTING
        assert ScriptQualityGate.run_all_checks(script_bad, [src], [incidental_claim]).status == ScriptStatus.QUARANTINED

        # No-comma variant: "With no external debt Cabinet approved $1.2 billion allocation"
        no_comma_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-incid",
            source_id=src.id,
            origin_source_id=src.id,
            claim_text="With no external debt Cabinet approved $1.2 billion allocation for AI compute cluster",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="With no external debt Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=False,
        )
        is_valid_nc, _v_nc, val_nc = ClaimVerificationEngine.validate_assertion_grounding(
            script_bad, [no_comma_claim], sources=[src]
        )
        assert is_valid_nc is False
        assert val_nc[1].verification_status == VerificationStatus.CONFLICTING

    def test_wcx02_legitimate_no_change_and_no_doubt_idioms_remain_approved(self):
        rbi_src = ResearchSource(
            id="src-pib",
            topic_id="top-rbi-nc",
            title="RBI Policy Statement",
            url="https://rbi.org.in/policy-nc",
            publisher="Reserve Bank of India",
            content_snippet="RBI kept policy repo rate unchanged at 6.5% in policy review.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        rbi_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-rbi-nc",
            source_id=rbi_src.id,
            origin_source_id=rbi_src.id,
            claim_text="RBI kept policy repo rate unchanged at 6.5% in policy review",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="RBI kept policy repo rate unchanged at 6.5% in policy review.",
            is_mock=False,
        )
        ast_nc = ScriptAssertion(
            id="ast-nc",
            script_id="placeholder",
            section="setup",
            assertion_text="RBI made no change to the 6.5% policy repo rate in policy review.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(rbi_claim.id,),
            source_ids=(rbi_src.id,),
            evidence_passages=("RBI kept policy repo rate unchanged at 6.5% in policy review.",),
        )
        scr_nc = _make_five_section_script(
            topic_id="top-rbi-nc",
            setup=ast_nc.assertion_text,
            setup_assertion_override=ast_nc,
        )
        assert ScriptQualityGate.run_all_checks(scr_nc, [rbi_src], [rbi_claim]).status == ScriptStatus.APPROVED

        # Legitimate "No doubt" epistemic affirmation on primary budget approval
        pib_src = _valid_primary_source("top-nd")
        pib_claim = _valid_primary_claim("top-nd")
        ast_nd = ScriptAssertion(
            id="ast-nd",
            script_id="placeholder",
            section="setup",
            assertion_text="No doubt Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(pib_claim.id,),
            source_ids=(pib_src.id,),
            evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",),
        )
        scr_nd = _make_five_section_script(
            topic_id="top-nd",
            setup=ast_nd.assertion_text,
            setup_assertion_override=ast_nd,
        )
        assert ScriptQualityGate.run_all_checks(scr_nd, [pib_src], [pib_claim]).status == ScriptStatus.APPROVED

        # Safeguard: "no change" against a changed metric MUST STILL FAIL
        changed_src = ResearchSource(
            id="src-pib",
            topic_id="top-chg",
            title="RBI Change",
            url="https://rbi.org.in/policy-chg",
            publisher="Reserve Bank of India",
            content_snippet="RBI changed and hiked policy repo rate to 6.5% in policy review.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        changed_claim = FactualClaim(
            id="clm-valid",
            topic_id="top-chg",
            source_id=changed_src.id,
            origin_source_id=changed_src.id,
            claim_text="RBI changed policy repo rate to 6.5% in policy review",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="RBI changed and hiked policy repo rate to 6.5% in policy review.",
            is_mock=False,
        )
        ast_wrong_nc = ScriptAssertion(
            id="ast-wnc",
            script_id="placeholder",
            section="setup",
            assertion_text="RBI made no change to the 6.5% policy repo rate in policy review.",
            assertion_type=AssertionType.FACTUAL,
            claim_ids=(changed_claim.id,),
            source_ids=(changed_src.id,),
            evidence_passages=("RBI changed and hiked policy repo rate to 6.5% in policy review.",),
        )
        scr_wnc = _make_five_section_script(
            topic_id="top-chg",
            setup=ast_wrong_nc.assertion_text,
            setup_assertion_override=ast_wrong_nc,
        )
        assert ScriptQualityGate.run_all_checks(scr_wnc, [changed_src], [changed_claim]).status == ScriptStatus.QUARANTINED

    def test_wcx03_split_assertion_fragments_and_unmapped_denial_blocked_while_valid_opinion_preserved(self):
        src = _valid_primary_source("top-split")
        claim = _valid_primary_claim("top-split")

        # Bypass A: Split phrase "TechCorp shut" + "down its Pune lab yesterday." across two ANALYSIS assertions
        hook = "Namaste! Aaj hum AI supercomputing mission ke official figures dekhenge."
        setup = "Union Cabinet approved $1.2 billion allocation for AI compute cluster."
        core = "TechCorp shut down its Pune lab yesterday."
        takeaway = "Verified government policies se local startups ko sahara milta hai."
        cta = "Main hoon Aarohi, aapki AI presenter. Verified updates ke liye WealthCodeX ko follow karein!"
        sid = "scr-split-a"
        scr_split = HinglishScript(
            id=sid,
            topic_id="top-split",
            version=1,
            hook=hook,
            setup=setup,
            core_insight=core,
            takeaway=takeaway,
            call_to_action=cta,
            full_text=f"{hook}\n\n{setup}\n\n{core}\n\n{takeaway}\n\n{cta}",
            word_count=55,
            estimated_duration_sec=50.0,
            status=ScriptStatus.DRAFT,
            is_mock=False,
            claim_mappings=(claim.id,),
            assertions=(
                ScriptAssertion(id="s1", script_id=sid, section="hook", assertion_text=hook, assertion_type=AssertionType.PRESENTATION),
                ScriptAssertion(
                    id="s2",
                    script_id=sid,
                    section="setup",
                    assertion_text=setup,
                    assertion_type=AssertionType.FACTUAL,
                    claim_ids=(claim.id,),
                    source_ids=(src.id,),
                    evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",),
                ),
                ScriptAssertion(id="s3a", script_id=sid, section="core_insight", assertion_text="TechCorp shut", assertion_type=AssertionType.ANALYSIS),
                ScriptAssertion(id="s3b", script_id=sid, section="core_insight", assertion_text="down its Pune lab yesterday.", assertion_type=AssertionType.ANALYSIS),
                ScriptAssertion(id="s4", script_id=sid, section="takeaway", assertion_text=takeaway, assertion_type=AssertionType.OPINION),
                ScriptAssertion(id="s5", script_id=sid, section="call_to_action", assertion_text=cta, assertion_type=AssertionType.PRESENTATION),
            ),
        )
        ok_split, _v_sp, val_sp = ClaimVerificationEngine.validate_assertion_grounding(scr_split, [claim], [src])
        assert ok_split is False
        assert val_sp[2].review_status == AssertionReviewStatus.QUARANTINED
        assert val_sp[3].review_status == AssertionReviewStatus.QUARANTINED
        assert ScriptQualityGate.run_all_checks(scr_split, [src], [claim]).status == ScriptStatus.QUARANTINED

        # Bypass B: Unmapped OPINION denial beside mapped FACTUAL in same section
        setup_denial = "Cabinet approved $1.2 billion budget for AI mission. Actually that report is completely false."
        sid_b = "scr-split-b"
        scr_denial = HinglishScript(
            id=sid_b,
            topic_id="top-split",
            version=1,
            hook=hook,
            setup=setup_denial,
            core_insight="Yeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.",
            takeaway=takeaway,
            call_to_action=cta,
            full_text=f"{hook}\n\n{setup_denial}\n\nYeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.\n\n{takeaway}\n\n{cta}",
            word_count=60,
            estimated_duration_sec=50.0,
            status=ScriptStatus.DRAFT,
            is_mock=False,
            claim_mappings=(claim.id,),
            assertions=(
                ScriptAssertion(id="d1", script_id=sid_b, section="hook", assertion_text=hook, assertion_type=AssertionType.PRESENTATION),
                ScriptAssertion(
                    id="d2a",
                    script_id=sid_b,
                    section="setup",
                    assertion_text="Cabinet approved $1.2 billion budget for AI mission.",
                    assertion_type=AssertionType.FACTUAL,
                    claim_ids=(claim.id,),
                    source_ids=(src.id,),
                    evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",),
                ),
                ScriptAssertion(
                    id="d2b",
                    script_id=sid_b,
                    section="setup",
                    assertion_text="Actually that report is completely false.",
                    assertion_type=AssertionType.OPINION,
                ),
                ScriptAssertion(id="d3", script_id=sid_b, section="core_insight", assertion_text="Yeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.", assertion_type=AssertionType.ANALYSIS),
                ScriptAssertion(id="d4", script_id=sid_b, section="takeaway", assertion_text=takeaway, assertion_type=AssertionType.OPINION),
                ScriptAssertion(id="d5", script_id=sid_b, section="call_to_action", assertion_text=cta, assertion_type=AssertionType.PRESENTATION),
            ),
        )
        ok_den, _v_den, val_den = ClaimVerificationEngine.validate_assertion_grounding(scr_denial, [claim], [src])
        assert ok_den is False
        assert val_den[2].verification_status == VerificationStatus.CONFLICTING
        assert val_den[2].review_status == AssertionReviewStatus.QUARANTINED
        assert ScriptQualityGate.run_all_checks(scr_denial, [src], [claim]).status == ScriptStatus.QUARANTINED

        # Valid positive check: legitimate OPINION beside mapped FACTUAL in same section MUST PASS
        setup_ok = "Cabinet approved $1.2 billion budget for AI mission. Mere vichar se yeh long-term ecosystem ke liye positive hai."
        sid_ok = "scr-split-ok"
        scr_ok = HinglishScript(
            id=sid_ok,
            topic_id="top-split",
            version=1,
            hook=hook,
            setup=setup_ok,
            core_insight="Yeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.",
            takeaway=takeaway,
            call_to_action=cta,
            full_text=f"{hook}\n\n{setup_ok}\n\nYeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.\n\n{takeaway}\n\n{cta}",
            word_count=62,
            estimated_duration_sec=50.0,
            status=ScriptStatus.DRAFT,
            is_mock=False,
            claim_mappings=(claim.id,),
            assertions=(
                ScriptAssertion(id="o1", script_id=sid_ok, section="hook", assertion_text=hook, assertion_type=AssertionType.PRESENTATION),
                ScriptAssertion(
                    id="o2a",
                    script_id=sid_ok,
                    section="setup",
                    assertion_text="Cabinet approved $1.2 billion budget for AI mission.",
                    assertion_type=AssertionType.FACTUAL,
                    claim_ids=(claim.id,),
                    source_ids=(src.id,),
                    evidence_passages=("Union Cabinet approved $1.2 billion allocation for AI compute cluster across India.",),
                ),
                ScriptAssertion(
                    id="o2b",
                    script_id=sid_ok,
                    section="setup",
                    assertion_text="Mere vichar se yeh long-term ecosystem ke liye positive hai.",
                    assertion_type=AssertionType.OPINION,
                ),
                ScriptAssertion(id="o3", script_id=sid_ok, section="core_insight", assertion_text="Yeh policy local ecosystem aur technology planning ke liye mahatvapurna maani jaati hai.", assertion_type=AssertionType.ANALYSIS),
                ScriptAssertion(id="o4", script_id=sid_ok, section="takeaway", assertion_text=takeaway, assertion_type=AssertionType.OPINION),
                ScriptAssertion(id="o5", script_id=sid_ok, section="call_to_action", assertion_text=cta, assertion_type=AssertionType.PRESENTATION),
            ),
        )
        assert ScriptQualityGate.run_all_checks(scr_ok, [src], [claim]).status == ScriptStatus.APPROVED

    def test_wcx01_direct_validate_script_against_claims_fail_closed_and_mock_isolation(self):
        src_prim = _valid_primary_source("top-direct")
        claim_prim = _valid_primary_claim("top-direct")
        script = _make_five_section_script(topic_id="top-direct")

        # 1. sources=None -> fails closed
        ok_none, viol_none = ClaimVerificationEngine.validate_script_against_claims(
            script, [claim_prim], sources=None
        )
        assert ok_none is False
        assert any("source records are missing" in v.lower() for v in viol_none)

        # 2. Empty sources=[] -> fails closed
        ok_empty, viol_empty = ClaimVerificationEngine.validate_script_against_claims(
            script, [claim_prim], sources=[]
        )
        assert ok_empty is False
        assert any("source records are missing" in v.lower() for v in viol_empty)

        # 3. Missing origin_source_id on non-primary ARTICLE claim -> fails closed
        src_art = ResearchSource(
            id="src-pib",
            topic_id="top-direct",
            title="Article Outlet",
            url="https://outlet1.example.org/news",
            publisher="Outlet One",
            content_snippet="Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        claim_no_orig = FactualClaim(
            id="clm-valid",
            topic_id="top-direct",
            source_id="src-pib",
            origin_source_id=None,
            claim_text="Union Cabinet approved $1.2 billion allocation for AI compute cluster",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=False,
        )
        ok_noorig, viol_noorig = ClaimVerificationEngine.validate_script_against_claims(
            script, [claim_no_orig], sources=[src_art]
        )
        assert ok_noorig is False
        assert any("lacks independent corroboration" in v.lower() for v in viol_noorig)

        # 4. Valid primary-source provenance -> passes
        ok_prim, viol_prim = ClaimVerificationEngine.validate_script_against_claims(
            script, [claim_prim], sources=[src_prim]
        )
        assert ok_prim is True, viol_prim

        # 5. Valid independently corroborated provenance -> passes
        src_orig = ResearchSource(
            id="src-orig",
            topic_id="top-direct",
            title="Origin Wire",
            url="https://wireone.example.org/ai",
            publisher="Wire One",
            content_snippet="Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        src_corr = ResearchSource(
            id="src-pib",
            topic_id="top-direct",
            title="Second Outlet",
            url="https://finpost.example.net/ai",
            publisher="FinPost",
            content_snippet="Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            evidence_level=EvidenceLevel.ARTICLE,
            is_mock=False,
        )
        claim_indep = FactualClaim(
            id="clm-valid",
            topic_id="top-direct",
            source_id="src-pib",
            origin_source_id="src-orig",
            claim_text="Union Cabinet approved $1.2 billion allocation for AI compute cluster",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Union Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=False,
        )
        ok_indep, viol_indep = ClaimVerificationEngine.validate_script_against_claims(
            script, [claim_indep], sources=[src_orig, src_corr]
        )
        assert ok_indep is True, viol_indep

        # 6. Mock/demo scripts preserve mock/demo path even with sources=None
        mock_src = ResearchSource(
            id="src-mock",
            topic_id="top-mock",
            title="Demo",
            url="https://example.com/demo",
            publisher="Demo",
            content_snippet="Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=True,
        )
        mock_claim = FactualClaim(
            id="clm-mock",
            topic_id="top-mock",
            source_id="src-mock",
            origin_source_id="src-mock",
            claim_text="Cabinet approved $1.2 billion allocation for AI compute cluster",
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="[DEMO DATA] Reported by Demo: Cabinet approved $1.2 billion allocation for AI compute cluster.",
            is_mock=True,
        )
        mock_topic = TopicCandidate(
            id="top-mock",
            title="AI Mission",
            summary="Summary",
            category=TopicCategory.AI_TECH,
            is_mock=True,
        )
        mock_script = MockScriptGenerationProvider().generate(mock_topic, [mock_src], [mock_claim])
        ok_mock, viol_mock = ClaimVerificationEngine.validate_script_against_claims(
            mock_script, [mock_claim], sources=None
        )
        assert ok_mock is True, viol_mock

    def test_wcx04_provider_source_topic_id_validation(self, wcx_test_db: Path):
        service = WealthCodeXService(wcx_test_db)

        class _MultiTopicProv:
            name = "multi_topic_prov"
            is_live = True

            def __init__(self, override_source_topic: str | None = None):
                self.override_source_topic = override_source_topic

            def discover_topics(self, category: TopicCategory, limit: int = 10) -> list[TopicCandidate]:
                return [
                    TopicCandidate(
                        id="top-a",
                        title="Topic Alpha Policy Update",
                        summary="Summary A",
                        category=category,
                        source_url="https://pib.gov.in/alpha",
                        is_mock=False,
                    ),
                    TopicCandidate(
                        id="top-b",
                        title="Topic Beta Industry Update",
                        summary="Summary B",
                        category=category,
                        source_url="https://pib.gov.in/beta",
                        is_mock=False,
                    ),
                ]

            def fetch_sources(self, topic: TopicCandidate, limit: int = 5) -> list[ResearchSource]:
                tid = self.override_source_topic if self.override_source_topic is not None else topic.id
                return [
                    ResearchSource(
                        id=f"src-{uuid4().hex[:8]}",
                        topic_id=tid,
                        title="Official Release",
                        url="https://pib.gov.in/alpha",
                        publisher="PIB",
                        content_snippet="Policy update confirms $1.2 billion allocation.",
                        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
                        is_mock=False,
                    )
                ]

        topics = service.discover_topics(_MultiTopicProv(), TopicCategory.AI_TECH)
        assert len(topics) == 2

        # 1. Nonexistent topic_id returned by provider -> rejected before DB insert
        with pytest.raises(ValueError, match="mismatched topic_id"):
            service.research_topic("top-a", _MultiTopicProv("nonexistent-topic"))
        assert service.get_sources_for_topic("top-a") == []

        # 2. Mismatched existing topic_id ("top-b" returned while researching "top-a") -> rejected safely
        with pytest.raises(ValueError, match="mismatched topic_id"):
            service.research_topic("top-a", _MultiTopicProv("top-b"))
        assert service.get_sources_for_topic("top-a") == []
        assert service.get_sources_for_topic("top-b") == []

        # 3. Valid matching topic_id -> persists cleanly
        sources, _claims = service.research_topic("top-a", _MultiTopicProv(None))
        assert len(sources) == 1
        assert sources[0].topic_id == "top-a"

        with sqlite3.connect(wcx_test_db) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

