"""Topic research providers, source fetchers and rolling distribution managers."""
from __future__ import annotations

import html
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import ClassVar, Protocol
from uuid import uuid4

from aarohi.skills.wealthcodex.freshness import compute_freshness_score
from aarohi.skills.wealthcodex.models import (
    EvidenceLevel,
    ResearchSource,
    TopicCandidate,
    TopicCategory,
    TopicStatus,
)

logger = logging.getLogger("aarohi.wealthcodex.providers")


class TopicResearchProvider(Protocol):
    """Protocol for topic discovery and source retrieval."""
    name: str
    is_live: bool

    def discover_topics(
        self, category: TopicCategory | None = None, limit: int = 10
    ) -> list[TopicCandidate]:
        """Discover candidate topics, optionally filtered by category."""
        ...

    def fetch_sources(
        self, topic: TopicCandidate, limit: int = 5
    ) -> list[ResearchSource]:
        """Fetch supporting sources and excerpts for a candidate topic."""
        ...


class RollingCategoryDistributor:
    """Manages the 50% Gaming / 30% AI & Tech / 20% Business content mix targets.

    Calculates target quotas and selects the category with the highest current deficit.
    """

    TARGET_WEIGHTS: ClassVar[dict[TopicCategory, float]] = {
        TopicCategory.GAMING: 0.50,
        TopicCategory.AI_TECH: 0.30,
        TopicCategory.BUSINESS: 0.20,
    }

    @classmethod
    def next_category(cls, current_counts: dict[TopicCategory, int]) -> TopicCategory:
        """Return the category that is most underrepresented relative to targets."""
        total = sum(current_counts.values())
        if total == 0:
            return TopicCategory.GAMING  # Default initial target (50%)

        deficits: list[tuple[float, TopicCategory]] = []
        for cat, target_ratio in cls.TARGET_WEIGHTS.items():
            actual_count = current_counts.get(cat, 0)
            actual_ratio = actual_count / total
            deficit = target_ratio - actual_ratio
            deficits.append((deficit, cat))

        # Highest deficit first; break ties by target priority (Gaming > AI > Business)
        deficits.sort(key=lambda item: (-item[0], -cls.TARGET_WEIGHTS[item[1]]))
        return deficits[0][1]


