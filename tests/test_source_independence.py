"""Adversarial regression tests for STEP 02.6.2 — Fail-Closed Source Independence.

Each test validates that ``_is_independently_corroborated_or_primary`` and
``ScriptQualityGate.run_all_checks()`` both fail closed when provenance is
ambiguous, missing, or same-origin.

Tests 1–6 map to the six required adversarial cases.
Test 7 is a cross-check: an unrelated verified claim sharing a number with an
unmapped factual assertion must NOT auto-verify that assertion.
"""
from __future__ import annotations

import re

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
    VerificationStatus,
)
from aarohi.skills.wealthcodex.quality_gates import (
    ScriptQualityGate,
    _extract_registrable_domain,
    _is_independently_corroborated_or_primary,
    _normalize_publisher,
)

# ---------------------------------------------------------------------------
# Shared script fixture (non-mock, structurally valid, within duration bounds)
# ---------------------------------------------------------------------------

def _make_production_script(
    script_id: str = "scr-ind-test",
    *,
    assertions: tuple[ScriptAssertion, ...] = (),
) -> HinglishScript:
    hook = "Aaj hum ek verified financial fact seedhe samajhne ja rahe hain."
    setup = "Documented records ke mutabiq yeh jankari prastut hai."
    core_insight = "Independent corroboration ke bina koi bhi claim production mein nahi jaata."
    takeaway = "Sources ki provenance jaanna sabse zaroori hota hai."
    cta = "Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!"
    full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{cta}"
    return HinglishScript(
        id=script_id,
        topic_id="top-ind",
        version=1,
        hook=hook,
        setup=setup,
        core_insight=core_insight,
        takeaway=takeaway,
        call_to_action=cta,
        full_text=full_text,
        word_count=len(full_text.split()),
        estimated_duration_sec=round(len(full_text.split()) / 2.35, 1),
        status=ScriptStatus.DRAFT,
        is_mock=False,
        assertions=assertions,
    )


def _make_article_source(
    source_id: str,
    topic_id: str = "top-ind",
    *,
    url: str | None = None,
    publisher: str | None = None,
    is_mock: bool = False,
    evidence_level: EvidenceLevel | str = EvidenceLevel.ARTICLE,
) -> ResearchSource:
    slug = re.sub(r"[^a-z0-9]", "", source_id.lower()) or "source"
    return ResearchSource(
        id=source_id,
        topic_id=topic_id,
        title=f"Article {source_id}",
        url=f"https://{slug}news.org/article" if url is None else url,
        publisher=f"Publisher {source_id}" if publisher is None else publisher,
        content_snippet="Verified article content confirming the claim with detailed context.",
        evidence_level=evidence_level,
        is_mock=is_mock,
    )


# ---------------------------------------------------------------------------
# Unit tests for _is_independently_corroborated_or_primary helper
# ---------------------------------------------------------------------------

