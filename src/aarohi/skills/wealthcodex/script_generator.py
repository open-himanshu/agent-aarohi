"""Hinglish Roman-script generator, duration estimator and narrative structures."""
from __future__ import annotations

import ipaddress
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from typing import Protocol
from uuid import uuid4

from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    AssertionType,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptAssertion,
    ScriptStatus,
    TopicCandidate,
    VerificationStatus,
)
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine

logger = logging.getLogger("aarohi.wealthcodex.script_generator")

# Average speaking pace for concise Hinglish short-form narration:
# ~2.35 words per second (~140 words per minute).
WORDS_PER_SECOND = 2.35
MIN_DURATION_SEC = 45.0
MAX_DURATION_SEC = 60.0
OPTIMAL_MIN_WORDS = int(MIN_DURATION_SEC * WORDS_PER_SECOND)  # ~105 words
OPTIMAL_MAX_WORDS = int(MAX_DURATION_SEC * WORDS_PER_SECOND)  # ~141 words

DEFAULT_OLLAMA_MAX_BYTES = 262144  # 256 KB
LOCAL_OLLAMA_HOSTS = frozenset({"localhost", "localhost.localdomain"})


def validate_ollama_base_url(base_url: str) -> str:
    """Validate that Ollama base_url strictly targets a local loopback endpoint."""
    if not base_url or not isinstance(base_url, str):
        raise ValueError("Ollama base_url must be a non-empty string")
    cleaned = base_url.strip().rstrip("/")
    try:
        parsed = urllib.parse.urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid Ollama base_url {base_url!r}: {exc}") from exc

    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported Ollama URL scheme {parsed.scheme!r}; expected http or https")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Ollama base_url must not contain embedded credentials")

    hostname = (parsed.hostname or "").lower().strip().rstrip(".")
    if not hostname:
        raise ValueError(f"Ollama base_url {base_url!r} is missing a hostname")

    if hostname in LOCAL_OLLAMA_HOSTS:
        return cleaned

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError as exc:
        raise ValueError(
            f"Ollama base_url host {hostname!r} is prohibited; only local loopback hosts are permitted"
        ) from exc

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_loopback:
        raise ValueError(f"Ollama base_url IP {ip} is prohibited; only loopback addresses are permitted")
    return cleaned


def estimate_duration_seconds(text: str) -> float:
    """Calculate estimated spoken duration based on clean word count."""
    words = [w for w in text.split() if w.strip()]
    if not words:
        return 0.0
    return round(len(words) / WORDS_PER_SECOND, 1)


def _build_draft_assertion(
    script_id: str,
    section: str,
    assertion_text: str,
    base_type: AssertionType,
    primary_claim: FactualClaim,
    mapped_claim: FactualClaim | None = None,
) -> ScriptAssertion:
    """Create a NEEDS_REVIEW/UNVERIFIED draft assertion for a script section.

    Attaching ``claim_ids`` here does NOT imply semantic verification or approval.
    Verification and production eligibility are determined solely by
    ``ScriptQualityGate.run_all_checks()`` at gate time, not at draft creation.
    """
    effective_claim = mapped_claim
    effective_type = base_type

    if effective_claim is None and ClaimVerificationEngine.has_factual_premise(assertion_text):
        effective_type = AssertionType.FACTUAL if base_type == AssertionType.ANALYSIS else base_type
        effective_claim = primary_claim

    if effective_claim is not None:
        claim_ids = (effective_claim.id,)
        source_ids = (effective_claim.source_id,) if effective_claim.source_id else ()
        evidence_passages = (effective_claim.evidence_text,) if effective_claim.evidence_text else ()
    else:
        claim_ids = ()
        source_ids = ()
        evidence_passages = ()

    return ScriptAssertion(
        id=f"ast-{uuid4().hex[:10]}",
        script_id=script_id,
        section=section,
        assertion_text=assertion_text,
        assertion_type=effective_type,
        claim_ids=claim_ids,
        source_ids=source_ids,
        evidence_passages=evidence_passages,
        verification_status=VerificationStatus.UNVERIFIED,
        review_status=AssertionReviewStatus.NEEDS_REVIEW,
        unsupported_reasons=(),
    )


