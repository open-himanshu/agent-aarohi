"""WealthCodeX editorial service, SQLite persistence and daily workflow coordinator."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

from aarohi.database import connect, transaction
from aarohi.skills.wealthcodex.article_retriever import (
    ArticleContentRetriever,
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
    TopicStatus,
    VerificationStatus,
    normalize_evidence_level,
)
from aarohi.skills.wealthcodex.providers import (
    MockTopicResearchProvider,
    RollingCategoryDistributor,
    TopicResearchProvider,
)
from aarohi.skills.wealthcodex.quality_gates import ScriptQualityGate
from aarohi.skills.wealthcodex.script_generator import (
    MockScriptGenerationProvider,
    ScriptGenerationProvider,
)
from aarohi.skills.wealthcodex.verification import ClaimVerificationEngine

logger = logging.getLogger("aarohi.wealthcodex.service")

_EVIDENCE_LEVEL_RANK: dict[str, int] = {
    EvidenceLevel.MOCK_FIXTURE.value: 0,
    EvidenceLevel.RSS_SNIPPET.value: 1,
    EvidenceLevel.ARTICLE.value: 2,
    EvidenceLevel.PRIMARY_SOURCE.value: 3,
}


def _evidence_level_rank(level: EvidenceLevel | str | None) -> int:
    return _EVIDENCE_LEVEL_RANK.get(normalize_evidence_level(level).value, 1)


def _parse_str_enum[E: StrEnum](enum_cls: type[E], raw: Any, default: E) -> E:
    """Case-insensitive enum parser that fails conservatively to `default`."""
    if isinstance(raw, enum_cls):
        return raw
    cleaned = str(raw or "").strip().lower()
    if cleaned:
        for member in enum_cls:
            if member.value.lower() == cleaned:
                return member
    return default


def _parse_topic_category(raw: Any) -> TopicCategory:
    if isinstance(raw, TopicCategory):
        return raw
    try:
        return TopicCategory.from_str(str(raw or ""))
    except (ValueError, AttributeError):
        return TopicCategory.BUSINESS


def _parse_assertion_dict(raw: dict[str, Any]) -> ScriptAssertion:
    """Deserialize an assertion dict using fail-closed defaults for corrupted/missing fields."""
    return ScriptAssertion(
        id=raw["id"],
        script_id=raw["script_id"],
        section=raw["section"],
        assertion_text=raw["assertion_text"],
        assertion_type=_parse_str_enum(AssertionType, raw.get("assertion_type"), AssertionType.FACTUAL),
        claim_ids=tuple(raw.get("claim_ids", ())),
        source_ids=tuple(raw.get("source_ids", ())),
        evidence_passages=tuple(raw.get("evidence_passages", ())),
        verification_status=_parse_str_enum(
            VerificationStatus, raw.get("verification_status"), VerificationStatus.UNVERIFIED
        ),
        review_status=_parse_str_enum(
            AssertionReviewStatus, raw.get("review_status"), AssertionReviewStatus.NEEDS_REVIEW
        ),
        unsupported_reasons=tuple(raw.get("unsupported_reasons", ())),
    )


def _parse_json_tuple(raw: Any) -> tuple[Any, ...]:
    try:
        loaded = json.loads(raw) if raw else []
    except (TypeError, json.JSONDecodeError):
        return ()
    return tuple(loaded) if isinstance(loaded, list | tuple) else ()


def _parse_assertions_json(raw: Any) -> tuple[ScriptAssertion, ...]:
    try:
        raw_assertions = json.loads(raw) if raw else []
    except (TypeError, json.JSONDecodeError):
        return ()
    if not isinstance(raw_assertions, list):
        return ()
    parsed: list[ScriptAssertion] = []
    for item in raw_assertions:
        if not isinstance(item, dict):
            continue
        try:
            parsed.append(_parse_assertion_dict(item))
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(parsed)


class WealthCodeXService:
    """Core domain service for topic discovery, claim verification and script generation."""

    def __init__(
        self,
        database_path: str | Path,
        article_retriever: ArticleContentRetriever | None = None,
    ):
        self.database_path = Path(database_path)
        self.article_retriever = article_retriever or SafeArticleRetriever()

    @staticmethod
    def _row_to_topic(r: sqlite3.Row) -> TopicCandidate:
        return TopicCandidate(
            id=r["id"],
            title=r["title"],
            summary=r["summary"],
            category=_parse_topic_category(r["category"]),
            source_url=r["source_url"],
            published_at=r["published_at"],
            discovered_at=r["discovered_at"],
            relevance_score=r["relevance_score"],
            freshness_score=r["freshness_score"],
            dedup_hash=r["dedup_hash"],
            status=_parse_str_enum(TopicStatus, r["status"], TopicStatus.REJECTED),
            is_mock=bool(r["is_mock"]),
        )

    @staticmethod
    def _row_to_source(r: sqlite3.Row) -> ResearchSource:
        final_url = r["final_url"] if "final_url" in set(r.keys()) else None
        return ResearchSource(
            id=r["id"],
            topic_id=r["topic_id"],
            title=r["title"],
            url=r["url"],
            final_url=final_url,
            publisher=r["publisher"],
            published_at=r["published_at"],
            retrieved_at=r["retrieved_at"],
            content_snippet=r["content_snippet"],
            credibility_score=r["credibility_score"],
            is_mock=bool(r["is_mock"]),
            evidence_level=normalize_evidence_level(r["evidence_level"]),
        )

    @staticmethod
    def _row_to_script(r: sqlite3.Row) -> HinglishScript:
        return HinglishScript(
            id=r["id"],
            topic_id=r["topic_id"],
            version=r["version"],
            hook=r["hook"],
            setup=r["setup"],
            core_insight=r["core_insight"],
            takeaway=r["takeaway"],
            call_to_action=r["call_to_action"],
            full_text=r["full_text"],
            word_count=r["word_count"],
            estimated_duration_sec=r["estimated_duration_sec"],
            language=r["language"],
            status=_parse_str_enum(ScriptStatus, r["status"], ScriptStatus.QUARANTINED),
            quarantine_reasons=_parse_json_tuple(r["quarantine_reasons_json"]),
            is_mock=bool(r["is_mock"]),
            claim_mappings=_parse_json_tuple(r["claim_mappings_json"]),
            assertions=_parse_assertions_json(r["assertions_json"]),
        )

    def _audit(self, db, topic_id: str | None, event: str, details: dict[str, Any]) -> None:
        db.execute(
            "INSERT INTO audit_events (task_id, event, details, created_at) VALUES (?, ?, ?, ?)",
            (topic_id, f"wcx.{event}", json.dumps(details), datetime.now(UTC).isoformat()),
        )

    # -------------------------------------------------------------------------
    # Topic Discovery & Category Distribution
    # -------------------------------------------------------------------------

    def get_category_counts(self) -> dict[TopicCategory, int]:
        """Return counts of discovered and processed topics per category."""
        with connect(self.database_path) as db:
            rows = db.execute(
                "SELECT category, COUNT(*) as cnt FROM wcx_topics GROUP BY category"
            ).fetchall()
        counts: dict[TopicCategory, int] = {
            TopicCategory.GAMING: 0,
            TopicCategory.AI_TECH: 0,
            TopicCategory.BUSINESS: 0,
        }
        for row in rows:
            try:
                cat = TopicCategory(str(row["category"] or "").strip().lower())
                counts[cat] = int(row["cnt"])
            except ValueError:
                continue
        return counts

    def recommend_next_category(self) -> TopicCategory:
        counts = self.get_category_counts()
        return RollingCategoryDistributor.next_category(counts)

    def discover_topics(
        self,
        provider: TopicResearchProvider | None = None,
        category: TopicCategory | None = None,
        limit: int = 10,
    ) -> list[TopicCandidate]:
        """Discover candidate topics using the provided or default research provider."""
        active_provider = provider or MockTopicResearchProvider()
        target_category = category or self.recommend_next_category()
        candidates = active_provider.discover_topics(target_category, limit=limit)

        saved: list[TopicCandidate] = []
        now = datetime.now(UTC).isoformat()

        with transaction(self.database_path) as db:
            for c in candidates:
                # Idempotent insert on dedup_hash
                cursor = db.execute(
                    """INSERT OR IGNORE INTO wcx_topics (
                        id, title, summary, category, source_url, published_at,
                        discovered_at, relevance_score, freshness_score, dedup_hash,
                        is_mock, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        c.id, c.title, c.summary, c.category.value, c.source_url,
                        c.published_at, c.discovered_at, c.relevance_score,
                        c.freshness_score, c.dedup_hash, 1 if c.is_mock else 0,
                        c.status.value, now, now,
                    ),
                )
                if cursor.rowcount > 0:
                    saved.append(c)
                else:
                    # If duplicate, retrieve existing record
                    row = db.execute(
                        "SELECT * FROM wcx_topics WHERE dedup_hash=?", (c.dedup_hash,)
                    ).fetchone()
                    if row:
                        saved.append(self._row_to_topic(row))
            self._audit(db, None, "topics_discovered", {
                "provider": active_provider.name,
                "is_live": active_provider.is_live,
                "category": target_category.value,
                "count": len(saved),
            })
        return saved

    def get_topic(self, topic_id: str) -> TopicCandidate | None:
        with connect(self.database_path) as db:
            row = db.execute("SELECT * FROM wcx_topics WHERE id=?", (topic_id,)).fetchone()
        if not row:
            return None
        return self._row_to_topic(row)

    def list_topics(
        self,
        category: TopicCategory | None = None,
        status: TopicStatus | None = None,
        is_mock: bool | None = None,
        limit: int = 50,
    ) -> list[TopicCandidate]:
        query = "SELECT * FROM wcx_topics WHERE 1=1"
        params: list[Any] = []
        if category:
            query += " AND category=?"
            params.append(category.value)
        if status:
            query += " AND status=?"
            params.append(status.value)
        if is_mock is not None:
            query += " AND is_mock=?"
            params.append(1 if is_mock else 0)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with connect(self.database_path) as db:
            rows = db.execute(query, tuple(params)).fetchall()

        return [self._row_to_topic(r) for r in rows]

    def select_topic(self, topic_id: str) -> TopicCandidate:
        topic = self.get_topic(topic_id)
        if not topic:
            raise ValueError(f"Topic {topic_id!r} not found")
        now = datetime.now(UTC).isoformat()
        with transaction(self.database_path) as db:
            db.execute(
                "UPDATE wcx_topics SET status=?, updated_at=? WHERE id=?",
                (TopicStatus.SELECTED.value, now, topic_id),
            )
            self._audit(db, topic_id, "topic_selected", {"title": topic.title})
        return self.get_topic(topic_id)  # type: ignore[return-value]

    # -------------------------------------------------------------------------
    # Research & Claim Verification
    # -------------------------------------------------------------------------

    def research_topic(
        self,
        topic_id: str,
        provider: TopicResearchProvider | None = None,
        retriever: ArticleContentRetriever | None = None,
        limit: int = 5,
    ) -> tuple[list[ResearchSource], list[FactualClaim]]:
        topic = self.get_topic(topic_id)
        if not topic:
            raise ValueError(f"Topic {topic_id!r} not found")

        active_provider = provider or MockTopicResearchProvider()
        active_retriever = retriever or self.article_retriever
        fetched_sources = active_provider.fetch_sources(topic, limit=limit)
        now = datetime.now(UTC).isoformat()

        for s in fetched_sources:
            src_topic_id = s.topic_id.strip() if isinstance(s.topic_id, str) else ""
            if not src_topic_id or src_topic_id != topic_id:
                raise ValueError(
                    f"Research provider {getattr(active_provider, 'name', 'unknown')!r} returned source "
                    f"{s.id!r} with invalid or mismatched topic_id {s.topic_id!r} (expected {topic_id!r})."
                )

        # Step 02.2: Retrieve full article or primary source content for RSS discovery snippets
        resolved_sources: list[ResearchSource] = []
        has_primary_check = hasattr(active_retriever, "is_primary_source")
        for s in fetched_sources:
            is_origin_primary = bool(not s.is_mock and has_primary_check and active_retriever.is_primary_source(s.url))
            if not s.is_mock and s.evidence_level == EvidenceLevel.RSS_SNIPPET:
                res = active_retriever.retrieve(s.url, publisher=s.publisher)
                final_url = res.final_url or s.final_url
                if res.is_success:
                    content = res.content[:2000]
                    is_final_primary = (final_url is None) or (
                        has_primary_check and active_retriever.is_primary_source(final_url)
                    )
                    if res.evidence_level == EvidenceLevel.PRIMARY_SOURCE and is_origin_primary and is_final_primary:
                        resolved_level = EvidenceLevel.PRIMARY_SOURCE.value
                    elif res.evidence_level == EvidenceLevel.PRIMARY_SOURCE and not (
                        is_origin_primary and is_final_primary
                    ):
                        resolved_level = EvidenceLevel.ARTICLE.value
                    else:
                        resolved_level = res.evidence_level.value
                else:
                    content = (
                        f"{s.content_snippet} [ARTICLE RETRIEVAL {res.status.upper()}: "
                        f"{res.error_message or 'Content unavailable'}]"
                    )
                    resolved_level = EvidenceLevel.RSS_SNIPPET.value
                resolved_sources.append(
                    ResearchSource(
                        id=s.id,
                        topic_id=s.topic_id,
                        title=s.title,
                        url=s.url,
                        final_url=final_url,
                        publisher=s.publisher,
                        published_at=s.published_at,
                        retrieved_at=now,
                        content_snippet=content,
                        credibility_score=s.credibility_score,
                        is_mock=s.is_mock,
                        evidence_level=resolved_level,
                    )
                )
            elif is_origin_primary and (s.final_url is None or active_retriever.is_primary_source(s.final_url)):
                resolved_sources.append(
                    ResearchSource(
                        id=s.id,
                        topic_id=s.topic_id,
                        title=s.title,
                        url=s.url,
                        final_url=s.final_url,
                        publisher=s.publisher,
                        published_at=s.published_at,
                        retrieved_at=now,
                        content_snippet=s.content_snippet,
                        credibility_score=s.credibility_score,
                        is_mock=s.is_mock,
                        evidence_level=EvidenceLevel.PRIMARY_SOURCE.value,
                    )
                )
            else:
                resolved_sources.append(s)

        persisted_sources: list[ResearchSource] = []
        seen_source_ids: set[str] = set()
        with transaction(self.database_path) as db:
            for s in resolved_sources:
                s_level = normalize_evidence_level(s.evidence_level).value
                cursor = db.execute(
                    """INSERT OR IGNORE INTO wcx_sources (
                        id, topic_id, title, url, final_url, publisher, published_at,
                        retrieved_at, content_snippet, credibility_score,
                        is_mock, evidence_level, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        s.id, s.topic_id, s.title, s.url, s.final_url, s.publisher, s.published_at,
                        s.retrieved_at, s.content_snippet, s.credibility_score,
                        1 if s.is_mock else 0, s_level, now,
                    ),
                )
                if cursor.rowcount > 0:
                    persisted_source = s
                else:
                    existing_row = db.execute(
                        "SELECT * FROM wcx_sources WHERE topic_id=? AND url=?",
                        (s.topic_id, s.url),
                    ).fetchone()
                    if existing_row is None:
                        existing_row = db.execute(
                            "SELECT * FROM wcx_sources WHERE id=?",
                            (s.id,),
                        ).fetchone()
                    if existing_row is None:
                        continue

                    existing_final_url = (
                        existing_row["final_url"] if "final_url" in set(existing_row.keys()) else None
                    )
                    merged_final_url = s.final_url or existing_final_url
                    existing_rank = _evidence_level_rank(existing_row["evidence_level"])
                    new_rank = _evidence_level_rank(s_level)
                    should_refresh = (
                        (not s.is_mock and bool(existing_row["is_mock"]) and not topic.is_mock)
                        or (new_rank > existing_rank)
                        or (bool(s.final_url) and not existing_final_url and new_rank >= existing_rank)
                        or (
                            new_rank == existing_rank
                            and bool(s.content_snippet)
                            and len(s.content_snippet) > len(existing_row["content_snippet"] or "")
                        )
                    )
                    if should_refresh:
                        merged_credibility = max(
                            float(existing_row["credibility_score"]), s.credibility_score
                        )
                        db.execute(
                            """UPDATE wcx_sources
                            SET title=?, final_url=?, publisher=?, published_at=?, retrieved_at=?,
                                content_snippet=?, credibility_score=?, is_mock=?, evidence_level=?
                            WHERE id=?""",
                            (
                                s.title, merged_final_url, s.publisher, s.published_at, s.retrieved_at,
                                s.content_snippet, merged_credibility,
                                1 if s.is_mock else 0, s_level, existing_row["id"],
                            ),
                        )
                        persisted_source = ResearchSource(
                            id=existing_row["id"],
                            topic_id=existing_row["topic_id"],
                            title=s.title,
                            url=existing_row["url"],
                            final_url=merged_final_url,
                            publisher=s.publisher,
                            published_at=s.published_at,
                            retrieved_at=s.retrieved_at,
                            content_snippet=s.content_snippet,
                            credibility_score=merged_credibility,
                            is_mock=s.is_mock,
                            evidence_level=s_level,
                        )
                    else:
                        persisted_source = self._row_to_source(existing_row)

                if persisted_source.id not in seen_source_ids:
                    seen_source_ids.add(persisted_source.id)
                    persisted_sources.append(persisted_source)

            all_source_rows = db.execute(
                "SELECT * FROM wcx_sources WHERE topic_id=?", (topic_id,)
            ).fetchall()
            merged_sources_by_id: dict[str, ResearchSource] = {
                row["id"]: self._row_to_source(row) for row in all_source_rows
            }
            for ps in persisted_sources:
                merged_sources_by_id[ps.id] = ps
            verification_sources = list(merged_sources_by_id.values())

            # Extract and verify factual claims against canonical persisted DB sources
            extracted = ClaimVerificationEngine.extract_claims(topic, verification_sources)
            verified = ClaimVerificationEngine.verify_all(extracted, verification_sources)

            # Idempotent claim upsert by normalized claim_text so repeated runs do not duplicate or fail FKs
            existing_claim_rows = db.execute(
                "SELECT id, claim_text FROM wcx_claims WHERE topic_id=?", (topic_id,)
            ).fetchall()
            existing_claims_by_text: dict[str, str] = {
                str(r["claim_text"]).strip().lower(): str(r["id"])
                for r in existing_claim_rows
            }
            final_verified: list[FactualClaim] = []
            for c in verified:
                norm_text = c.claim_text.strip().lower()
                existing_cid = existing_claims_by_text.get(norm_text)
                if existing_cid:
                    db.execute(
                        """UPDATE wcx_claims
                        SET source_id=?, origin_source_id=?, claim_type=?, verification_status=?,
                            confidence=?, evidence_text=?, conflict_notes=?, is_mock=?, updated_at=?
                        WHERE id=?""",
                        (
                            c.source_id, c.origin_source_id, c.claim_type.value,
                            c.verification_status.value, c.confidence, c.evidence_text,
                            c.conflict_notes, 1 if c.is_mock else 0, now, existing_cid,
                        ),
                    )
                    final_verified.append(
                        FactualClaim(
                            id=existing_cid,
                            topic_id=c.topic_id,
                            source_id=c.source_id,
                            origin_source_id=c.origin_source_id,
                            claim_text=c.claim_text,
                            claim_type=c.claim_type,
                            verification_status=c.verification_status,
                            confidence=c.confidence,
                            evidence_text=c.evidence_text,
                            conflict_notes=c.conflict_notes,
                            is_mock=c.is_mock,
                        )
                    )
                else:
                    existing_claims_by_text[norm_text] = c.id
                    db.execute(
                        """INSERT INTO wcx_claims (
                            id, topic_id, source_id, origin_source_id, claim_text, claim_type,
                            verification_status, confidence, evidence_text, conflict_notes,
                            is_mock, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            c.id, c.topic_id, c.source_id, c.origin_source_id, c.claim_text, c.claim_type.value,
                            c.verification_status.value, c.confidence, c.evidence_text,
                            c.conflict_notes, 1 if c.is_mock else 0, now, now,
                        ),
                    )
                    final_verified.append(c)

            db.execute(
                "UPDATE wcx_topics SET status=?, updated_at=? WHERE id=?",
                (TopicStatus.RESEARCHED.value, now, topic_id),
            )
            self._audit(db, topic_id, "topic_researched", {
                "source_count": len(persisted_sources),
                "claim_count": len(final_verified),
                "verified_count": sum(1 for c in final_verified if c.verification_status == VerificationStatus.VERIFIED),
            })

        return persisted_sources, final_verified

    def get_sources_for_topic(self, topic_id: str) -> list[ResearchSource]:
        with connect(self.database_path) as db:
            rows = db.execute("SELECT * FROM wcx_sources WHERE topic_id=?", (topic_id,)).fetchall()
        return [self._row_to_source(r) for r in rows]

    def get_claims_for_topic(self, topic_id: str) -> list[FactualClaim]:
        with connect(self.database_path) as db:
            rows = db.execute("SELECT * FROM wcx_claims WHERE topic_id=?", (topic_id,)).fetchall()
        return [
            FactualClaim(
                id=r["id"],
                topic_id=r["topic_id"],
                source_id=r["source_id"],
                claim_text=r["claim_text"],
                claim_type=_parse_str_enum(ClaimType, r["claim_type"], ClaimType.UNCERTAIN),
                verification_status=_parse_str_enum(
                    VerificationStatus, r["verification_status"], VerificationStatus.UNVERIFIED
                ),
                confidence=r["confidence"],
                evidence_text=r["evidence_text"],
                conflict_notes=r["conflict_notes"],
                is_mock=bool(r["is_mock"]),
                origin_source_id=r["origin_source_id"],
            )
            for r in rows
        ]

    # -------------------------------------------------------------------------
    # Script Generation & Quality Gates
    # -------------------------------------------------------------------------

    def generate_script(
        self,
        topic_id: str,
        generator: ScriptGenerationProvider | None = None,
    ) -> tuple[HinglishScript, list[QualityCheckResult]]:
        topic = self.get_topic(topic_id)
        if not topic:
            raise ValueError(f"Topic {topic_id!r} not found")

        sources = self.get_sources_for_topic(topic_id)
        claims = self.get_claims_for_topic(topic_id)

        # If topic hasn't been researched yet, research it now
        if not sources or not claims:
            sources, claims = self.research_topic(topic_id)

        active_gen = generator or MockScriptGenerationProvider()
        draft = active_gen.generate(topic, sources, claims)

        # Retrieve existing scripts to check for duplicate/similarity
        existing_scripts = self.list_scripts()

        # Run rigorous quality gate checks
        gate_summary = ScriptQualityGate.run_all_checks(
            draft, sources, claims, existing_scripts
        )
        status = gate_summary[0]
        check_results = list(gate_summary[1])
        quarantine_reasons = list(gate_summary[2])

        # Never fall back to unvalidated draft.assertions. Persist only validated assertions.
        raw_validated = getattr(gate_summary, "validated_assertions", None)
        validated_assertions = tuple(
            a for a in (raw_validated or ()) if a.script_id == draft.id
        )

        if (draft.assertions and len(validated_assertions) != len(draft.assertions)) or (
            not draft.is_mock and not validated_assertions
        ):
            status = ScriptStatus.QUARANTINED
            missing_msg = (
                "Assertion validation returned missing or incomplete validated assertion records; script quarantined."
            )
            if missing_msg not in quarantine_reasons:
                quarantine_reasons.append(missing_msg)
            check_results.append(
                QualityCheckResult(
                    id=f"chk-{uuid4().hex[:12]}",
                    script_id=draft.id,
                    check_name="validated_assertion_presence",
                    passed=False,
                    severity=CheckSeverity.CRITICAL,
                    details={
                        "draft_assertion_count": len(draft.assertions),
                        "validated_assertion_count": len(validated_assertions),
                        "is_mock": draft.is_mock,
                    },
                )
            )

        now = datetime.now(UTC).isoformat()
        with transaction(self.database_path) as db:
            ver_row = db.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_ver FROM wcx_scripts WHERE topic_id=?",
                (topic_id,),
            ).fetchone()
            next_version = int(ver_row["max_ver"]) + 1 if ver_row else 1

            final_script = HinglishScript(
                id=draft.id,
                topic_id=draft.topic_id,
                version=next_version,
                hook=draft.hook,
                setup=draft.setup,
                core_insight=draft.core_insight,
                takeaway=draft.takeaway,
                call_to_action=draft.call_to_action,
                full_text=draft.full_text,
                word_count=draft.word_count,
                estimated_duration_sec=draft.estimated_duration_sec,
                language=draft.language,
                status=status,
                quarantine_reasons=tuple(quarantine_reasons),
                is_mock=draft.is_mock,
                claim_mappings=draft.claim_mappings,
                assertions=validated_assertions,
            )

            db.execute(
                """INSERT INTO wcx_scripts (
                    id, topic_id, version, hook, setup, core_insight, takeaway,
                    call_to_action, full_text, word_count, estimated_duration_sec,
                    language, status, quarantine_reasons_json, is_mock, claim_mappings_json,
                    assertions_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    final_script.id, final_script.topic_id, final_script.version,
                    final_script.hook, final_script.setup, final_script.core_insight,
                    final_script.takeaway, final_script.call_to_action, final_script.full_text,
                    final_script.word_count, final_script.estimated_duration_sec,
                    final_script.language, final_script.status.value,
                    json.dumps(list(final_script.quarantine_reasons)),
                    1 if final_script.is_mock else 0,
                    json.dumps(list(final_script.claim_mappings)),
                    json.dumps([a.to_dict() for a in final_script.assertions]),
                    now, now,
                ),
            )

            for ast in final_script.assertions:
                db.execute(
                    """INSERT INTO wcx_script_assertions (
                        id, script_id, section, assertion_text, assertion_type,
                        claim_ids_json, source_ids_json, evidence_passages_json,
                        verification_status, review_status, unsupported_reasons_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ast.id, ast.script_id, ast.section, ast.assertion_text, ast.assertion_type.value,
                        json.dumps(list(ast.claim_ids)), json.dumps(list(ast.source_ids)),
                        json.dumps(list(ast.evidence_passages)), ast.verification_status.value,
                        ast.review_status.value, json.dumps(list(ast.unsupported_reasons)), now,
                    ),
                )

            for chk in check_results:
                db.execute(
                    """INSERT INTO wcx_quality_checks (
                        id, script_id, check_name, passed, severity, details_json, checked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        chk.id, chk.script_id, chk.check_name, 1 if chk.passed else 0,
                        chk.severity.value, json.dumps(chk.details), now,
                    ),
                )

            db.execute(
                "UPDATE wcx_topics SET status=?, updated_at=? WHERE id=?",
                (TopicStatus.SCRIPTED.value, now, topic_id),
            )

            self._audit(db, topic_id, "script_generated", {
                "script_id": final_script.id,
                "status": final_script.status.value,
                "duration_sec": final_script.estimated_duration_sec,
                "quarantine_reasons": list(final_script.quarantine_reasons),
                "assertion_count": len(final_script.assertions),
            })

        return final_script, check_results

    def list_scripts(self, limit: int = 50) -> list[HinglishScript]:
        with connect(self.database_path) as db:
            rows = db.execute(
                "SELECT * FROM wcx_scripts ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_script(r) for r in rows]

    def get_script_by_topic(self, topic_id: str) -> HinglishScript | None:
        with connect(self.database_path) as db:
            row = db.execute(
                "SELECT * FROM wcx_scripts WHERE topic_id=? ORDER BY version DESC LIMIT 1",
                (topic_id,),
            ).fetchone()
        if not row:
            return None
        return self._row_to_script(row)

    def get_assertions_for_script(self, script_id: str) -> list[ScriptAssertion]:
        with connect(self.database_path) as db:
            rows = db.execute(
                "SELECT * FROM wcx_script_assertions WHERE script_id=? ORDER BY rowid ASC",
                (script_id,),
            ).fetchall()
        assertions: list[ScriptAssertion] = []
        for r in rows:
            assertions.append(
                ScriptAssertion(
                    id=r["id"],
                    script_id=r["script_id"],
                    section=r["section"],
                    assertion_text=r["assertion_text"],
                    assertion_type=_parse_str_enum(AssertionType, r["assertion_type"], AssertionType.FACTUAL),
                    claim_ids=_parse_json_tuple(r["claim_ids_json"]),
                    source_ids=_parse_json_tuple(r["source_ids_json"]),
                    evidence_passages=_parse_json_tuple(r["evidence_passages_json"]),
                    verification_status=_parse_str_enum(
                        VerificationStatus, r["verification_status"], VerificationStatus.UNVERIFIED
                    ),
                    review_status=_parse_str_enum(
                        AssertionReviewStatus, r["review_status"], AssertionReviewStatus.NEEDS_REVIEW
                    ),
                    unsupported_reasons=_parse_json_tuple(r["unsupported_reasons_json"]),
                )
            )
        return assertions

    def get_quality_checks_for_script(self, script_id: str) -> list[QualityCheckResult]:
        with connect(self.database_path) as db:
            rows = db.execute(
                "SELECT * FROM wcx_quality_checks WHERE script_id=?", (script_id,)
            ).fetchall()
        checks: list[QualityCheckResult] = []
        for r in rows:
            try:
                details = json.loads(r["details_json"])
            except (TypeError, json.JSONDecodeError):
                details = {}
            checks.append(
                QualityCheckResult(
                    id=r["id"],
                    script_id=r["script_id"],
                    check_name=r["check_name"],
                    passed=bool(r["passed"]),
                    severity=_parse_str_enum(CheckSeverity, r["severity"], CheckSeverity.CRITICAL),
                    details=details if isinstance(details, dict) else {},
                    checked_at=r["checked_at"],
                )
            )
        return checks

    # -------------------------------------------------------------------------
    # Comprehensive Inspection & One-Command Daily Dry-Run
    # -------------------------------------------------------------------------

    def inspect_content(self, identifier: str) -> dict[str, Any]:
        """Return full diagnostic inspection by topic ID or script ID."""
        topic = self.get_topic(identifier)
        script = None
        if topic:
            script = self.get_script_by_topic(topic.id)
        else:
            # Check if identifier is a script ID
            with connect(self.database_path) as db:
                row = db.execute("SELECT topic_id FROM wcx_scripts WHERE id=?", (identifier,)).fetchone()
            if row:
                topic = self.get_topic(row["topic_id"])
                script = self.get_script_by_topic(row["topic_id"])

        if not topic:
            raise ValueError(f"Content identifier {identifier!r} not found in WealthCodeX records")

        sources = self.get_sources_for_topic(topic.id)
        claims = self.get_claims_for_topic(topic.id)
        checks = self.get_quality_checks_for_script(script.id) if script else []

        is_mock = topic.is_mock
        production_eligible = bool(script and script.status == ScriptStatus.APPROVED and not is_mock)

        result: dict[str, Any] = {
            "topic": topic.to_dict(),
            "sources": [s.to_dict() for s in sources],
            "claims": [c.to_dict() for c in claims],
            "script": script.to_dict() if script else None,
            "quality_checks": [k.to_dict() for k in checks],
            "data_mode": "mock_demo" if is_mock else "live_research",
            "is_mock": is_mock,
            "production_eligible": production_eligible,
            "can_produce_media": production_eligible,
        }
        if is_mock:
            result["notice"] = "DEMO / TEST DATA: Derived from mock fixture. Strictly blocked from production publishing."
        return result

    def _pick_unprocessed_topic(self, candidates: Sequence[TopicCandidate]) -> TopicCandidate | None:
        for cand in candidates:
            if (
                cand.status not in (TopicStatus.REJECTED, TopicStatus.ARCHIVED)
                and self.get_script_by_topic(cand.id) is None
            ):
                return cand
        return None

    def run_daily_pipeline(
        self,
        category: TopicCategory | None = None,
        provider: TopicResearchProvider | None = None,
        script_provider: ScriptGenerationProvider | None = None,
        retriever: ArticleContentRetriever | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """End-to-end daily editorial pipeline: discovery -> research -> claims -> script -> quality gates.

        Note on dry_run semantics:
        - Persists editorial state (topics, sources, claims, scripts, quality checks, audit logs) to SQLite.
        - Never renders media or publishes externally.
        - Selects the next unprocessed candidate and remains idempotent across repeated invocations.
        """
        active_provider = provider or MockTopicResearchProvider()
        requested_category = category
        target_category = category or self.recommend_next_category()

        # Step 1: Discover topics & select the next unprocessed candidate
        candidates = self.discover_topics(active_provider, target_category, limit=5)
        selected_topic = self._pick_unprocessed_topic(candidates)

        if selected_topic is None:
            existing_in_cat = self.list_topics(category=target_category, limit=50)
            selected_topic = self._pick_unprocessed_topic(existing_in_cat)

        if selected_topic is None and requested_category is None:
            for fallback_cat in (TopicCategory.GAMING, TopicCategory.AI_TECH, TopicCategory.BUSINESS):
                if fallback_cat == target_category:
                    continue
                more_candidates = self.discover_topics(active_provider, fallback_cat, limit=5)
                picked = self._pick_unprocessed_topic(more_candidates) or self._pick_unprocessed_topic(
                    self.list_topics(category=fallback_cat, limit=50)
                )
                if picked is not None:
                    target_category = fallback_cat
                    candidates = more_candidates or candidates
                    selected_topic = picked
                    break

        if not candidates and selected_topic is None:
            return {
                "status": "failed",
                "error": f"No candidate topics available for category {target_category.value}",
            }

        already_processed = False
        if selected_topic is not None:
            if selected_topic.status == TopicStatus.DISCOVERED:
                selected_topic = self.select_topic(selected_topic.id)

            # Step 2: Research & Verify Claims
            sources, claims = self.research_topic(selected_topic.id, active_provider, retriever=retriever)

            # Step 3: Script generation & Quality Gate
            script, _ = self.generate_script(selected_topic.id, script_provider)
        else:
            # All available candidates already have persisted scripts -> reuse idempotently
            selected_topic = candidates[0]
            already_processed = True
            sources = self.get_sources_for_topic(selected_topic.id)
            claims = self.get_claims_for_topic(selected_topic.id)
            if not sources or not claims:
                sources, claims = self.research_topic(selected_topic.id, active_provider, retriever=retriever)
            existing_script = self.get_script_by_topic(selected_topic.id)
            if existing_script is None:
                script, _ = self.generate_script(selected_topic.id, script_provider)
                already_processed = False
            else:
                script = existing_script

        selected_topic = self.get_topic(selected_topic.id) or selected_topic
        is_mock = selected_topic.is_mock
        production_eligible = bool(script.status == ScriptStatus.APPROVED and not is_mock)

        if production_eligible:
            next_step = "Approved for production media rendering"
        elif script.status == ScriptStatus.DEMO_APPROVED:
            next_step = "Demo Approved (Mock fixture — Strictly blocked from production publishing)"
        else:
            next_step = "Quarantined (Blocked from media production)"

        result: dict[str, Any] = {
            "run_at": datetime.now(UTC).isoformat(),
            "dry_run": dry_run,
            "execution_mode": "phase2_editorial_dry_run" if dry_run else "phase2_editorial_only",
            "persists_to_sqlite": True,
            "media_rendered": False,
            "published": False,
            "dry_run_semantics": (
                "dry_run=True: Persists Phase 2 editorial records (topics, sources, claims, scripts, quality checks) "
                "to SQLite without media rendering or external publishing."
                if dry_run
                else "dry_run=False: Executes Phase 2 editorial pipeline and persists records to SQLite; "
                "Phase 3 media rendering and external publishing remain disabled."
            ),
            "already_processed": already_processed,
            "pipeline_action": "reused_existing" if already_processed else "created_new",
            "data_mode": "mock_demo" if is_mock else "live_research",
            "is_mock": is_mock,
            "category_distribution": {k.value: v for k, v in self.get_category_counts().items()},
            "target_category": target_category.value,
            "selected_topic": selected_topic.to_dict(),
            "candidate_count": len(candidates),
            "sources_count": len(sources),
            "claims_summary": {
                "total": len(claims),
                "verified": sum(1 for c in claims if c.verification_status == VerificationStatus.VERIFIED),
                "partially_verified": sum(1 for c in claims if c.verification_status == VerificationStatus.PARTIALLY_VERIFIED),
                "unverified": sum(1 for c in claims if c.verification_status == VerificationStatus.UNVERIFIED),
                "conflicting": sum(1 for c in claims if c.verification_status == VerificationStatus.CONFLICTING),
            },
            "script": script.to_dict(),
            "quality_gate_passed": script.status in (ScriptStatus.APPROVED, ScriptStatus.DEMO_APPROVED),
            "production_eligible": production_eligible,
            "can_produce_media": production_eligible,
            "quarantine_reasons": list(script.quarantine_reasons),
            "next_step": next_step,
        }
        if is_mock:
            result["notice"] = "DEMO / TEST DATA: Derived from mock fixture. Strictly blocked from production publishing."
        return result