class TestIsIndependentlyCorroboratedOrPrimary:
    """Direct unit tests for the helper function (fail-closed rules)."""

    def test_null_origin_source_id_is_not_independent(self):
        """Test 1: origin_source_id=None → unknown provenance → NOT independent."""
        claim = FactualClaim(
            id="c-null-orig",
            topic_id="top-ind",
            source_id="src-article",
            origin_source_id=None,
            claim_text="Market grew significantly",
            verification_status=VerificationStatus.VERIFIED,
        )
        sources = [_make_article_source("src-article")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False

    def test_same_source_as_origin_is_not_independent(self):
        """Test 2: source_id == origin_source_id → same-origin → NOT independent."""
        claim = FactualClaim(
            id="c-same-orig",
            topic_id="top-ind",
            source_id="src-1",
            origin_source_id="src-1",
            claim_text="Revenue grew by 30% year on year",
            verification_status=VerificationStatus.VERIFIED,
        )
        sources = [_make_article_source("src-1")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False

    def test_different_corroborating_source_qualifies(self):
        """Test 3: source_id != origin_source_id, both exist → qualifies as independent."""
        claim = FactualClaim(
            id="c-diff-corr",
            topic_id="top-ind",
            source_id="src-corroborate",
            origin_source_id="src-original",
            claim_text="Domestic consumption grew this quarter",
            verification_status=VerificationStatus.VERIFIED,
        )
        sources = [_make_article_source("src-original"), _make_article_source("src-corroborate")]
        assert _is_independently_corroborated_or_primary(claim, sources) is True

    def test_primary_source_qualifies_regardless_of_origin(self):
        """Test 4: source is PRIMARY_SOURCE → qualifies even when origin_source_id=None."""
        claim = FactualClaim(
            id="c-primary",
            topic_id="top-ind",
            source_id="src-pib",
            origin_source_id=None,
            claim_text="Official government allocation announced",
            verification_status=VerificationStatus.VERIFIED,
        )
        primary_source = ResearchSource(
            id="src-pib",
            topic_id="top-ind",
            title="PIB Press Release",
            url="https://pib.gov.in/press/99",
            publisher="Press Information Bureau",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        assert _is_independently_corroborated_or_primary(claim, [primary_source]) is True

    def test_missing_source_record_fails_closed(self):
        """Test 5: corroborating source_id not in sources list → fail closed."""
        claim = FactualClaim(
            id="c-missing-src",
            topic_id="top-ind",
            source_id="src-missing-99",
            origin_source_id="src-orig",
            claim_text="Production costs reduced by 18% in Q3",
            verification_status=VerificationStatus.VERIFIED,
        )
        # Only src-orig is in the list; src-missing-99 is absent → fail closed.
        sources = [_make_article_source("src-orig")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False

    def test_null_source_id_fails_closed(self):
        """Test 6: source_id=None, origin_source_id present → fail closed."""
        claim = FactualClaim(
            id="c-no-src",
            topic_id="top-ind",
            source_id=None,
            origin_source_id="src-orig",
            claim_text="Steel output increased by 12% nationally",
            verification_status=VerificationStatus.VERIFIED,
        )
        sources = [_make_article_source("src-orig")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False


# ---------------------------------------------------------------------------
# Integration tests through ScriptQualityGate.run_all_checks()
# ---------------------------------------------------------------------------

class TestQualityGateSourceIndependence:
    """Integration tests: provenance rules propagate through run_all_checks."""

    def test_verified_claim_with_null_origin_cannot_pass_independent_corroboration(self):
        """Test 1 (integration): null origin → evidence_quality check fails → QUARANTINED."""
        script = _make_production_script()
        article_source = _make_article_source("src-article")
        # Claim has VERIFIED status but unknown provenance (origin_source_id=None)
        claim = FactualClaim(
            id="c-null-orig",
            topic_id="top-ind",
            source_id="src-article",
            origin_source_id=None,
            claim_text="Market growth reached 25% in fiscal year 2026",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Market growth reached 25% in fiscal year 2026 according to audited report.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[article_source], verified_claims=[claim]
        )
        assert summary.status == ScriptStatus.QUARANTINED
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.passed is False
        assert ev_check.details["has_independent_or_primary_verified"] is False
        assert any("independently corroborated" in r.lower() for r in summary.quarantine_reasons)

    def test_same_source_as_origin_cannot_count_as_independent(self):
        """Test 2 (integration): same source_id == origin_source_id → QUARANTINED."""
        script = _make_production_script()
        source = _make_article_source("src-1")
        claim = FactualClaim(
            id="c-same-orig",
            topic_id="top-ind",
            source_id="src-1",
            origin_source_id="src-1",
            claim_text="Revenue grew by 30% year on year",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Revenue grew by 30% year on year as per company filing.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[source], verified_claims=[claim]
        )
        assert summary.status == ScriptStatus.QUARANTINED
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.passed is False
        assert ev_check.details["has_independent_or_primary_verified"] is False

    def test_different_corroborating_source_qualifies_as_independent(self):
        """Test 3 (integration): two distinct article sources → potentially approved."""
        # Build a script that will pass all other gates (structure, duration, etc.)
        hook = "Aaj hum ek verified financial fact seedhe samajhne ja rahe hain."
        setup = "Documented records ke mutabiq yeh jankari prastut hai."
        core_insight = "Independent corroboration ke saath yeh claim validated hai."
        takeaway = "Sources ki provenance jaanna sabse zaroori hota hai."
        cta = "Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!"
        full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{cta}"

        assertions = (
            ScriptAssertion(
                id="ast-t3-1",
                script_id="scr-two-src",
                section="setup",
                assertion_text=setup,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t3-2",
                script_id="scr-two-src",
                section="core_insight",
                assertion_text=core_insight,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t3-3",
                script_id="scr-two-src",
                section="hook",
                assertion_text=hook,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t3-4",
                script_id="scr-two-src",
                section="takeaway",
                assertion_text=takeaway,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t3-5",
                script_id="scr-two-src",
                section="call_to_action",
                assertion_text=cta,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
        )

        script = HinglishScript(
            id="scr-two-src",
            topic_id="top-ind",
            version=1,
            hook=hook,
            setup=setup,
            core_insight=core_insight,
            takeaway=takeaway,
            call_to_action=cta,
            full_text=full_text,
            word_count=len(full_text.split()),
            estimated_duration_sec=round(len(full_text.split()) / 2.35, 1),
            status=ScriptStatus.DRAFT,
            is_mock=False,
            assertions=assertions,
        )

        src_original = _make_article_source("src-original")
        src_corroborate = _make_article_source("src-corroborate")
        claim = FactualClaim(
            id="c-indep",
            topic_id="top-ind",
            source_id="src-corroborate",    # corroborating source
            origin_source_id="src-original",  # distinct origin
            claim_text="Domestic consumption grew significantly this quarter",
            claim_type=ClaimType.FACT,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Domestic consumption grew significantly this quarter per Economic Times.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[src_original, src_corroborate], verified_claims=[claim]
        )
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        # The claim qualifies as independently corroborated → evidence_quality passes
        assert ev_check.details["has_independent_or_primary_verified"] is True

    def test_primary_source_claim_qualifies_without_origin_requirement(self):
        """Test 4 (integration): PRIMARY_SOURCE evidence qualifies even with origin=None."""
        # Full valid production script
        hook = "Government ne official budget approve kiya hai."
        setup = "Cabinet committee ne full financial clearance di hai."
        core_insight = "Supercomputing infrastructure ke liye Rs 10000 crore allocated kiye gaye hain."
        takeaway = "Indian developers ko affordable compute access milega."
        cta = "Main hoon Aarohi, aapki AI presenter. WealthCodeX ko follow karein!"
        full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{cta}"

        assertions = (
            ScriptAssertion(
                id="ast-prim-1",
                script_id="scr-primary-ind",
                section="hook",
                assertion_text=hook,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-prim-2",
                script_id="scr-primary-ind",
                section="setup",
                assertion_text=setup,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-prim-3",
                script_id="scr-primary-ind",
                section="core_insight",
                assertion_text=core_insight,
                assertion_type=AssertionType.FACTUAL,
                claim_ids=("c-prim-1",),
                source_ids=("src-pib-ind",),
                evidence_passages=("Rs 10000 crore allocated for supercomputing infrastructure.",),
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-prim-4",
                script_id="scr-primary-ind",
                section="takeaway",
                assertion_text=takeaway,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-prim-5",
                script_id="scr-primary-ind",
                section="call_to_action",
                assertion_text=cta,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
        )

        script = HinglishScript(
            id="scr-primary-ind",
            topic_id="top-ind",
            version=1,
            hook=hook,
            setup=setup,
            core_insight=core_insight,
            takeaway=takeaway,
            call_to_action=cta,
            full_text=full_text,
            word_count=len(full_text.split()),
            estimated_duration_sec=round(len(full_text.split()) / 2.35, 1),
            status=ScriptStatus.DRAFT,
            is_mock=False,
            claim_mappings=("c-prim-1",),
            assertions=assertions,
        )

        primary_source = ResearchSource(
            id="src-pib-ind",
            topic_id="top-ind",
            title="PIB Cabinet Approval",
            url="https://pib.gov.in/press/ind-1",
            publisher="Press Information Bureau",
            content_snippet="Rs 10000 crore allocated for supercomputing infrastructure.",
            evidence_level=EvidenceLevel.PRIMARY_SOURCE,
            is_mock=False,
        )
        claim = FactualClaim(
            id="c-prim-1",
            topic_id="top-ind",
            source_id="src-pib-ind",
            origin_source_id=None,          # provenance unknown, but source is PRIMARY
            claim_text="Rs 10000 crore allocated for supercomputing infrastructure",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Rs 10000 crore allocated for supercomputing infrastructure.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[primary_source], verified_claims=[claim]
        )
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        # PRIMARY_SOURCE qualifies regardless of origin
        assert ev_check.details["has_independent_or_primary_verified"] is True
        assert ev_check.details["has_primary"] is True

    def test_missing_source_record_fails_closed(self):
        """Test 5 (integration): corroborating source_id not in sources list → QUARANTINED."""
        script = _make_production_script()
        # Only src-orig is in the sources list; src-missing-99 is absent → fail closed
        source_orig = _make_article_source("src-orig")
        claim = FactualClaim(
            id="c-miss",
            topic_id="top-ind",
            source_id="src-missing-99",     # not supplied to run_all_checks
            origin_source_id="src-orig",
            claim_text="Production costs reduced by 18% in Q3",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Production costs reduced by 18% in Q3 per industry report.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[source_orig], verified_claims=[claim]
        )
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.details["has_independent_or_primary_verified"] is False
        assert summary.status == ScriptStatus.QUARANTINED

    def test_inconsistent_source_id_references_fail_closed(self):
        """Test 6 (integration): source_id=None → provenance incomplete → fail closed."""
        script = _make_production_script()
        source_orig = _make_article_source("src-orig")
        claim = FactualClaim(
            id="c-no-src",
            topic_id="top-ind",
            source_id=None,                 # no source_id on the claim
            origin_source_id="src-orig",
            claim_text="Steel output increased by 12% nationally",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Steel output increased by 12% nationally per ministry data.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[source_orig], verified_claims=[claim]
        )
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.details["has_independent_or_primary_verified"] is False
        assert summary.status == ScriptStatus.QUARANTINED

    def test_unrelated_verified_claim_with_same_number_does_not_auto_verify_unmapped_assertion(self):
        """Test 7: An unrelated verified claim sharing a number with an unmapped factual
        assertion must NOT satisfy the evidence_quality gate for that assertion.

        Regression guard for the number-matching bypass: a VERIFIED claim mentioning
        '25%' somewhere in the claim collection must not silently vouch for an unmapped
        assertion that also says '25%'."""
        hook = "India tech exports ne naya record banaya hai."
        setup = "Commerce ministry ne official figures share kiye hain."
        # This assertion contains '25%' but has NO mapped claim_ids → must remain unsupported
        core_insight = "Tech exports mein 25% ki bari vriddhi darj ki gayi hai is saal."
        takeaway = "Yeh trend aane wale varshon mein jaari reh sakta hai."
        cta = "Main hoon Aarohi, aapki AI presenter. WealthCodeX ko follow karein!"
        full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{cta}"

        assertions = (
            ScriptAssertion(
                id="ast-t7-1",
                script_id="scr-t7",
                section="hook",
                assertion_text=hook,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t7-2",
                script_id="scr-t7",
                section="setup",
                assertion_text=setup,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            # Factual assertion with '25%' but NO mapped claim_ids → should block
            ScriptAssertion(
                id="ast-t7-3",
                script_id="scr-t7",
                section="core_insight",
                assertion_text=core_insight,
                assertion_type=AssertionType.FACTUAL,
                claim_ids=(),              # deliberately empty — no mapping
                source_ids=(),
                evidence_passages=(),
                verification_status=VerificationStatus.UNVERIFIED,
                review_status=AssertionReviewStatus.NEEDS_REVIEW,
            ),
            ScriptAssertion(
                id="ast-t7-4",
                script_id="scr-t7",
                section="takeaway",
                assertion_text=takeaway,
                assertion_type=AssertionType.ANALYSIS,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
            ScriptAssertion(
                id="ast-t7-5",
                script_id="scr-t7",
                section="call_to_action",
                assertion_text=cta,
                assertion_type=AssertionType.PRESENTATION,
                verification_status=VerificationStatus.VERIFIED,
                review_status=AssertionReviewStatus.APPROVED,
            ),
        )

        script = HinglishScript(
            id="scr-t7",
            topic_id="top-ind",
            version=1,
            hook=hook,
            setup=setup,
            core_insight=core_insight,
            takeaway=takeaway,
            call_to_action=cta,
            full_text=full_text,
            word_count=len(full_text.split()),
            estimated_duration_sec=round(len(full_text.split()) / 2.35, 1),
            status=ScriptStatus.DRAFT,
            is_mock=False,
            assertions=assertions,
        )

        # Unrelated verified claim that also mentions 25% — a completely different context
        article_source = _make_article_source("src-unrelated")
        unrelated_claim = FactualClaim(
            id="c-unrelated-25pct",
            topic_id="top-ind",
            source_id="src-unrelated",
            origin_source_id="src-orig-unrelated",   # distinct origin
            # This claim mentions 25% in an entirely different context (steel, not tech exports)
            claim_text="Steel sector saw 25% capacity utilisation improvement this quarter",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Steel sector saw 25% capacity utilisation improvement this quarter per ministry data.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script,
            sources=[article_source, _make_article_source("src-orig-unrelated")],
            verified_claims=[unrelated_claim],
        )
        # The unmapped '25%' in core_insight has no claim_ids → validate_assertion_grounding
        # must block it, keeping the script from full approval.
        assert summary.status == ScriptStatus.QUARANTINED, (
            "An unmapped factual assertion must not be auto-approved by an unrelated "
            "verified claim that coincidentally contains the same number."
        )


# =============================================================================
# STEP 02.6.3 — Both-ends provenance validation regression tests
# =============================================================================

def _make_primary_source(source_id: str, topic_id: str = "top-ind", *, is_mock: bool = False) -> ResearchSource:
    return ResearchSource(
        id=source_id,
        topic_id=topic_id,
        title=f"PIB Official Release {source_id}",
        url=f"https://pib.gov.in/press/{source_id}",
        publisher="Press Information Bureau",
        content_snippet="Official government announcement confirming the policy decision.",
        evidence_level=EvidenceLevel.PRIMARY_SOURCE,
        is_mock=is_mock,
    )


def _make_mock_article_source(source_id: str, topic_id: str = "top-ind") -> ResearchSource:
    """Article source flagged as mock/test-fixture data."""
    return ResearchSource(
        id=source_id,
        topic_id=topic_id,
        title=f"Mock Article {source_id}",
        url=f"https://test.internal/{source_id}",
        publisher="Mock Publisher",
        content_snippet="Synthetic test content for unit-testing purposes.",
        evidence_level=EvidenceLevel.ARTICLE,
        is_mock=True,
    )


def _make_claim(
    *,
    claim_id: str = "c-02-6-3",
    topic_id: str = "top-ind",
    source_id: str | None = "src-corr",
    origin_source_id: str | None = "src-orig",
    claim_text: str = "Market grew 20% this year",
) -> FactualClaim:
    return FactualClaim(
        id=claim_id,
        topic_id=topic_id,
        source_id=source_id,
        origin_source_id=origin_source_id,
        claim_text=claim_text,
        verification_status=VerificationStatus.VERIFIED,
    )


class TestBothEndsProvenance:
    """STEP 02.6.3 regression suite — both origin and corroborating source records
    must exist, share the claim's topic, and satisfy mock/quality constraints."""

    # ------------------------------------------------------------------
    # Case 1 — Missing origin source record
    # ------------------------------------------------------------------
    def test_missing_origin_source_record_fails_closed(self):
        """Origin source ID present but record absent from sources list → False."""
        claim = _make_claim(source_id="src-corr", origin_source_id="src-orig-missing")
        # Only the corroborating source is supplied; origin record is absent.
        sources = [_make_article_source("src-corr")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False

    # ------------------------------------------------------------------
    # Case 2 — Missing corroborating source record
    # ------------------------------------------------------------------
    def test_missing_corroborating_source_record_fails_closed(self):
        """Corroborating source ID present but record absent from sources list → False."""
        claim = _make_claim(source_id="src-corr-missing", origin_source_id="src-orig")
        # Only the origin source is supplied; corroborator record is absent.
        sources = [_make_article_source("src-orig")]
        assert _is_independently_corroborated_or_primary(claim, sources) is False

    # ------------------------------------------------------------------
    # Case 3 — Source topic mismatch (corroborating source belongs to wrong topic)
    # ------------------------------------------------------------------
    def test_corroborating_source_topic_mismatch_fails_closed(self):
        """Corroborating source has a different topic_id from the claim → False."""
        claim = _make_claim(
            source_id="src-corr",
            origin_source_id="src-orig",
            topic_id="top-ind",
        )
        # src-corr belongs to a different topic → topic mismatch → fail closed.
        src_orig = _make_article_source("src-orig", topic_id="top-ind")
        src_corr_wrong_topic = _make_article_source("src-corr", topic_id="top-other")
        assert _is_independently_corroborated_or_primary(
            claim, [src_orig, src_corr_wrong_topic]
        ) is False

    def test_origin_source_topic_mismatch_fails_closed(self):
        """Origin source has a different topic_id from the claim → False."""
        claim = _make_claim(
            source_id="src-corr",
            origin_source_id="src-orig",
            topic_id="top-ind",
        )
        src_orig_wrong_topic = _make_article_source("src-orig", topic_id="top-other")
        src_corr = _make_article_source("src-corr", topic_id="top-ind")
        assert _is_independently_corroborated_or_primary(
            claim, [src_orig_wrong_topic, src_corr]
        ) is False

    # ------------------------------------------------------------------
    # Case 4 — Mock primary source → cannot qualify
    # ------------------------------------------------------------------
    def test_mock_primary_source_cannot_qualify(self):
        """A PRIMARY_SOURCE record flagged is_mock=True must NOT qualify."""
        claim = _make_claim(
            source_id="src-pib-mock",
            origin_source_id=None,
            topic_id="top-ind",
        )
        mock_primary = _make_primary_source("src-pib-mock", topic_id="top-ind", is_mock=True)
        assert _is_independently_corroborated_or_primary(claim, [mock_primary]) is False

    # ------------------------------------------------------------------
    # Case 5 — Mock corroborating source → cannot qualify
    # ------------------------------------------------------------------
    def test_mock_corroborating_source_cannot_qualify(self):
        """Corroborating source flagged is_mock=True must NOT qualify."""
        claim = _make_claim(
            source_id="src-corr-mock",
            origin_source_id="src-orig",
            topic_id="top-ind",
        )
        src_orig = _make_article_source("src-orig", topic_id="top-ind")
        src_corr_mock = _make_mock_article_source("src-corr-mock", topic_id="top-ind")
        assert _is_independently_corroborated_or_primary(
            claim, [src_orig, src_corr_mock]
        ) is False

    # ------------------------------------------------------------------
    # Case 6 — Both valid, distinct, same-topic, non-mock sources → True
    # ------------------------------------------------------------------
    def test_both_valid_distinct_same_topic_non_mock_sources_qualify(self):
        """Both records present, distinct IDs, same topic, is_mock=False → True."""
        claim = _make_claim(
            source_id="src-corr",
            origin_source_id="src-orig",
            topic_id="top-ind",
        )
        src_orig = _make_article_source("src-orig", topic_id="top-ind")
        src_corr = _make_article_source("src-corr", topic_id="top-ind")
        assert _is_independently_corroborated_or_primary(
            claim, [src_orig, src_corr]
        ) is True

    # ------------------------------------------------------------------
    # Case 7 — Existing primary-source exception with valid, same-topic, non-mock record
    # ------------------------------------------------------------------
    def test_primary_source_exception_requires_valid_same_topic_non_mock_record(self):
        """PRIMARY_SOURCE with matching topic and is_mock=False still qualifies."""
        claim = _make_claim(
            source_id="src-pib",
            origin_source_id=None,   # provenance unknown — but primary-source path applies
            topic_id="top-ind",
        )
        pib_source = _make_primary_source("src-pib", topic_id="top-ind", is_mock=False)
        assert _is_independently_corroborated_or_primary(claim, [pib_source]) is True

    def test_primary_source_wrong_topic_does_not_qualify(self):
        """PRIMARY_SOURCE from a different topic must NOT qualify for this claim."""
        claim = _make_claim(
            source_id="src-pib",
            origin_source_id=None,
            topic_id="top-ind",
        )
        pib_wrong_topic = _make_primary_source("src-pib", topic_id="top-other")
        assert _is_independently_corroborated_or_primary(claim, [pib_wrong_topic]) is False


# =============================================================================
# STEP 02.6.4 — Provenance Independence Hardening (mock origin + publisher/domain)
# =============================================================================


class TestPublisherAndDomainNormalization:
    """Direct unit tests for _normalize_publisher and _extract_registrable_domain."""

    def test_publisher_normalization_handles_case_punctuation_and_the(self):
        assert _normalize_publisher("  The Economic Times  ") == "economic times"
        assert _normalize_publisher("Economic-Times.") == "economic times"
        assert _normalize_publisher("REUTERS") == _normalize_publisher("reuters")
        assert _normalize_publisher("Barron's") == _normalize_publisher("Barrons")
        assert _normalize_publisher("www.reuters.com") == _normalize_publisher("Reuters.com")

    def test_missing_or_placeholder_publisher_returns_none(self):
        for raw in (None, "", "   ", "---", "N/A", "Unknown", "none", "null"):
            assert _normalize_publisher(raw) is None

    def test_domain_normalization_handles_case_www_ports_and_subdomains(self):
        assert _extract_registrable_domain("https://WWW.Reuters.COM/world") == "reuters.com"
        assert _extract_registrable_domain("http://uk.reuters.com:8080/markets") == "reuters.com"
        assert _extract_registrable_domain("https://news.bbc.co.uk/world") == "bbc.co.uk"
        assert _extract_registrable_domain("https://WWW.BBC.CO.UK/business") == "bbc.co.uk"
        assert _extract_registrable_domain("https://economictimes.co.in/tech") == "economictimes.co.in"
        assert _extract_registrable_domain("https://livemint.co.in/markets") == "livemint.co.in"

    def test_malformed_or_non_http_urls_fail_safely(self):
        malformed_urls = [
            None,
            "",
            "   ",
            "not-a-url",
            "www.reuters.com/world",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "https://",
            "https://localhost/news",
            "https://127.0.0.1/news",
            "https://[::1]/news",
            "https://reuters.com@evil.example.org/news",
            "https://reuters.com:badport/news",
            "https://a..b.com/news",
            "https://www.co.uk/news",
        ]
        for bad_url in malformed_urls:
            assert _extract_registrable_domain(bad_url) is None


class TestProvenanceIndependenceHardening:
    """STEP 02.6.4 regression and adversarial tests for _is_independently_corroborated_or_primary
    and ScriptQualityGate.run_all_checks()."""

    def test_mock_origin_source_is_rejected(self):
        """Mock origin source must never qualify as part of independent corroboration."""
        claim = _make_claim(source_id="src-live-corr", origin_source_id="src-mock-orig", topic_id="top-ind")
        src_mock_orig = _make_mock_article_source("src-mock-orig", topic_id="top-ind")
        src_live_corr = _make_article_source(
            "src-live-corr",
            topic_id="top-ind",
            url="https://independentwire.org/story",
            publisher="Independent Wire",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_mock_orig, src_live_corr]) is False

    def test_mock_fixture_evidence_level_on_origin_is_rejected(self):
        """Even if is_mock=False by mistake, MOCK_FIXTURE evidence_level fails closed."""
        claim = _make_claim(source_id="src-live-corr", origin_source_id="src-fixture-orig", topic_id="top-ind")
        src_fixture_orig = _make_article_source(
            "src-fixture-orig",
            topic_id="top-ind",
            url="https://fixtureorigin.org/story",
            publisher="Fixture Origin",
            is_mock=False,
            evidence_level=EvidenceLevel.MOCK_FIXTURE,
        )
        src_live_corr = _make_article_source(
            "src-live-corr",
            topic_id="top-ind",
            url="https://independentwire.org/story",
            publisher="Independent Wire",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_fixture_orig, src_live_corr]) is False

    def test_same_publisher_rejected_despite_different_source_ids_and_domains(self):
        """Two distinct source IDs and URLs sharing a normalized publisher must be rejected."""
        claim = _make_claim(source_id="src-corr", origin_source_id="src-orig", topic_id="top-ind")
        src_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://economictimes.com/story-1",
            publisher="The Economic Times",
        )
        src_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://etmarkets.example.org/story-2",
            publisher="  economic-times  ",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_orig, src_corr]) is False

    def test_same_domain_and_subdomain_rejected_despite_different_source_ids_and_publishers(self):
        """Different source IDs and publisher strings on the same registrable domain fail closed."""
        claim = _make_claim(source_id="src-corr", origin_source_id="src-orig", topic_id="top-ind")
        src_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://WWW.Reuters.com/world/story-1",
            publisher="Reuters Global",
        )
        src_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://uk.reuters.com/markets/story-2",
            publisher="Reuters UK Bureau",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_orig, src_corr]) is False

    def test_same_multipart_cctld_subdomains_rejected(self):
        """Subdomains under the same two-part public suffix domain (bbc.co.uk) fail closed."""
        claim = _make_claim(source_id="src-corr", origin_source_id="src-orig", topic_id="top-ind")
        src_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://www.bbc.co.uk/news/business-1",
            publisher="BBC News",
        )
        src_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://mobile.bbc.co.uk/sport/business-2",
            publisher="BBC Business Desk",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_orig, src_corr]) is False

    def test_distinct_legitimate_publishers_and_domains_pass(self):
        """Distinct valid publishers and distinct registrable domains (even sharing .co.uk) pass."""
        claim = _make_claim(source_id="src-telegraph", origin_source_id="src-bbc", topic_id="top-ind")
        src_bbc = _make_article_source(
            "src-bbc",
            topic_id="top-ind",
            url="https://www.bbc.co.uk/news/economy-1",
            publisher="BBC News",
        )
        src_telegraph = _make_article_source(
            "src-telegraph",
            topic_id="top-ind",
            url="https://www.telegraph.co.uk/business/economy-2",
            publisher="The Telegraph",
        )
        assert _is_independently_corroborated_or_primary(claim, [src_bbc, src_telegraph]) is True

    def test_malformed_or_missing_url_or_publisher_fails_safely(self):
        """Missing or malformed URL/publisher on either end must never establish independence."""
        claim = _make_claim(source_id="src-corr", origin_source_id="src-orig", topic_id="top-ind")
        valid_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://reuters.com/story-1",
            publisher="Reuters",
        )

        # Missing publisher on corroborator
        bad_pub = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://bloomberg.com/story-2",
            publisher="   ",
        )
        assert _is_independently_corroborated_or_primary(claim, [valid_orig, bad_pub]) is False

        # Placeholder publisher on origin
        unknown_pub_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://reuters.com/story-1",
            publisher="Unknown",
        )
        valid_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://bloomberg.com/story-2",
            publisher="Bloomberg",
        )
        assert _is_independently_corroborated_or_primary(claim, [unknown_pub_orig, valid_corr]) is False

        # Malformed URL on corroborator
        bad_url_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="not-a-valid-url",
            publisher="Bloomberg",
        )
        assert _is_independently_corroborated_or_primary(claim, [valid_orig, bad_url_corr]) is False

        # Missing URL on both sources must NOT make None == None look different/pass
        missing_url_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="",
            publisher="Reuters",
        )
        missing_url_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="",
            publisher="Bloomberg",
        )
        assert _is_independently_corroborated_or_primary(claim, [missing_url_orig, missing_url_corr]) is False

    def test_quality_gate_quarantines_same_domain_corroboration(self):
        """End-to-end gate check rejects corroboration from two subdomains of the same outlet."""
        script = _make_production_script(script_id="scr-same-dom")
        src_orig = _make_article_source(
            "src-orig",
            topic_id="top-ind",
            url="https://www.livemint.com/companies/news-1",
            publisher="Mint",
        )
        src_corr = _make_article_source(
            "src-corr",
            topic_id="top-ind",
            url="https://markets.livemint.com/companies/news-2",
            publisher="LiveMint Markets",
        )
        claim = FactualClaim(
            id="c-same-dom",
            topic_id="top-ind",
            source_id="src-corr",
            origin_source_id="src-orig",
            claim_text="Domestic corporate bond issuance rose 15%",
            claim_type=ClaimType.STATISTIC,
            verification_status=VerificationStatus.VERIFIED,
            evidence_text="Domestic corporate bond issuance rose 15% this quarter.",
        )

        summary = ScriptQualityGate.run_all_checks(
            script, sources=[src_orig, src_corr], verified_claims=[claim]
        )
        ev_check = next(c for c in summary.results if c.check_name == "evidence_quality")
        assert ev_check.details["has_independent_or_primary_verified"] is False
        assert summary.status == ScriptStatus.QUARANTINED
