"""Data models, enums and domain contracts for WealthCodeX editorial workflow."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class TopicCategory(StrEnum):
    """Locked WealthCodeX content mix categories."""
    GAMING = "gaming"
    AI_TECH = "ai_tech"
    BUSINESS = "business"

    @classmethod
    def from_str(cls, value: str) -> TopicCategory:
        normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
        if normalized in ("gaming", "games", "game", "esports"):
            return cls.GAMING
        if normalized in ("ai_tech", "ai", "tech", "technology", "emerging_tech", "artificial_intelligence"):
            return cls.AI_TECH
        if normalized in ("business", "finance", "economics", "innovation", "startup"):
            return cls.BUSINESS
        raise ValueError(f"Unknown topic category: {value!r}. Must be gaming, ai_tech, or business.")


class TopicStatus(StrEnum):
    DISCOVERED = "discovered"
    SELECTED = "selected"
    RESEARCHED = "researched"
    SCRIPTED = "scripted"
    ARCHIVED = "archived"
    REJECTED = "rejected"


class ClaimType(StrEnum):
    """Classification of factual assertions."""
    FACT = "fact"
    STATISTIC = "statistic"
    ESTIMATE = "estimate"
    OPINION = "opinion"
    UNCERTAIN = "uncertain"


class VerificationStatus(StrEnum):
    """Claim and assertion verification status."""
    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTING = "CONFLICTING"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


class AssertionType(StrEnum):
    """Classification of script assertions."""
    FACTUAL = "factual"
    OPINION = "opinion"
    ANALYSIS = "analysis"
    SPECULATION = "speculation"
    PRESENTATION = "presentation"


class AssertionReviewStatus(StrEnum):
    """Review and gate state for an assertion."""
    APPROVED = "approved"
    NEEDS_REVIEW = "needs_review"
    QUARANTINED = "quarantined"


class ScriptStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    DEMO_APPROVED = "demo_approved"
    QUARANTINED = "quarantined"


class EvidenceLevel(StrEnum):
    """Hierarchy of evidence quality for source verification."""
    MOCK_FIXTURE = "mock_fixture"
    RSS_SNIPPET = "rss_snippet"
    ARTICLE = "article"
    PRIMARY_SOURCE = "primary_source"


class CheckSeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


def compute_dedup_hash(title: str, url: str | None = None) -> str:
    """Generate deterministic hash for duplicate detection."""
    normalized_title = " ".join(title.lower().strip().split())
    normalized_url = (url or "").lower().strip()
    raw = f"{normalized_title}|{normalized_url}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class TopicCandidate:
    id: str
    title: str
    summary: str
    category: TopicCategory
    source_url: str | None = None
    published_at: str | None = None
    discovered_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    relevance_score: float = 1.0
    freshness_score: float = 1.0
    dedup_hash: str = ""
    status: TopicStatus = TopicStatus.DISCOVERED
    is_mock: bool = False

    def __post_init__(self) -> None:
        if not self.dedup_hash:
            computed = compute_dedup_hash(self.title, self.source_url)
            object.__setattr__(self, "dedup_hash", computed)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["category"] = self.category.value
        result["status"] = self.status.value
        result["is_mock"] = self.is_mock
        return result


def normalize_evidence_level(value: EvidenceLevel | str | None) -> EvidenceLevel:
    """Normalize evidence level case/legacy aliases, failing conservatively to RSS_SNIPPET."""
    if isinstance(value, EvidenceLevel):
        return value
    cleaned = value.strip().lower() if isinstance(value, str) else ""
    if cleaned == "snippet":
        return EvidenceLevel.RSS_SNIPPET
    try:
        return EvidenceLevel(cleaned)
    except ValueError:
        return EvidenceLevel.RSS_SNIPPET


@dataclass(frozen=True, slots=True)
class ResearchSource:
    id: str
    topic_id: str
    title: str
    url: str
    publisher: str
    published_at: str | None = None
    retrieved_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    content_snippet: str = ""
    credibility_score: float = 1.0
    is_mock: bool = False
    evidence_level: EvidenceLevel | str = EvidenceLevel.RSS_SNIPPET
    final_url: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "evidence_level", normalize_evidence_level(self.evidence_level))

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["is_mock"] = self.is_mock
        result["evidence_level"] = str(self.evidence_level)
        result["final_url"] = self.final_url
        return result


@dataclass(frozen=True, slots=True)
class FactualClaim:
    id: str
    topic_id: str
    claim_text: str
    source_id: str | None = None
    claim_type: ClaimType = ClaimType.FACT
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = 0.0
    evidence_text: str = ""
    conflict_notes: str = ""
    is_mock: bool = False
    origin_source_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["claim_type"] = self.claim_type.value
        result["verification_status"] = self.verification_status.value
        result["is_mock"] = self.is_mock
        result["origin_source_id"] = self.origin_source_id
        return result


@dataclass(frozen=True, slots=True)
class ScriptAssertion:
    id: str
    script_id: str
    section: str  # "hook", "setup", "core_insight", "takeaway", "call_to_action"
    assertion_text: str
    assertion_type: AssertionType = AssertionType.FACTUAL
    claim_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    evidence_passages: tuple[str, ...] = ()
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    review_status: AssertionReviewStatus = AssertionReviewStatus.NEEDS_REVIEW
    unsupported_reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["assertion_type"] = self.assertion_type.value
        result["verification_status"] = self.verification_status.value
        result["review_status"] = self.review_status.value
        result["claim_ids"] = list(self.claim_ids)
        result["source_ids"] = list(self.source_ids)
        result["evidence_passages"] = list(self.evidence_passages)
        result["unsupported_reasons"] = list(self.unsupported_reasons)
        return result


@dataclass(frozen=True, slots=True)
class HinglishScript:
    id: str
    topic_id: str
    version: int
    hook: str
    setup: str
    core_insight: str
    takeaway: str
    call_to_action: str
    full_text: str
    word_count: int
    estimated_duration_sec: float
    language: str = "hinglish_roman"
    status: ScriptStatus = ScriptStatus.DRAFT
    quarantine_reasons: tuple[str, ...] = ()
    is_mock: bool = False
    claim_mappings: tuple[str, ...] = ()
    assertions: tuple[ScriptAssertion, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["status"] = self.status.value
        result["quarantine_reasons"] = list(self.quarantine_reasons)
        result["is_mock"] = self.is_mock
        result["claim_mappings"] = list(self.claim_mappings)
        result["assertions"] = [a.to_dict() for a in self.assertions]
        return result


@dataclass(frozen=True, slots=True)
class QualityCheckResult:
    id: str
    script_id: str
    check_name: str
    passed: bool
    severity: CheckSeverity
    details: dict[str, Any] = field(default_factory=dict)
    checked_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["severity"] = self.severity.value
        return result
