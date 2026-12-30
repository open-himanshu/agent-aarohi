"""Conservative memory capture and task-context assembly policy."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from aarohi.memory.store import MemoryStore

_EXPLICIT_PREFIX = re.compile(
    r"^\s*(?:please\s+)?(?:remember(?:\s+that)?|keep\s+in\s+mind(?:\s+that)?|yaad\s+rakhna|yaad\s+rakhiye|yaad\s+rakho)[:,]?\s+",
    re.IGNORECASE,
)


class MemoryManager:
    """Curate only explicit memory requests and assemble bounded task context."""

    def __init__(self, store: MemoryStore):
        self.store = store

    def capture_explicit(self, statement: str, *, source: str = "explicit user request", scope: str = "global") -> dict:
        match = _EXPLICIT_PREFIX.match(statement)
        if not match:
            return {"status": "ignored", "reason": "No explicit remember instruction detected"}
        content = statement[match.end():].strip()
        if not content:
            return {"status": "ignored", "reason": "Memory statement is empty"}
        lowered = content.lower()
        category = "preference" if any(word in lowered for word in ("prefer", "always", "never", "likes", "dislikes", "pasand", "hamesha", "kabhi nahi")) else "decision" if any(word in lowered for word in ("decided", "decision", "will use", "locked", "final", "decide", "use karenge")) else "fact"
        return self.store.curate(
            content, category=category, scope=scope, source=source,
            confidence=1.0, confirmed=True,
        )

    @staticmethod
    def _freshness(item: dict, *, now: datetime) -> dict[str, object]:
        """Classify memory age without silently treating old facts as current."""
        thresholds = {"preference": 365, "decision": 180, "fact": 90}
        threshold = thresholds.get(str(item.get("category", "fact")).lower(), 90)
        try:
            updated = datetime.fromisoformat(str(item["updated_at"]))
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=UTC)
            age_days = max(0, (now - updated.astimezone(UTC)).days)
        except (KeyError, TypeError, ValueError):
            return {
                "age_days": None, "freshness": "unknown",
                "evidence_status": "reconfirmation_required",
            }
        if age_days > threshold:
            freshness = "stale"
            evidence_status = "historical_only_reconfirm_before_relying"
        elif age_days > threshold // 2:
            freshness = "aging"
            evidence_status = "confirmed_but_may_be_outdated"
        else:
            freshness = "current"
            evidence_status = "confirmed_current"
        return {"age_days": age_days, "freshness": freshness, "evidence_status": evidence_status}

    def build_context(
        self, query: str, *, scope: str | None = None, limit: int = 5, max_chars: int = 4000,
    ) -> list[dict]:
        """Build relevance-ranked context with confirmation, freshness and conflict labels.

        The character budget covers the complete serialised context, including metadata
        and possible-conflict annotations, rather than only the memory text.
        """
        if limit < 1 or limit > 20:
            raise ValueError("context limit must be between 1 and 20")
        if max_chars < 100 or max_chars > 20000:
            raise ValueError("max_chars must be between 100 and 20000")
        results = self.store.search(query, scope=scope, confirmed_only=True, limit=limit * 3)
        query_terms = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
        selected: list[dict] = []
        now = datetime.now(UTC)
        for item in results:
            terms = set(re.findall(r"[a-z0-9]{2,}", item["content"].lower()))
            overlap = len(query_terms & terms)
            if query_terms and overlap < min(2, len(query_terms)):
                continue
            freshness = self._freshness(item, now=now)
            excerpt = {
                key: item[key] for key in (
                    "id", "content", "category", "scope", "source", "confidence", "confirmed", "updated_at"
                )
            }
            excerpt.update(freshness)
            conflicts = self.store.find_conflicts(
                item["content"], category=item["category"], scope=item["scope"],
                threshold=0.6, limit=4,
            )
            possible = []
            for candidate in conflicts:
                if candidate["id"] == item["id"] or not candidate["confirmed"]:
                    continue
                candidate_excerpt = {
                    key: candidate[key] for key in (
                        "id", "content", "source", "updated_at", "confidence", "confirmed"
                    )
                }
                candidate_excerpt.update(self._freshness(candidate, now=now))
                candidate_excerpt["conflict_status"] = "possible_conflict_candidate_not_verified"
                possible.append(candidate_excerpt)
            excerpt["possible_conflicts"] = possible
            if possible:
                excerpt["conflict_note"] = (
                    "Lexical overlap only: these records may conflict but no contradiction has been verified. "
                    "Do not choose one without user confirmation."
                )
            tentative = [*selected, excerpt]
            encoded_size = len(json.dumps(tentative, ensure_ascii=False, separators=(",", ":")))
            if encoded_size > max_chars:
                continue
            selected.append(excerpt)
            if len(selected) >= limit:
                break
        return selected