class ScriptGenerationProvider(Protocol):
    """Protocol for Hinglish script generation."""

    def generate(
        self,
        topic: TopicCandidate,
        sources: Sequence[ResearchSource],
        verified_claims: Sequence[FactualClaim],
    ) -> HinglishScript:
        """Produce a structured 5-part Hinglish script."""
        ...


class MockScriptGenerationProvider:
    """Deterministic, high-quality script generation without LLM dependencies."""

    def generate(
        self,
        topic: TopicCandidate,
        sources: Sequence[ResearchSource],
        verified_claims: Sequence[FactualClaim],
    ) -> HinglishScript:
        verified = [c for c in verified_claims if c.verification_status == VerificationStatus.VERIFIED]

        # If there are no verified claims, do not invent or fabricate unsupported facts
        if not verified:
            script_id = f"scr-{uuid4().hex[:12]}"
            quarantine_msg = (
                "Insufficient verified material to generate a grounded 45-60s script without fabricating unsupported facts."
            )
            hook = f"Research alert: {topic.title} par aur data janna zaroori hai."
            setup = "Factual data abhi independent sources se corroborate nahi hua hai."
            core_insight = "Analysis ke mutabiq unverified claims par narrative build nahi kiya ja sakta."
            takeaway = "Additional credible reporting aane tak presentation pending rahegi."
            call_to_action = (
                "Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!"
            )
            full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{call_to_action}"
            word_count = len(full_text.split())
            duration = estimate_duration_seconds(full_text)
            return HinglishScript(
                id=script_id,
                topic_id=topic.id,
                version=1,
                hook=hook,
                setup=setup,
                core_insight=core_insight,
                takeaway=takeaway,
                call_to_action=call_to_action,
                full_text=full_text,
                word_count=word_count,
                estimated_duration_sec=duration,
                language="hinglish_roman",
                status=ScriptStatus.QUARANTINED,
                quarantine_reasons=(quarantine_msg,),
                is_mock=topic.is_mock,
                claim_mappings=(),
                assertions=(),
            )

        script_id = f"scr-{uuid4().hex[:12]}"
        primary_claim = verified[0]
        secondary_claim = verified[1] if len(verified) > 1 else None
        cat_label = topic.category.value.replace("_", " ")

        hook = (
            f"Namaste! Aaj hum {cat_label} category ke ek mahatvapurna vishay par "
            "verified facts ko seedhe samajhne ja rahe hain."
        )
        setup = (
            f"Verified record ke mutabiq: {primary_claim.claim_text}. "
            "Yeh documented jankari seedhe prastut hai."
        )

        if secondary_claim:
            core_insight = (
                f"Doosre verified record mein yeh darj hai: {secondary_claim.claim_text}. "
                "Isse sandarbh saaf hota hai."
            )
            core_mapped_claim = secondary_claim
        else:
            core_insight = (
                f"Mukhya point dobara dekhein: {primary_claim.claim_text}. "
                "Bina atirikt praman ke hum koi naya daava nahi jod rahe hain."
            )
            core_mapped_claim = primary_claim

        takeaway = (
            "Mukhya seekh yahi hai ki kisi bhi khabar par bharosa karne se pehle "
            "mool source ko check karna sabse zaroori hota hai."
        )

        call_to_action = (
            "Aapke vichar comments mein batayein. "
            "Main hoon Aarohi, aapki AI presenter. Verified updates ke liye WealthCodeX ko follow karein!"
        )

        full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{call_to_action}"
        word_count = len(full_text.split())
        duration = estimate_duration_seconds(full_text)

        ast_hook = _build_draft_assertion(
            script_id=script_id,
            section="hook",
            assertion_text=hook,
            base_type=AssertionType.PRESENTATION,
            primary_claim=primary_claim,
            mapped_claim=None,
        )
        ast_setup = _build_draft_assertion(
            script_id=script_id,
            section="setup",
            assertion_text=setup,
            base_type=AssertionType.FACTUAL,
            primary_claim=primary_claim,
            mapped_claim=primary_claim,
        )
        ast_core = _build_draft_assertion(
            script_id=script_id,
            section="core_insight",
            assertion_text=core_insight,
            base_type=AssertionType.FACTUAL,
            primary_claim=primary_claim,
            mapped_claim=core_mapped_claim,
        )
        ast_takeaway = _build_draft_assertion(
            script_id=script_id,
            section="takeaway",
            assertion_text=takeaway,
            base_type=AssertionType.ANALYSIS,
            primary_claim=primary_claim,
            mapped_claim=None,
        )
        ast_cta = _build_draft_assertion(
            script_id=script_id,
            section="call_to_action",
            assertion_text=call_to_action,
            base_type=AssertionType.PRESENTATION,
            primary_claim=primary_claim,
            mapped_claim=None,
        )

        assertions = (ast_hook, ast_setup, ast_core, ast_takeaway, ast_cta)
        claim_mappings = tuple(sorted({cid for a in assertions for cid in a.claim_ids if cid}))

        return HinglishScript(
            id=script_id,
            topic_id=topic.id,
            version=1,
            hook=hook,
            setup=setup,
            core_insight=core_insight,
            takeaway=takeaway,
            call_to_action=call_to_action,
            full_text=full_text,
            word_count=word_count,
            estimated_duration_sec=duration,
            language="hinglish_roman",
            status=ScriptStatus.DRAFT,
            quarantine_reasons=(),
            is_mock=topic.is_mock,
            claim_mappings=claim_mappings,
            assertions=assertions,
        )