class MockTopicResearchProvider:
    """Deterministic, offline test/demo provider with verified realistic fixtures."""

    name: str = "mock_research_provider"
    is_live: bool = False

    FIXTURES: ClassVar[list[dict[str, object]]] = [
        # Gaming (50%)
        {
            "id": "mock-gaming-1",
            "title": "Indian Gaming Market Crosses $3.8 Billion as Microtransactions Surge",
            "summary": "India's domestic mobile gaming sector grew 22% year-over-year, driven by localized multiplayer titles and small-ticket UPI microtransactions.",
            "category": TopicCategory.GAMING,
            "source_url": "https://example.com/reports/indian-gaming-2026",
            "published_at": "2026-11-20T08:00:00Z",
            "sources": [
                {
                    "title": "Lumikai Gaming Industry Annual Report 2026",
                    "url": "https://example.com/reports/indian-gaming-2026",
                    "publisher": "Lumikai Intelligence",
                    "published_at": "2026-11-20T08:00:00Z",
                    "content_snippet": "India's gaming revenue hit $3.8 billion in 2026, with in-app microtransactions accounting for 68% of total player spending via UPI.",
                    "credibility_score": 0.95,
                },
                {
                    "title": "TechCrunch Analysis: Casual Mobile Titles Dominate Tier-2 India",
                    "url": "https://example.com/techcrunch-tier2-gaming",
                    "publisher": "TechCrunch",
                    "published_at": "2026-11-21T10:30:00Z",
                    "content_snippet": "Active monthly gaming users in India reached 568 million, with vernacular voice chat becoming the primary engagement driver.",
                    "credibility_score": 0.90,
                },
            ],
        },
        {
            "id": "mock-gaming-2",
            "title": "AAA Studios Pivot to Hybrid Monetization as Development Budgets Exceed $250M",
            "summary": "Major game publishers are combining $70 base prices with optional cosmetic seasons to offset surging motion-capture and engine licensing expenses.",
            "category": TopicCategory.GAMING,
            "source_url": "https://example.com/gamasutra-aaa-budgets",
            "published_at": "2026-11-18T14:00:00Z",
            "sources": [
                {
                    "title": "Game Developer Insight: The $300 Million Blockbuster Dilemma",
                    "url": "https://example.com/gamasutra-aaa-budgets",
                    "publisher": "Game Developer",
                    "published_at": "2026-11-18T14:00:00Z",
                    "content_snippet": "Average AAA development cycles now span 6.2 years, necessitating live-service monetization to recoup initial development capital.",
                    "credibility_score": 0.92,
                },
            ],
        },
        # AI & Tech (30%)
        {
            "id": "mock-ai-1",
            "title": "On-Device SLMs Transform Budget Smartphones Without Cloud Latency",
            "summary": "New 3-billion-parameter small language models running natively on NPU hardware achieve sub-50ms inference for offline language translation.",
            "category": TopicCategory.AI_TECH,
            "source_url": "https://example.com/ieee-edge-slm-2026",
            "published_at": "2026-11-19T09:15:00Z",
            "sources": [
                {
                    "title": "IEEE Microprocessors Review: Edge NPU Breakthroughs",
                    "url": "https://example.com/ieee-edge-slm-2026",
                    "publisher": "IEEE Computer Society",
                    "published_at": "2026-11-19T09:15:00Z",
                    "content_snippet": "Quantized 3B models operating in INT4 precision consume less than 1.8 watts while processing 42 tokens per second on mobile NPUs.",
                    "credibility_score": 0.98,
                },
                {
                    "title": "MIT Technology Review: Privacy-First Personal Agents",
                    "url": "https://example.com/mit-tech-on-device-privacy",
                    "publisher": "MIT Technology Review",
                    "published_at": "2026-11-20T12:00:00Z",
                    "content_snippet": "Local on-device inference guarantees zero personal audio or telemetry leaves the physical device.",
                    "credibility_score": 0.94,
                },
            ],
        },
        # Business (20%)
        {
            "id": "mock-business-1",
            "title": "B2B SaaS Shifts from Seat Licenses to Outcome-Based Consumption Pricing",
            "summary": "Enterprise software buyers demand billing tied directly to measurable completed workflows rather than inactive employee seats.",
            "category": TopicCategory.BUSINESS,
            "source_url": "https://example.com/bessemer-cloud-report-2026",
            "published_at": "2026-11-17T11:00:00Z",
            "sources": [
                {
                    "title": "State of the Cloud 2026: Pricing Model Evolution",
                    "url": "https://example.com/bessemer-cloud-report-2026",
                    "publisher": "Bessemer Venture Partners",
                    "published_at": "2026-11-17T11:00:00Z",
                    "content_snippet": "Over 64% of top-performing SaaS businesses now utilize consumption or outcome-indexed pricing instead of fixed per-seat subscriptions.",
                    "credibility_score": 0.95,
                },
            ],
        },
    ]

    def discover_topics(
        self, category: TopicCategory | None = None, limit: int = 10
    ) -> list[TopicCandidate]:
        results: list[TopicCandidate] = []
        for fixture in self.FIXTURES:
            fixture_cat = fixture["category"]
            if category is not None and fixture_cat != category:
                continue
            results.append(
                TopicCandidate(
                    id=str(fixture["id"]),
                    title=str(fixture["title"]),
                    summary=str(fixture["summary"]),
                    category=TopicCategory(fixture_cat),
                    source_url=str(fixture.get("source_url") or ""),
                    published_at=str(fixture.get("published_at") or ""),
                    relevance_score=0.95,
                    freshness_score=compute_freshness_score(str(fixture.get("published_at") or ""), TopicCategory(fixture_cat)),
                    status=TopicStatus.DISCOVERED,
                    is_mock=True,
                )
            )
            if len(results) >= limit:
                break
        return results

    def fetch_sources(
        self, topic: TopicCandidate, limit: int = 5
    ) -> list[ResearchSource]:
        for fixture in self.FIXTURES:
            if fixture["id"] == topic.id or fixture["title"] == topic.title:
                sources: list[ResearchSource] = []
                for s in fixture.get("sources", []):  # type: ignore[union-attr]
                    sources.append(
                        ResearchSource(
                            id=f"src-{uuid4().hex[:12]}",
                            topic_id=topic.id,
                            title=str(s["title"]),
                            url=str(s["url"]),
                            publisher=str(s["publisher"]),
                            published_at=str(s.get("published_at") or ""),
                            content_snippet=str(s.get("content_snippet") or ""),
                            credibility_score=float(s.get("credibility_score", 1.0)),
                            is_mock=True,
                            evidence_level=EvidenceLevel.MOCK_FIXTURE.value,
                        )
                    )
                    if len(sources) >= limit:
                        break
                return sources
        # Generic fallback source if topic was not in default fixtures
        return [
            ResearchSource(
                id=f"src-{uuid4().hex[:12]}",
                topic_id=topic.id,
                title=f"Source review: {topic.title}",
                url=topic.source_url or f"https://verified.example.com/{topic.id}",
                publisher="Industry Intelligence",
                published_at=topic.published_at or datetime.now(UTC).isoformat(),
                content_snippet=topic.summary,
                credibility_score=0.90,
                is_mock=True,
                evidence_level=EvidenceLevel.MOCK_FIXTURE.value,
            )
        ]


