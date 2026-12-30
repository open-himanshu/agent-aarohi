"""Dynamic publication date parsing and category-calibrated freshness scoring."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Final

from aarohi.skills.wealthcodex.models import TopicCategory

logger = logging.getLogger("aarohi.wealthcodex.freshness")

# Standard date formats encountered in RSS feeds and article metadata
DATE_FORMATS: Final[tuple[str, ...]] = (
    "%a, %d %b %Y %H:%M:%S %Z",     # Tue, 10 Nov 2026 08:00:00 GMT
    "%a, %d %b %Y %H:%M:%S %z",     # Tue, 10 Nov 2026 08:00:00 +0530
    "%d %b %Y %H:%M:%S %Z",         # 10 Nov 2026 08:00:00 GMT
    "%Y-%m-%dT%H:%M:%SZ",           # 2026-11-20T08:00:00Z
    "%Y-%m-%dT%H:%M:%S%z",          # 2026-11-20T08:00:00+00:00
    "%Y-%m-%dT%H:%M:%S",            # 2026-11-20T08:00:00
    "%Y-%m-%d",                     # 2026-11-20
)


def parse_publication_date(date_str: str | None) -> datetime | None:
    """Parse a publication date string into a timezone-aware UTC datetime.

    Returns None if date_str is missing, empty, or cannot be parsed.
    """
    if not date_str or not date_str.strip():
        return None

    cleaned = date_str.strip()
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            else:
                dt = dt.astimezone(UTC)
            return dt
        except (ValueError, TypeError):
            continue

    if any(sep in cleaned for sep in ("-", "T", ":")):
        try:
            dt = datetime.fromisoformat(cleaned)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            else:
                dt = dt.astimezone(UTC)
            return dt
        except (ValueError, TypeError):
            pass

    logger.debug("Could not parse publication date string: %r", date_str)
    return None


def is_publication_date_known(date_str: str | None) -> bool:
    """Return True if the publication date string is present and valid."""
    return parse_publication_date(date_str) is not None


def compute_freshness_score(
    published_at: str | None,
    category: TopicCategory,
    reference_time: datetime | None = None,
) -> float:
    """Compute dynamic freshness score [0.0 to 1.0] based on actual age and category.

    Missing or unparseable dates return 0.0 (marked unknown; never invented).
    Category decay curves:
    - AI_TECH: Moves fastest; freshness decays quickly after 3-7 days.
    - GAMING & BUSINESS: Slightly longer freshness window up to 14 days.
    """
    dt = parse_publication_date(published_at)
    if dt is None:
        return 0.0

    ref = reference_time or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)

    delta = ref - dt
    age_days = max(0.0, delta.total_seconds() / 86400.0)

    if category == TopicCategory.AI_TECH:
        if age_days <= 1.0:
            return 1.0
        if age_days <= 3.0:
            return 0.85
        if age_days <= 7.0:
            return 0.65
        if age_days <= 14.0:
            return 0.40
        if age_days <= 30.0:
            return 0.15
        return 0.05

    if category == TopicCategory.GAMING:
        if age_days <= 1.0:
            return 1.0
        if age_days <= 3.0:
            return 0.90
        if age_days <= 7.0:
            return 0.75
        if age_days <= 14.0:
            return 0.50
        if age_days <= 30.0:
            return 0.20
        return 0.05

    # BUSINESS
    if age_days <= 1.0:
        return 1.0
    if age_days <= 3.0:
        return 0.90
    if age_days <= 7.0:
        return 0.75
    if age_days <= 14.0:
        return 0.50
    if age_days <= 30.0:
        return 0.25
    return 0.10
