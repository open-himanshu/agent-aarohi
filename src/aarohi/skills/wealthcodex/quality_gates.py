"""Automated quality, policy, duration, and claim verification gates."""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import ClassVar
from uuid import uuid4

from aarohi.skills.wealthcodex.models import (
    CheckSeverity,
    EvidenceLevel,
    FactualClaim,
    HinglishScript,
    QualityCheckResult,
    ResearchSource,
    ScriptAssertion,
    ScriptStatus,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.verification import (
    _DNS_LABEL_RE,
    _PUBLISHER_PUNCT_RE,
    _TWO_PART_PUBLIC_SUFFIXES,
    _UNKNOWN_PUBLISHER_TOKENS,
    ClaimVerificationEngine,
    _extract_registrable_domain,
    _is_independently_corroborated_or_primary,
    _is_mock_source,
    _normalize_publisher,
    _sources_are_independent,
)

__all__ = [
    "_DNS_LABEL_RE",
    "_PUBLISHER_PUNCT_RE",
    "_TWO_PART_PUBLIC_SUFFIXES",
    "_UNKNOWN_PUBLISHER_TOKENS",
    "QualityGateSummary",
    "ScriptQualityGate",
    "_extract_registrable_domain",
    "_is_independently_corroborated_or_primary",
    "_is_mock_source",
    "_normalize_publisher",
    "_sources_are_independent",
]


class QualityGateSummary(tuple):
    """3-tuple (status, results, quarantine_reasons) with .validated_assertions attribute."""

    def __new__(
        cls,
        status: ScriptStatus,
        results: list[QualityCheckResult],
        quarantine_reasons: list[str],
        validated_assertions: tuple[ScriptAssertion, ...] = (),
    ):
        instance = super().__new__(cls, (status, results, quarantine_reasons))
        instance.status = status
        instance.results = results
        instance.quarantine_reasons = quarantine_reasons
        instance.validated_assertions = validated_assertions
        return instance


class ScriptQualityGate:
    """Rigorous quality gate that evaluates a draft script against locked standards.

    A failure in any CRITICAL gate immediately transitions the script to QUARANTINED.
    """

    BANNED_SENSATIONAL_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        re.compile(r"\b(?:guaranteed|paisa double|get rich quick|crorepati ban jao|secret hack to double)\b", re.IGNORECASE),
        re.compile(r"\b(?:100% profit|free money|zero risk investment)\b", re.IGNORECASE),
    ]

    DISCLOSURE_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        re.compile(r"\b(?:ai presenter|ai host|virtual presenter|ai avatar)\b", re.IGNORECASE),
    ]

    @classmethod
    def run_all_checks(
        cls,
        script: HinglishScript,
        sources: Sequence[ResearchSource],
        verified_claims: Sequence[FactualClaim],
        existing_scripts: Sequence[HinglishScript] = (),
    ) -> tuple[ScriptStatus, list[QualityCheckResult], list[str]]:
        results: list[QualityCheckResult] = []
        quarantine_reasons: list[str] = []

        # 1. Structure check (All 5 parts must be non-empty)
        missing_parts = []
        for part_name in ("hook", "setup", "core_insight", "takeaway", "call_to_action"):
            val = getattr(script, part_name, "").strip()
            if len(val) < 15:
                missing_parts.append(part_name)

        passed_structure = len(missing_parts) == 0
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="narrative_structure",
                passed=passed_structure,
                severity=CheckSeverity.CRITICAL,
                details={"missing_or_short_parts": missing_parts},
            )
        )
        if not passed_structure:
            quarantine_reasons.append(f"Missing or incomplete narrative sections: {', '.join(missing_parts)}")

        # 2. Duration bounds check (45s to 60s, tolerance 40s to 65s)
        dur = script.estimated_duration_sec
        passed_duration = 40.0 <= dur <= 65.0
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="duration_bounds",
                passed=passed_duration,
                severity=CheckSeverity.CRITICAL,
                details={"estimated_duration_sec": dur, "target_range": [45.0, 60.0]},
            )
        )
        if not passed_duration:
            quarantine_reasons.append(f"Estimated duration {dur}s is outside acceptable bounds [40s, 65s].")

        # 3. Empty or malformed placeholders
        has_placeholders = bool(re.search(r"(\[TODO\]|\[INSERT\]|LOREM IPSUM|\bTBD\b|\{.*?\}|\[.*?\])", script.full_text, re.IGNORECASE))
        passed_placeholders = not has_placeholders
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="empty_or_malformed",
                passed=passed_placeholders,
                severity=CheckSeverity.CRITICAL,
                details={"has_placeholders": has_placeholders},
            )
        )
        if not passed_placeholders:
            quarantine_reasons.append("Script contains unresolved placeholders or malformed template markers.")

        # 4. Sources presence
        has_sources = len(sources) > 0
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="source_provenance",
                passed=has_sources,
                severity=CheckSeverity.CRITICAL,
                details={"source_count": len(sources)},
            )
        )
        if not has_sources:
            quarantine_reasons.append("Script lacks backing research sources.")

        # 5. Unsupported factual / statistical claims
        safe_claims, claim_violations = ClaimVerificationEngine.validate_script_against_claims(
            script, verified_claims, sources=sources
        )
        validated_assertions: list[ScriptAssertion] = []
        if getattr(script, "assertions", None):
            _, _, validated_assertions = (
                ClaimVerificationEngine.validate_assertion_grounding(
                    script, verified_claims, sources=sources
                )
            )

        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="unsupported_claims",
                passed=safe_claims,
                severity=CheckSeverity.CRITICAL,
                details={"violations": claim_violations},
            )
        )
        if not safe_claims:
            quarantine_reasons.extend(claim_violations)

        # 6. Virtual presenter disclosure
        has_disclosure = any(pat.search(script.call_to_action) for pat in cls.DISCLOSURE_PATTERNS)
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="presenter_disclosure",
                passed=has_disclosure,
                severity=CheckSeverity.CRITICAL,
                details={"has_disclosure": has_disclosure},
            )
        )
        if not has_disclosure:
            quarantine_reasons.append("Script CTA lacks mandatory disclosure identifying the presenter as virtual/AI.")

        # 7. Sensational / misleading claims
        sensational_found = [
            pat.pattern for pat in cls.BANNED_SENSATIONAL_PATTERNS if pat.search(script.full_text)
        ]
        passed_sensational = len(sensational_found) == 0
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="sensational_or_misleading",
                passed=passed_sensational,
                severity=CheckSeverity.CRITICAL,
                details={"sensational_matches": sensational_found},
            )
        )
        if not passed_sensational:
            quarantine_reasons.append("Script contains misleading or sensationalist phrases.")

        # 8. Duplicate or excessive similarity check
        is_duplicate = False
        duplicate_id = None
        script_words = set(re.findall(r"[a-z0-9]{3,}", script.full_text.lower()))
        for prior in existing_scripts:
            if prior.id == script.id:
                continue
            prior_words = set(re.findall(r"[a-z0-9]{3,}", prior.full_text.lower()))
            if script_words and prior_words:
                similarity = len(script_words & prior_words) / len(script_words | prior_words)
                if similarity > 0.85:
                    is_duplicate = True
                    duplicate_id = prior.id
                    break

        passed_originality = not is_duplicate
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="originality_and_duplicates",
                passed=passed_originality,
                severity=CheckSeverity.CRITICAL,
                details={"is_duplicate": is_duplicate, "duplicate_of": duplicate_id},
            )
        )
        if not passed_originality:
            quarantine_reasons.append(f"Script exceeds 85% similarity with prior script {duplicate_id}.")

        # 9. Mock data vs Production Eligibility check
        is_mock_content = script.is_mock or (bool(sources) and any(s.is_mock for s in sources))
        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="production_eligibility",
                passed=not is_mock_content,
                severity=CheckSeverity.CRITICAL if not is_mock_content else CheckSeverity.INFO,
                details={
                    "is_mock": is_mock_content,
                    "production_ready": not is_mock_content,
                    "notice": "DEMO DATA: Synthetic test fixtures cannot enter production publishing." if is_mock_content else "Live researched content eligible for production gate.",
                },
            )
        )

        # 10. Evidence quality & level verification (Step 02.2)
        has_article_or_primary = any(
            s.evidence_level in (EvidenceLevel.ARTICLE, EvidenceLevel.PRIMARY_SOURCE, "article", "primary_source")
            for s in sources
        )
        has_primary = any(
            s.evidence_level in (EvidenceLevel.PRIMARY_SOURCE, "primary_source")
            for s in sources
        )
        has_rss_only = (
            bool(sources)
            and all(s.evidence_level in (EvidenceLevel.RSS_SNIPPET, "rss_snippet") for s in sources)
        )
        has_verified_claims = any(
            c.verification_status == VerificationStatus.VERIFIED for c in verified_claims
        )
        has_independent_or_primary_verified = any(
            c.verification_status == VerificationStatus.VERIFIED
            and _is_independently_corroborated_or_primary(c, list(sources))
            for c in verified_claims
        )
        claims_by_id = {c.id: c for c in verified_claims}
        mapped_claim_ids = sorted(
            {cid for a in getattr(script, "assertions", ()) for cid in a.claim_ids if cid}
            | set(getattr(script, "claim_mappings", ()))
        )
        uncorroborated_mapped_claims: list[str] = []
        if not is_mock_content:
            for cid in mapped_claim_ids:
                mc = claims_by_id.get(cid)
                if (
                    mc is None
                    or mc.verification_status != VerificationStatus.VERIFIED
                    or not _is_independently_corroborated_or_primary(mc, list(sources))
                ):
                    uncorroborated_mapped_claims.append(cid)
        has_conflicts = any(
            c.verification_status == VerificationStatus.CONFLICTING for c in verified_claims
        )
        paywalled_sources = [
            s.publisher for s in sources
            if "[ARTICLE RETRIEVAL PAYWALLED" in s.content_snippet or "[ARTICLE RETRIEVAL BLOCKED" in s.content_snippet
        ]

        passed_evidence_quality = True
        evidence_issues: list[str] = []

        if not is_mock_content:
            if not getattr(script, "assertions", None):
                passed_evidence_quality = False
                evidence_issues.append(
                    "Script lacks assertion-level provenance. Production approval blocked."
                )
            if has_rss_only or not has_article_or_primary:
                passed_evidence_quality = False
                evidence_issues.append(
                    "Script relies solely on discovery RSS snippets without retrieved article or primary source evidence. Production approval blocked."
                )
            if not has_verified_claims or not has_independent_or_primary_verified:
                passed_evidence_quality = False
                evidence_issues.append(
                    "Production approval requires at least one independently corroborated or primary-source verified factual claim; self-extracted single-source claims are insufficient."
                )
            if uncorroborated_mapped_claims:
                passed_evidence_quality = False
                evidence_issues.append(
                    "Mapped claim(s) lack independent corroboration or valid primary-source provenance "
                    f"({', '.join(uncorroborated_mapped_claims)}). Production approval blocked."
                )
            if has_conflicts:
                passed_evidence_quality = False
                evidence_issues.append(
                    "Conflicting evidence detected across sources. Production approval blocked until resolved."
                )
            if paywalled_sources and not has_article_or_primary:
                passed_evidence_quality = False
                evidence_issues.append(
                    f"Article retrieval was paywalled or access restricted for {', '.join(paywalled_sources)}; cannot verify content."
                )

        results.append(
            QualityCheckResult(
                id=f"chk-{uuid4().hex[:12]}",
                script_id=script.id,
                check_name="evidence_quality",
                passed=passed_evidence_quality,
                severity=CheckSeverity.CRITICAL if not is_mock_content else CheckSeverity.INFO,
                details={
                    "has_article_or_primary": has_article_or_primary,
                    "has_primary": has_primary,
                    "has_rss_only": has_rss_only,
                    "has_verified_claims": has_verified_claims,
                    "has_independent_or_primary_verified": has_independent_or_primary_verified,
                    "uncorroborated_mapped_claims": uncorroborated_mapped_claims,
                    "has_conflicts": has_conflicts,
                    "paywalled_sources": paywalled_sources,
                    "evidence_levels": [str(s.evidence_level) for s in sources],
                },
            )
        )
        if not passed_evidence_quality:
            quarantine_reasons.extend(evidence_issues)

        # 0. Honor generator quarantine if draft was already quarantined for insufficient verified evidence
        if script.status == ScriptStatus.QUARANTINED and script.quarantine_reasons:
            for reason in script.quarantine_reasons:
                if reason not in quarantine_reasons:
                    quarantine_reasons.append(reason)

        # Determine overall status:
        # If any quarantine reason exists -> QUARANTINED
        # Else if mock content -> DEMO_APPROVED (safe for testing/inspection, strictly blocked from production media rendering)
        # Else -> APPROVED (production ready)
        if quarantine_reasons:
            status = ScriptStatus.QUARANTINED
        elif is_mock_content:
            status = ScriptStatus.DEMO_APPROVED
        else:
            status = ScriptStatus.APPROVED

        return QualityGateSummary(status, results, quarantine_reasons, tuple(validated_assertions))