class GoogleNewsRSSResearchProvider:
    """Live topic discovery and source fetching via unmetered public Google News RSS feeds."""

    name: str = "google_news_rss"
    is_live: bool = True

    CATEGORY_QUERIES: ClassVar[dict[TopicCategory, str]] = {
        TopicCategory.GAMING: "gaming industry economics OR esports business OR video game revenue",
        TopicCategory.AI_TECH: "artificial intelligence enterprise OR generative AI breakthrough OR AI hardware",
        TopicCategory.BUSINESS: "fintech innovation startup OR business economics venture funding",
    }

    TRUSTED_FEED_BASE_URL: ClassVar[str] = "https://news.google.com/rss/search"
    DEFAULT_MAX_RSS_BYTES: ClassVar[int] = 1048576  # 1 MB

    def __init__(
        self,
        timeout: float = 10.0,
        user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Aarohi/1.0",
        max_bytes: int = DEFAULT_MAX_RSS_BYTES,
        feed_base_url: str = TRUSTED_FEED_BASE_URL,
    ):
        if timeout <= 0:
            raise ValueError("RSS timeout must be positive")
        if max_bytes <= 0:
            raise ValueError("RSS max_bytes must be positive")
        cleaned_feed = feed_base_url.strip()
        if not self.is_trusted_feed_url(cleaned_feed):
            raise ValueError(
                f"Untrusted RSS endpoint {feed_base_url!r}; only https://news.google.com/rss endpoints are allowed"
            )
        self.timeout = float(timeout)
        self.headers = {"User-Agent": user_agent}
        self.max_bytes = int(max_bytes)
        self.feed_base_url = cleaned_feed

    @staticmethod
    def is_trusted_feed_url(url: str) -> bool:
        """Restrict RSS requests strictly to the trusted Google News HTTPS RSS endpoint."""
        if not url or not isinstance(url, str):
            return False
        try:
            parsed = urllib.parse.urlparse(url.strip())
            _ = parsed.port
        except ValueError:
            return False
        if parsed.scheme.lower() != "https":
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        if parsed.port not in (None, 443):
            return False
        hostname = (parsed.hostname or "").lower().strip().rstrip(".")
        return hostname == "news.google.com" and parsed.path.startswith("/rss")

    @staticmethod
    def is_valid_url(url: str) -> bool:
        """Validate URL scheme and ensure netloc is present."""
        if not url or not isinstance(url, str):
            return False
        parsed = urllib.parse.urlparse(url.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)

    def _fetch_rss_items(self, query: str, limit: int) -> list[dict[str, str]]:
        encoded_query = urllib.parse.quote_plus(query)
        url = f"{self.feed_base_url}?q={encoded_query}&hl=en-IN&gl=IN&ceid=IN:en"
        if not self.is_trusted_feed_url(url):
            raise ValueError(f"Refusing untrusted RSS feed request URL: {url!r}")
        req = urllib.request.Request(url, headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                resp_url = resp.geturl() if hasattr(resp, "geturl") else None
                if isinstance(resp_url, str) and resp_url.strip() and not self.is_trusted_feed_url(resp_url):
                    logger.warning("Rejected untrusted RSS redirect destination: %s", resp_url)
                    return []
                xml_data = resp.read(self.max_bytes + 1)
            if len(xml_data) > self.max_bytes:
                logger.warning(
                    "Google News RSS response exceeded maximum byte limit (%d bytes) for %r; rejecting payload",
                    self.max_bytes,
                    query,
                )
                return []
            if not xml_data or not xml_data.strip():
                logger.warning("Empty RSS response for %r", query)
                return []
            root = ET.fromstring(xml_data)
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError, ValueError) as exc:
            logger.warning("Failed to fetch Google News RSS for %r: %s", query, exc)
            return []

        items: list[dict[str, str]] = []
        for item in root.findall(".//item"):
            title_elem = item.find("title")
            link_elem = item.find("link")
            pub_date_elem = item.find("pubDate")
            source_elem = item.find("source")
            desc_elem = item.find("description")

            title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
            link = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
            pub_date = pub_date_elem.text.strip() if pub_date_elem is not None and pub_date_elem.text else ""
            source = source_elem.text.strip() if source_elem is not None and source_elem.text else "Google News"
            desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ""

            # Validate URL scheme and format
            if not self.is_valid_url(link):
                continue

            # Strip HTML tags, decode entities, and clean control characters
            clean_desc = re.sub(r"<[^>]+>", " ", desc).strip()
            clean_desc = html.unescape(clean_desc)
            clean_desc = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", clean_desc)
            clean_desc = " ".join(clean_desc.split())

            clean_title = html.unescape(title)
            clean_title = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", clean_title)
            clean_title = " ".join(clean_title.split())

            clean_source = html.unescape(source)

            if clean_title and link:
                items.append({
                    "title": clean_title,
                    "link": link,
                    "published_at": pub_date,
                    "source": clean_source,
                    "description": clean_desc,
                })
            if len(items) >= limit:
                break
        return items

    def discover_topics(
        self, category: TopicCategory | None = None, limit: int = 10
    ) -> list[TopicCandidate]:
        target_category = category or TopicCategory.GAMING
        query = self.CATEGORY_QUERIES.get(target_category, "technology and business")
        items = self._fetch_rss_items(query, limit)

        candidates: list[TopicCandidate] = []
        for item in items:
            title = item["title"]
            # Clean headline: remove publisher suffix like " - The Verge"
            if " - " in title:
                headline_part = title.rsplit(" - ", 1)[0].strip()
            else:
                headline_part = title

            summary = item["description"] if len(item["description"]) > 20 else headline_part
            candidate = TopicCandidate(
                id=f"gnews-{uuid4().hex[:12]}",
                title=headline_part,
                summary=summary[:500],
                category=target_category,
                source_url=item["link"],
                published_at=item["published_at"],
                relevance_score=0.90,
                freshness_score=compute_freshness_score(item["published_at"], target_category),
                status=TopicStatus.DISCOVERED,
            )
            candidates.append(candidate)
        return candidates

    def fetch_sources(
        self, topic: TopicCandidate, limit: int = 5
    ) -> list[ResearchSource]:
        # Search for sources directly confirming the topic headline
        items = self._fetch_rss_items(f'"{topic.title[:60]}"', limit)
        sources: list[ResearchSource] = []
        for item in items:
            sources.append(
                ResearchSource(
                    id=f"src-{uuid4().hex[:12]}",
                    topic_id=topic.id,
                    title=item["title"],
                    url=item["link"],
                    publisher=item["source"],
                    published_at=item["published_at"],
                    content_snippet=item["description"],
                    credibility_score=0.88,
                    is_mock=False,
                    evidence_level=EvidenceLevel.RSS_SNIPPET.value,
                )
            )

        # Ensure the primary topic source URL is preserved
        if not sources and topic.source_url:
            sources.append(
                ResearchSource(
                    id=f"src-{uuid4().hex[:12]}",
                    topic_id=topic.id,
                    title=topic.title,
                    url=topic.source_url,
                    publisher="Primary News Source",
                    published_at=topic.published_at,
                    content_snippet=topic.summary,
                    credibility_score=0.85,
                    is_mock=False,
                    evidence_level=EvidenceLevel.RSS_SNIPPET.value,
                )
            )
        return sources