class OllamaScriptGenerationProvider:
    """Local Ollama-powered generator with fallback to deterministic generation."""

    def __init__(
        self,
        model: str = "qwen3:4b",
        base_url: str = "http://127.0.0.1:11434",
        fallback: ScriptGenerationProvider | None = None,
        timeout: float = 30.0,
        max_bytes: int = DEFAULT_OLLAMA_MAX_BYTES,
    ):
        if timeout <= 0:
            raise ValueError("Ollama timeout must be positive")
        if max_bytes <= 0:
            raise ValueError("Ollama max_bytes must be positive")
        self.model = model
        self.base_url = validate_ollama_base_url(base_url)
        self.fallback = fallback or MockScriptGenerationProvider()
        self.timeout = float(timeout)
        self.max_bytes = int(max_bytes)

    def generate(
        self,
        topic: TopicCandidate,
        sources: Sequence[ResearchSource],
        verified_claims: Sequence[FactualClaim],
    ) -> HinglishScript:
        verified = [c for c in verified_claims if c.verification_status == VerificationStatus.VERIFIED]
        if not verified:
            return self.fallback.generate(topic, sources, verified_claims)

        claims_summary = "\n".join(
            f"- [{c.verification_status.value}] {c.claim_text}" for c in verified[:5]
        )

        prompt = (
            f"You are Aarohi, a professional fictional female AI presenter for WealthCodeX.\n"
            f"Write a 45 to 60 seconds video script in natural, engaging Roman-script Hinglish (Hindi words in English alphabet).\n"
            f"TOPIC: {topic.title}\n"
            f"CATEGORY: {topic.category.value}\n"
            f"VERIFIED FACTS & CLAIMS:\n{claims_summary}\n\n"
            f"STRICT RULES:\n"
            f"1. Total word count must be between 110 and 135 words so spoken duration is 45-60 seconds.\n"
            f"2. Never fabricate new numbers or statistics. Only use numbers from verified facts.\n"
            f"3. Must strictly output valid JSON with keys: hook, setup, core_insight, takeaway, call_to_action.\n"
            f"4. The call_to_action must include: 'Main hoon Aarohi, aapki AI presenter. Daily smart insights ke liye WealthCodeX ko follow karein!'"
        )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a professional documentary scriptwriter. Output JSON only."},
                {"role": "user", "content": prompt},
            ],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.4},
        }

        try:
            safe_base_url = validate_ollama_base_url(self.base_url)
            req = urllib.request.Request(
                f"{safe_base_url}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read(self.max_bytes + 1)
            if len(raw_bytes) > self.max_bytes:
                raise ValueError(f"Ollama response exceeded max byte limit ({self.max_bytes})")
            data = json.loads(raw_bytes.decode("utf-8", errors="strict"))
            if not isinstance(data, dict):
                raise TypeError("Ollama response JSON payload must be an object")
            message = data.get("message", {})
            if not isinstance(message, dict):
                raise TypeError("Ollama response message field must be an object")
            content = message.get("content", "")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Ollama response missing JSON message content")
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise TypeError("Ollama script JSON content must be an object")

            hook = parsed.get("hook", "").strip()
            setup = parsed.get("setup", "").strip()
            core_insight = parsed.get("core_insight", "").strip()
            takeaway = parsed.get("takeaway", "").strip()
            call_to_action = parsed.get("call_to_action", "").strip()

            if not (hook and setup and core_insight and takeaway and call_to_action):
                raise ValueError("Ollama response missing required narrative sections")

            full_text = f"{hook}\n\n{setup}\n\n{core_insight}\n\n{takeaway}\n\n{call_to_action}"
            word_count = len(full_text.split())
            duration = estimate_duration_seconds(full_text)
            script_id = f"scr-{uuid4().hex[:12]}"

            primary_claim = verified[0]
            secondary_claim = verified[1] if len(verified) > 1 else None

            ast_hook = _build_draft_assertion(
                script_id=script_id,
                section="hook",
                assertion_text=hook,
                base_type=AssertionType.PRESENTATION,
                primary_claim=primary_claim,
                mapped_claim=None,
            )
            ast_setup = _build_draft_assertion(
                script_id=script_id,
                section="setup",
                assertion_text=setup,
                base_type=AssertionType.FACTUAL,
                primary_claim=primary_claim,
                mapped_claim=primary_claim,
            )
            ast_core = _build_draft_assertion(
                script_id=script_id,
                section="core_insight",
                assertion_text=core_insight,
                base_type=AssertionType.FACTUAL if secondary_claim else AssertionType.ANALYSIS,
                primary_claim=primary_claim,
                mapped_claim=secondary_claim,
            )
            ast_takeaway = _build_draft_assertion(
                script_id=script_id,
                section="takeaway",
                assertion_text=takeaway,
                base_type=AssertionType.ANALYSIS,
                primary_claim=primary_claim,
                mapped_claim=None,
            )
            ast_cta = _build_draft_assertion(
                script_id=script_id,
                section="call_to_action",
                assertion_text=call_to_action,
                base_type=AssertionType.PRESENTATION,
                primary_claim=primary_claim,
                mapped_claim=None,
            )

            assertions = (ast_hook, ast_setup, ast_core, ast_takeaway, ast_cta)
            claim_mappings = tuple(sorted({cid for a in assertions for cid in a.claim_ids if cid}))

            return HinglishScript(
                id=script_id,
                topic_id=topic.id,
                version=1,
                hook=hook,
                setup=setup,
                core_insight=core_insight,
                takeaway=takeaway,
                call_to_action=call_to_action,
                full_text=full_text,
                word_count=word_count,
                estimated_duration_sec=duration,
                language="hinglish_roman",
                status=ScriptStatus.DRAFT,
                quarantine_reasons=(),
                is_mock=topic.is_mock,
                claim_mappings=claim_mappings,
                assertions=assertions,
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, TypeError, AttributeError, OSError) as exc:
            logger.info("Ollama script generation unavailable (%s). Using deterministic fallback.", exc)
            return self.fallback.generate(topic, sources, verified_claims)
