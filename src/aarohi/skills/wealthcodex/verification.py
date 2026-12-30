"""Deterministic claim verification engine, source reconciliation and evidence audits."""
from __future__ import annotations

import ipaddress
import re
import unicodedata
import urllib.parse
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from aarohi.skills.wealthcodex.freshness import parse_publication_date
from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    AssertionType,
    ClaimType,
    EvidenceLevel,
    FactualClaim,
    HinglishScript,
    ResearchSource,
    ScriptAssertion,
    TopicCandidate,
    VerificationStatus,
)

_DNS_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_PUBLISHER_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_UNKNOWN_PUBLISHER_TOKENS: frozenset[str] = frozenset(
    {"unknown", "na", "n a", "none", "null", "anonymous", "unspecified", "missing"}
)

# Conservative list of well-known two-part public suffixes so distinct publishers
# sharing a second-level country registry (e.g., bbc.co.uk vs telegraph.co.uk) are
# not falsely collapsed, while subdomains of the same registrable domain still match.
_TWO_PART_PUBLIC_SUFFIXES: frozenset[str] = frozenset({
    "co.uk", "org.uk", "me.uk", "net.uk", "gov.uk", "ac.uk", "ltd.uk", "plc.uk", "nhs.uk", "sch.uk",
    "co.in", "org.in", "net.in", "gov.in", "nic.in", "ac.in", "edu.in", "res.in", "gen.in", "ind.in",
    "com.au", "net.au", "org.au", "edu.au", "gov.au", "asn.au", "id.au",
    "co.nz", "org.nz", "net.nz", "govt.nz", "ac.nz",
    "co.jp", "or.jp", "ne.jp", "ac.jp", "go.jp", "ed.jp", "gr.jp", "lg.jp",
    "com.sg", "org.sg", "gov.sg", "edu.sg", "net.sg",
    "com.hk", "org.hk", "gov.hk", "edu.hk", "net.hk",
    "com.cn", "org.cn", "gov.cn", "edu.cn", "net.cn",
    "com.tw", "org.tw", "gov.tw", "edu.tw", "net.tw",
    "co.kr", "or.kr", "go.kr", "ac.kr", "ne.kr",
    "com.my", "org.my", "gov.my", "edu.my", "net.my",
    "com.pk", "org.pk", "gov.pk", "edu.pk", "net.pk",
    "com.bd", "org.bd", "gov.bd", "edu.bd", "net.bd",
    "co.id", "or.id", "go.id", "ac.id", "web.id",
    "com.ph", "org.ph", "gov.ph", "edu.ph", "net.ph",
    "co.th", "or.th", "go.th", "ac.th",
    "com.vn", "org.vn", "gov.vn", "edu.vn",
    "co.il", "org.il", "gov.il", "ac.il", "net.il",
    "com.tr", "org.tr", "gov.tr", "edu.tr", "net.tr",
    "com.ae", "co.ae", "gov.ae", "org.ae",
    "com.sa", "gov.sa", "org.sa",
    "com.eg", "edu.eg", "gov.eg",
    "com.ua", "org.ua", "gov.ua",
    "com.ru", "org.ru",
    "com.br", "org.br", "gov.br", "net.br", "edu.br",
    "com.mx", "org.mx", "gob.mx", "edu.mx", "net.mx",
    "com.ar", "org.ar", "gov.ar",
    "com.co", "org.co", "gov.co",
    "co.za", "org.za", "gov.za", "ac.za", "net.za",
    "com.ng", "org.ng", "gov.ng", "edu.ng",
    "co.ke", "or.ke", "go.ke", "ac.ke",
    "gc.ca",
})


def _is_mock_source(source: ResearchSource) -> bool:
    """Return True if a source represents synthetic/mock fixture data."""
    return bool(source.is_mock) or source.evidence_level in (
        EvidenceLevel.MOCK_FIXTURE,
        "mock_fixture",
    )


def _normalize_publisher(publisher: str | None) -> str | None:
    """Safely normalize a publisher name for conservative duplicate detection.

    Returns ``None`` when the publisher is missing, blank, or an uninformative
    placeholder so missing metadata never establishes independence.
    """
    if not publisher or not isinstance(publisher, str):
        return None
    normalized = unicodedata.normalize("NFKC", publisher).strip().casefold()
    if not normalized:
        return None
    if normalized.startswith("www.") and len(normalized) > 4:
        normalized = normalized[4:]
    normalized = normalized.replace("'", "").replace("\u2019", "")
    normalized = _PUBLISHER_PUNCT_RE.sub(" ", normalized)
    tokens = normalized.split()
    if not tokens:
        return None
    if tokens[0] == "the" and len(tokens) > 1:
        tokens = tokens[1:]
    joined = " ".join(tokens)
    if joined in _UNKNOWN_PUBLISHER_TOKENS:
        return None
    return joined


def _extract_registrable_domain(url: str | None) -> str | None:
    """Conservatively extract the normalized registrable domain from an HTTP(S) URL.

    Returns ``None`` on missing, malformed, non-HTTP(S), IP-literal, userinfo-bearing,
    invalid-port, or single-label hosts so invalid URLs fail closed.
    """
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned:
        return None

    try:
        parsed = urllib.parse.urlparse(cleaned)
        _ = parsed.port
    except ValueError:
        return None

    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.username is not None or parsed.password is not None:
        return None

    raw_host = parsed.hostname
    if not raw_host:
        return None

    host = raw_host.strip().lower()
    host = host.removesuffix(".")
    if not host or ".." in host:
        return None

    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None

    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass

    labels = host.split(".")
    if len(labels) < 2:
        return None
    if any(not _DNS_LABEL_RE.match(label) for label in labels):
        return None
    tld = labels[-1]
    if tld.isdigit() or len(tld) < 2:
        return None

    if len(labels) > 2 and labels[0] == "www":
        labels = labels[1:]

    if len(labels) >= 2 and f"{labels[-2]}.{labels[-1]}" in _TWO_PART_PUBLIC_SUFFIXES:
        if len(labels) < 3:
            return None
        return ".".join(labels[-3:])

    return ".".join(labels[-2:])


def _sources_are_independent(
    origin_src: ResearchSource,
    corroborating_src: ResearchSource,
) -> bool:
    """Verify conservative publisher and registrable-domain independence.

    Missing or malformed publisher/URL metadata fails closed.
    Note: distinct publishers and domains do NOT guarantee editorial independence;
    cross-publisher syndication or wire-copied articles remain an unresolved limitation.
    """
    origin_pub = _normalize_publisher(origin_src.publisher)
    corr_pub = _normalize_publisher(corroborating_src.publisher)
    if origin_pub is None or corr_pub is None or origin_pub == corr_pub:
        return False

    origin_domain = _extract_registrable_domain(origin_src.url)
    corr_domain = _extract_registrable_domain(corroborating_src.url)
    if origin_domain is None or corr_domain is None:
        return False
    return origin_domain != corr_domain


def _is_independently_corroborated_or_primary(
    claim: FactualClaim,
    sources: Sequence[ResearchSource],
) -> bool:
    """Fail-closed check: a claim qualifies only if backed by a verified primary source OR
    independently corroborated by a source that is provably distinct from the origin.

    Rules — all conditions are strictly required; any missing or inconsistent value
    fails closed rather than defaulting to trust:

    Primary-source path (overrides independence requirement):
    - ``claim.source_id`` must resolve to an existing source record in ``sources``.
    - That source must have ``evidence_level == PRIMARY_SOURCE``.
    - That source must share the claim's ``topic_id``.
    - That source must not be mock data.

    Independent-corroboration path:
    - Both ``claim.source_id`` and ``claim.origin_source_id`` must be present and differ.
    - Both source records must exist in ``sources`` (origin *and* corroborator).
    - Both source records must share the claim's ``topic_id``.
    - Neither source (nor the claim) may be marked as mock data.
    - Both sources must have valid, distinct normalized publishers and registrable domains.

    Note: Distinct publishers and domains still do NOT prove editorial independence;
    cross-publisher syndication (e.g., two outlets republishing the same wire story)
    remains an unresolved limitation.
    """
    if claim.is_mock or not claim.topic_id:
        return False

    sources_by_id: dict[str, ResearchSource] = {s.id: s for s in sources}
    claim_topic = claim.topic_id

    if claim.source_id:
        src = sources_by_id.get(claim.source_id)
        if (
            src is not None
            and src.evidence_level in (EvidenceLevel.PRIMARY_SOURCE, "primary_source")
            and src.topic_id == claim_topic
            and not _is_mock_source(src)
        ):
            return True

    if not claim.source_id or not claim.origin_source_id:
        return False
    if claim.source_id == claim.origin_source_id:
        return False

    corroborating_src = sources_by_id.get(claim.source_id)
    origin_src = sources_by_id.get(claim.origin_source_id)
    if corroborating_src is None or origin_src is None:
        return False

    if corroborating_src.topic_id != claim_topic or origin_src.topic_id != claim_topic:
        return False

    if _is_mock_source(corroborating_src) or _is_mock_source(origin_src):
        return False

    return _sources_are_independent(origin_src, corroborating_src)


class ClaimVerificationEngine:
    """Deterministic verification gate for factual, statistical and technical claims.

    Guarantees that an LLM cannot self-certify ungrounded claims. Verification is
    anchored to explicit evidence text retrieved from validated sources.
    """

    STAT_PATTERN = re.compile(
        r"(\$?\d+(?:\.\d+)?\s*(?:billion|million|trillion|percent|%|years?|months?|fps|watts?|users?|subscribers?|inr|crore|lakh)?)",
        re.IGNORECASE,
    )

    ESTIMATE_TERMS = frozenset({
        "estimate", "estimated", "projected", "forecast", "expected", "predicts",
        "might", "could", "likely", "probably", "analysts believe", "approx", "approximately",
    })

    OPINION_TERMS = frozenset({
        "best", "worst", "game-changer", "revolutionary", "genius", "doomed",
        "failure", "masterpiece", "overrated", "underrated", "opinion",
    })

    STOPWORDS = frozenset({
        "the", "a", "an", "and", "or", "in", "on", "at", "to", "for", "with",
        "by", "as", "is", "was", "are", "were", "been", "has", "have", "had",
        "it", "its", "that", "this", "from", "into", "over", "after", "about",
    })

    REQUIRED_SCRIPT_SECTIONS: tuple[str, ...] = (
        "hook",
        "setup",
        "core_insight",
        "takeaway",
        "call_to_action",
    )

    _APOSTROPHE_TRANS = str.maketrans({
        "\u2018": "'",
        "\u2019": "'",
        "\u02bc": "'",
        "\u2032": "'",
        "`": "'",
        "\uff07": "'",
    })

    _DISCLAIMER_PHRASE_RE = re.compile(
        r"bina\s+atirikt\s+praman\s+ke\s+hum\s+koi\s+naya\s+daava\s+nahi\s+jod\s+rahe\s+hain[.!]?",
        re.IGNORECASE,
    )

    _EPISTEMIC_AFFIRMATION_RE = re.compile(
        r"\b(?:make\s+no\s+mistake|(?:there\s+is\s+|with\s+)?no\s+(?:doubt|wonder|question))\b",
        re.IGNORECASE,
    )

    _NO_CHANGE_RE = re.compile(
        r"\b(?:(?:made|make|making|with)\s+|there\s+(?:was|were|is)\s+)?no\s+(?:changes?|alterations?|revisions?)\b",
        re.IGNORECASE,
    )

    _STEADY_STATE_CLAIM_TERMS = frozenset({
        "unchanged", "steady", "flat", "intact", "unaffected", "unmoved",
    })

    _CLAUSE_SPLIT_RE = re.compile(
        r"(?<=[.!?])\s+|\n+|;\s*|,\s+"
        r"|\b(?:but|however|although|though|despite|whereas|while|even\s+though|even\s+with|lekin|parantu|magar|halanki)\b"
        r"|(?=\b(?:with\s+no|without)\b)",
        re.IGNORECASE,
    )

    _DEICTIC_CLAIM_REF_RE = re.compile(
        r"\b(?:this|that|the)\s+(?:report|claim|story|statement|figure|number|news|update)\b"
        r"|\b(?:yeh|is|woh)\s+(?:khabar|daava|report)\b",
        re.IGNORECASE,
    )

    NEGATION_TERMS = frozenset({
        "not", "never", "no", "neither", "nor", "none", "nothing", "nowhere",
        "cannot",
        "denied", "denies", "deny", "false", "untrue",
        "refuted", "refutes", "refute", "rejected", "rejects", "reject",
        "disputed", "dispute", "debunked", "debunk", "unfounded", "contrary", "incorrect",
        "nahi", "nahin", "naheen", "nhi", "mat",
        "galat", "jhoot", "jhooth", "jhuth", "jhoota", "jhootha",
        "khandan", "kharij", "inkar", "inkaar", "asvikar", "asweekar", "asatya",
    })

    EXPLICIT_DENIAL_TERMS = frozenset({
        "denied", "denies", "deny", "false", "untrue",
        "refuted", "refutes", "refute", "rejected", "rejects", "reject",
        "disputed", "dispute", "debunked", "debunk", "unfounded", "contrary", "incorrect",
        "galat", "jhoot", "jhooth", "jhuth", "jhoota", "jhootha",
        "khandan", "kharij", "inkar", "inkaar", "asvikar", "asweekar", "asatya",
    })

    REVERSAL_ACTION_TERMS = frozenset({
        "cancelled", "canceled", "cancel", "cancels",
        "withdrew", "withdrawn", "withdraw", "withdraws",
        "scrapped", "suspended", "halted", "revoked", "retracted", "refused",
        "fail", "fails", "failed", "failing", "radd",
    })

    EXPLICIT_DENIAL_AND_REVERSAL_TERMS = EXPLICIT_DENIAL_TERMS | REVERSAL_ACTION_TERMS

    REVERSAL_PHRASES = (
        "wapas le li",
        "wapas le liya",
        "wapas li",
        "wapas liya",
        "waapas le li",
        "waapas liya",
        "called off",
        "turned down",
        "put on hold",
    )

    INCREASE_TERMS = frozenset({
        "growth", "grew", "increased", "increase", "jumped", "surged",
        "rose", "rise", "gained", "gain", "profit", "profits", "up",
        "highest", "doubled", "expanded", "positive",
    })

    DECREASE_TERMS = frozenset({
        "drop", "dropped", "fell", "fall", "declined", "decline",
        "loss", "losses", "plunged", "slumped", "down", "lowest",
        "halved", "contracted", "negative",
    })

    SPECULATIVE_MARKERS = frozenset({
        "anumaan", "speculat", "ho sakta hai", "shayad", "possibly", "potential",
        "future estimate", "projected", "lagta hai", "maybe", "forecast", "could be",
        "expected to", "antariksha", "sambhavna", "andaza", "speculative", "speculation",
        "might", "predict", "estimate", "believe", "believes",
    })

    NEGATION_CONTRADICTIONS = (
        ("grew", "did not grow"),
        ("growth", "decline"),
        ("growth", "dropped"),
        ("growth", "collapsed"),
        ("increased", "decreased"),
        ("rose", "fell"),
        ("gain", "loss"),
        ("profit", "loss"),
        ("surpassed", "failed to reach"),
        ("success", "failure"),
        ("succeeded", "failed"),
    )

    NUMERIC_MAGNITUDE_WORDS = frozenset({
        "billion", "million", "trillion", "thousand", "hundred",
        "crore", "crores", "lakh", "lakhs", "percent", "percentage", "pct",
        "approx", "approximately", "nearly", "around", "total",
        "unit", "units", "number", "numbers", "figure", "figures",
    })

    GENERIC_FILLER_WORDS = frozenset({
        "market", "industry", "business", "company", "companies", "sector",
        "report", "reports", "reporting", "reported",
        "today", "news", "update", "updates", "story",
        "growth", "trend", "trends", "data", "point", "points",
        "year", "years", "time", "times", "future",
        "strategy", "revenue", "global", "national", "digital",
        "system", "systems", "model", "models", "world",
        "rules", "rulebook", "landscape", "dynamic", "sustainable",
        "focus", "execution", "habit", "competition", "analysts",
        "creators", "insights", "insight", "daily", "smart",
        "follow", "comments", "presenter", "video", "videos",
        "pehle", "andar", "bahar", "saaf", "baat", "chiz", "cheez",
    })

    FACTUAL_ACTION_TERMS = frozenset({
        "acquire", "acquired", "acquires", "acquisition",
        "bought", "purchased", "purchase",
        "sold", "selling", "merger", "merged",
        "launched", "launches", "launching",
        "shutdown", "banned", "bans", "blocked", "suspended", "restricted",
        "partnered", "signed",
        "invested", "investing", "funded", "funding", "raised", "raising",
        "filed", "lawsuit", "sued",
        "fined", "penalty",
        "hired", "fired", "resigned", "layoff", "layoffs",
        "appointed", "appointment", "replaced",
        "announced", "announces", "announcement",
        "released", "unveiled", "introduced",
        "recalled", "recall",
        "halted", "defaulted", "cancelled", "canceled", "terminated",
        "bankrupt", "bankruptcy", "collapsed",
        "allocated", "allocating", "allocation",
        "approved", "approves", "approval",
        "mandated", "enacted", "confirmed", "confirms",
        "reported", "disclosed", "declared",
        "discovered", "developed", "built",
        "doubled", "tripled", "quadrupled",
        "increased", "decreased", "dropped", "fell", "surged", "grew", "jumped",
        "plunged", "slumped", "declined", "slashed", "reduced",
        "surpassed", "crossed", "exceeded", "reached",
        "breached", "hacked", "leaked",
        "kharida", "becha",
    })

    FACTUAL_PREMISE_PHRASES = (
        "shut down", "giving away", "gives away", "gave away",
        "laid off", "lay off", "stepped down", "rolled out",
        "spun off", "pulled out",
    )

    ALPHA_WORD_PATTERN = re.compile(r"\b(?=[a-z0-9]*[a-z])[a-z0-9]{3,}\b")

    @classmethod
    def _filter_non_editorial_numbers(cls, text: str) -> set[str]:
        """Extract numeric tokens excluding benign editorial sequence/duration markers."""
        numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?", text))
        return {
            num for num in numbers if num not in {"1", "2", "3", "4", "5", "45", "60"}
        }

    @classmethod
    def _strip_evidence_prefix(cls, text: str) -> str:
        """Extract underlying quote if wrapped in verification provenance framing."""
        match = re.search(r':\s*"(.+)"(?:\s*\([^)]*\))?\s*$', text.strip())
        if match:
            return match.group(1).strip()
        return text.strip()

    @classmethod
    def _extract_substantive_tokens(cls, text: str, include_generic: bool = False) -> set[str]:
        """Extract normalized alphabetic-containing content tokens for correspondence heuristics.

        Pure digits (e.g. '10000') and numeric magnitude words (e.g. 'billion') are excluded so
        numbers cannot masquerade as semantic word support. Heuristic token matching catches clear
        mismatches and never implies full natural-language entailment.
        """
        raw_tokens = set(cls.ALPHA_WORD_PATTERN.findall(text.lower())) - cls.STOPWORDS - cls.NUMERIC_MAGNITUDE_WORDS
        if not include_generic:
            raw_tokens -= cls.GENERIC_FILLER_WORDS
        return cls._normalize_tokens(raw_tokens)

    @classmethod
    def has_factual_premise(cls, text: str) -> bool:
        """Check whether text asserts factual events, actions, transactions, or metrics."""
        if cls._filter_non_editorial_numbers(text):
            return True

        text_lower = text.lower()
        for phrase in cls.FACTUAL_PREMISE_PHRASES:
            if phrase in text_lower:
                return True

        words = set(re.findall(r"[a-z]+", text_lower))
        return bool(words & cls.FACTUAL_ACTION_TERMS)

    @classmethod
    def classify_claim_type(cls, text: str) -> ClaimType:
        lowered = text.lower()
        if any(term in lowered for term in cls.OPINION_TERMS):
            return ClaimType.OPINION
        if any(term in lowered for term in cls.ESTIMATE_TERMS):
            return ClaimType.ESTIMATE
        # Check for numbers/quantities
        numbers = re.findall(r"\b\d+(?:\.\d+)?%?\b", text)
        if numbers:
            return ClaimType.STATISTIC
        return ClaimType.FACT

    @classmethod
    def _normalize_negation_text(cls, text: str) -> str:
        """Normalize Unicode NFKC compatibility chars and typographic apostrophes to ASCII."""
        return unicodedata.normalize("NFKC", text).translate(cls._APOSTROPHE_TRANS)

    @classmethod
    def _extract_negation_tokens(cls, text: str) -> set[str]:
        """Extract grammatical negators, contractions (*n't), denial, and reversal tokens."""
        normalized = cls._normalize_negation_text(text).lower()
        tokens = set(re.findall(r"[a-z0-9']+", normalized))
        return {
            tok
            for tok in tokens
            if tok in cls.NEGATION_TERMS or tok.endswith("n't")
        }

    @classmethod
    def _extract_reversal_markers(cls, text: str) -> set[str]:
        """Extract explicit denial, cancellation, withdrawal, or multi-word reversal markers."""
        normalized = cls._normalize_negation_text(text).lower()
        words_ordered = re.findall(r"[a-z0-9']+", normalized)
        found = {t for t in words_ordered if t in cls.EXPLICIT_DENIAL_AND_REVERSAL_TERMS}
        space_norm = " ".join(words_ordered)
        for phrase in cls.REVERSAL_PHRASES:
            if phrase in space_norm:
                found.add(phrase)
        return found

    @classmethod
    def _canonicalize_clause_idioms(cls, text: str, claim_has_steady_state: bool) -> str:
        """Strip disclaimer/epistemic affirmation idioms and preserve 'no change' == 'unchanged' symmetry."""
        cleaned = cls._normalize_negation_text(text)
        cleaned = cls._DISCLAIMER_PHRASE_RE.sub(" ", cleaned)
        cleaned = cls._EPISTEMIC_AFFIRMATION_RE.sub(" ", cleaned)
        if claim_has_steady_state:
            cleaned = cls._NO_CHANGE_RE.sub(" unchanged ", cleaned)
        return " ".join(cleaned.split())

    @classmethod
    def _split_proposition_clauses(cls, text: str) -> list[str]:
        """Split text into sentence and prepositional/concessive proposition clauses."""
        parts = cls._CLAUSE_SPLIT_RE.split(text)
        return [p.strip() for p in parts if p and p.strip()]

    @classmethod
    def _negation_scope_roots(cls, clause_text: str) -> set[str]:
        """Extract normalized content roots immediately scoped by grammatical negators in a clause.

        Noun-modifier 'no <NP>' scopes tightly over the following two tokens, while verbal and
        post-verbal Hinglish negators scope across adjacent action/object roots.
        """
        words = re.findall(r"[a-z0-9']+", clause_text.lower())
        scope: set[str] = set()
        for idx, tok in enumerate(words):
            is_neg = tok in cls.NEGATION_TERMS or tok.endswith("n't")
            if not is_neg:
                continue
            if tok == "no":
                window = words[idx + 1 : min(len(words), idx + 3)]
            else:
                window = words[max(0, idx - 4) : min(len(words), idx + 6)]
            win_text = " ".join(window)
            scope |= cls._extract_substantive_tokens(win_text, include_generic=True)
            scope |= cls._filter_non_editorial_numbers(win_text)
        return scope

    @classmethod
    def _best_matching_clause(cls, target_clause: str, candidate_clauses: Sequence[str]) -> str:
        """Select the proposition clause from the mapped claim/evidence with highest lexical overlap."""
        t_tokens = cls._extract_substantive_tokens(target_clause, include_generic=True)
        t_nums = cls._filter_non_editorial_numbers(target_clause)
        best_clause = " ".join(candidate_clauses)
        best_score = 0
        for cand in candidate_clauses:
            c_tokens = cls._extract_substantive_tokens(cand, include_generic=True)
            c_nums = cls._filter_non_editorial_numbers(cand)
            score = len(t_tokens & c_tokens) + (2 * len(t_nums & c_nums))
            if score > best_score:
                best_score = score
                best_clause = cand
        return best_clause

    @classmethod
    def _has_asymmetric_negation(
        cls,
        assertion_text: str,
        claim_text: str,
        evidence_text: str = "",
    ) -> str | None:
        """Detect polarity contradictions via clause-level and local negation-scope alignment.

        Deterministic lexical limitations: handles explicit English contractions, grammatical
        negators, Hinglish negators, explicit denials, and cancellation/withdrawal reversals on
        the aligned proposition clause. Fails closed on conflicting local negation scopes, and
        does not perform full natural-language inference over implicit sarcasm or novel idioms.
        """
        stripped_evidence = cls._strip_evidence_prefix(evidence_text) if evidence_text else ""
        claim_ref_raw = cls._normalize_negation_text(f"{claim_text} {stripped_evidence}".strip())
        claim_tokens_all = set(re.findall(r"[a-z0-9']+", claim_ref_raw.lower()))
        claim_has_steady = bool(
            (claim_tokens_all & cls._STEADY_STATE_CLAIM_TERMS)
            or cls._NO_CHANGE_RE.search(claim_ref_raw)
        )
        claim_ref = cls._canonicalize_clause_idioms(claim_ref_raw, claim_has_steady_state=claim_has_steady)
        claim_clauses = cls._split_proposition_clauses(claim_ref) or [claim_ref]

        cleaned_ast = cls._canonicalize_clause_idioms(assertion_text, claim_has_steady_state=claim_has_steady)
        if not cleaned_ast:
            return None

        claim_rev_all = cls._extract_reversal_markers(claim_ref)
        ast_rev_all = cls._extract_reversal_markers(cleaned_ast)
        added_rev = ast_rev_all - claim_rev_all
        if added_rev:
            return f"denial/reversal marker(s): {', '.join(sorted(added_rev))}"

        ast_clauses = cls._split_proposition_clauses(cleaned_ast) or [cleaned_ast]
        for a_clause in ast_clauses:
            a_neg = cls._extract_negation_tokens(a_clause)
            a_rev = cls._extract_reversal_markers(a_clause)
            matched_c = cls._best_matching_clause(a_clause, claim_clauses)
            c_neg = cls._extract_negation_tokens(matched_c)
            c_rev = cls._extract_reversal_markers(matched_c)

            a_tokens = cls._extract_substantive_tokens(a_clause, include_generic=True)
            a_nums = cls._filter_non_editorial_numbers(a_clause)
            c_tokens = cls._extract_substantive_tokens(matched_c, include_generic=True)
            c_nums = cls._filter_non_editorial_numbers(matched_c)
            has_prop_overlap = bool((a_tokens & c_tokens) or (a_nums & c_nums))

            # Direction 1: Assertion clause negates an unnegated aligned claim proposition
            if a_neg and not c_neg and has_prop_overlap:
                return f"negation qualifier(s): {', '.join(sorted(a_neg))}"

            # Direction 2: Both have negators within the same unsplit clause, but their negated
            # scopes are disjoint (e.g., incidental "no debt" in claim vs "did not approve" in assertion)
            if a_neg and c_neg and has_prop_overlap:
                a_scope = cls._negation_scope_roots(a_clause)
                c_scope = cls._negation_scope_roots(matched_c)
                if a_scope and c_scope and not (a_scope & c_scope):
                    return (
                        f"asymmetric negation scope ({', '.join(sorted(a_neg))}) "
                        f"on {', '.join(sorted(a_scope))}"
                    )

            # Direction 3: Aligned claim clause is negative/reversed, assertion omits negation on the negated scope
            if (c_neg or c_rev) and not (a_neg or a_rev) and has_prop_overlap:
                c_scope = cls._negation_scope_roots(matched_c)
                if c_rev or not c_scope or bool(a_tokens & c_scope) or bool(a_nums & c_scope):
                    c_markers = sorted(c_neg | c_rev)
                    return f"polarity omitted for negative claim ({', '.join(c_markers)})"

        return None

    @classmethod
    def _validate_script_section_reconciliation(cls, script: HinglishScript) -> list[str]:
        """Ensure non-mock scripts have complete 5-section assertion coverage and exact full_text reconciliation."""
        if script.is_mock:
            return []

        violations: list[str] = []
        section_texts: dict[str, str] = {}
        for sec in cls.REQUIRED_SCRIPT_SECTIONS:
            norm_sec = " ".join((getattr(script, sec, "") or "").split())
            if not norm_sec:
                violations.append(
                    f"Script is missing required narrative section '{sec}'. Production approval blocked."
                )
            section_texts[sec] = norm_sec

        expected_full = " ".join(
            section_texts[sec] for sec in cls.REQUIRED_SCRIPT_SECTIONS if section_texts[sec]
        )
        actual_full = " ".join((script.full_text or "").split())
        if actual_full != expected_full:
            violations.append(
                "Script full_text does not reconcile with its 5 narrative sections (omitted or unvalidated text detected)."
            )

        if script.assertions:
            invalid_sections = sorted(
                {a.section for a in script.assertions if a.section not in cls.REQUIRED_SCRIPT_SECTIONS}
            )
            if invalid_sections:
                violations.append(
                    f"Script contains assertions for unrecognized section(s): {', '.join(invalid_sections)}."
                )

            by_section: dict[str, list[ScriptAssertion]] = {
                sec: [] for sec in cls.REQUIRED_SCRIPT_SECTIONS
            }
            for a in script.assertions:
                if a.section in by_section:
                    by_section[a.section].append(a)

            for sec in cls.REQUIRED_SCRIPT_SECTIONS:
                sec_assertions = by_section[sec]
                if not sec_assertions:
                    violations.append(
                        f"Script assertions omit required section '{sec}'. Production approval blocked."
                    )
                    continue
                combined_ast = " ".join(
                    " ".join(a.assertion_text.split())
                    for a in sec_assertions
                    if a.assertion_text.strip()
                )
                if combined_ast != section_texts[sec]:
                    violations.append(
                        f"Assertion text for section '{sec}' does not reconcile with script section text."
                    )

        return violations

    @classmethod
    def _is_outdated(
        cls,
        published_at: str | None,
        reference_time: datetime | None = None,
    ) -> bool:
        """Check if source date is strictly older than 365 days."""
        dt = parse_publication_date(published_at)
        if dt is None:
            return False
        ref = reference_time or datetime.now(UTC)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=UTC)
        else:
            ref = ref.astimezone(UTC)
        return (ref - dt) > timedelta(days=365)

    @classmethod
    def find_supporting_passage(
        cls, claim_text: str, source: ResearchSource
    ) -> tuple[str | None, float, list[str]]:
        """Find the best supporting sentence/passage in source text.

        Returns:
            (best_passage, match_score, contradiction_notes)
        """
        claim_words = set(re.findall(r"[a-z0-9]{3,}", claim_text.lower())) - cls.STOPWORDS
        claim_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", claim_text))
        claim_lower = claim_text.lower()
        has_increase = any(term in claim_lower for term in cls.INCREASE_TERMS)
        has_decrease = any(term in claim_lower for term in cls.DECREASE_TERMS)

        text = f"{source.title}. {source.content_snippet}"
        raw_sentences = [
            s.strip()
            for s in re.split(r"(?<=[a-zA-Z0-9%\)\]'\"])\.\s+|\n+|;\s*", text)
            if len(s.strip()) >= 15
        ]

        best_passage: str | None = None
        best_score = 0.0
        contradictions: list[str] = []

        for sentence in raw_sentences:
            s_lower = sentence.lower()
            s_words = set(re.findall(r"[a-z0-9]{3,}", s_lower)) - cls.STOPWORDS
            s_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", sentence))

            overlap = len(claim_words & s_words) / max(len(claim_words), 1)

            # Check for conflicting numbers when entity overlap is substantial
            if claim_numbers:
                matched_num = claim_numbers & s_numbers
                differing_num = s_numbers - claim_numbers
                if overlap >= 0.35 and differing_num and not matched_num:
                    contradictions.append(
                        f"Source {source.publisher!r} mentions conflicting numbers: {', '.join(sorted(differing_num))}"
                    )
                    continue

                if not matched_num:
                    continue
                score = overlap * 1.2
            else:
                score = overlap

            if score < 0.30:
                continue

            # Check for contradictory negation or reversal qualifiers
            sentence_norm = cls._normalize_negation_text(s_lower)
            sentence_tokens = set(re.findall(r"[a-z0-9']+", sentence_norm))
            negations = cls._extract_negation_tokens(sentence) | cls._extract_reversal_markers(sentence)
            if negations:
                contradictions.append(
                    f"Source {source.publisher!r} contains negation qualifier ({', '.join(sorted(negations))}) regarding claim: {sentence!r}"
                )
                continue

            # Check for opposing directional trends
            if has_increase and any(term in sentence_tokens for term in cls.DECREASE_TERMS):
                contradictions.append(
                    f"Source {source.publisher!r} asserts opposite directional trend (decrease vs increase): {sentence!r}"
                )
                continue
            if has_decrease and any(term in sentence_tokens for term in cls.INCREASE_TERMS):
                contradictions.append(
                    f"Source {source.publisher!r} asserts opposite directional trend (increase vs decrease): {sentence!r}"
                )
                continue

            if score > best_score:
                best_score = score
                best_passage = sentence

        return best_passage, min(1.0, best_score), contradictions

    @classmethod
    def extract_claims(
        cls, topic: TopicCandidate, sources: Sequence[ResearchSource]
    ) -> list[FactualClaim]:
        """Extract discrete verifiable factual claims from topic summary and source evidence."""
        claims: list[FactualClaim] = []
        is_mock_topic = topic.is_mock or (bool(sources) and all(s.is_mock for s in sources))

        # Claim 1: Headline assertion with provenanced origin tracking
        headline_type = cls.classify_claim_type(topic.title)
        headline_origin_id: str | None = None
        topic_title_lower = topic.title.strip().lower()
        topic_title_words = set(re.findall(r"[a-z0-9]{3,}", topic_title_lower)) - cls.STOPWORDS

        for s in sources:
            # Direct URL provenance match
            if topic.source_url and s.url and s.url.strip().rstrip("/") == topic.source_url.strip().rstrip("/"):
                headline_origin_id = s.id
                break
            # Exact or near-exact title match
            s_title_lower = s.title.strip().lower()
            if s_title_lower == topic_title_lower:
                headline_origin_id = s.id
                break
            s_title_words = set(re.findall(r"[a-z0-9]{3,}", s_title_lower)) - cls.STOPWORDS
            if topic_title_words and s_title_words:
                overlap = len(topic_title_words & s_title_words) / len(topic_title_words)
                if overlap >= 0.70:
                    headline_origin_id = s.id
                    break

        if not headline_origin_id:
            # If provenance cannot be established, do not assume independence.
            headline_origin_id = f"discovery_provenance_untracked_{topic.id}"

        claims.append(
            FactualClaim(
                id=f"clm-{uuid4().hex[:12]}",
                topic_id=topic.id,
                claim_text=topic.title,
                source_id=None,
                origin_source_id=headline_origin_id,
                claim_type=headline_type,
                evidence_text=topic.summary,
                is_mock=is_mock_topic,
            )
        )

        # Extract sentences from sources that contain statistical or factual evidence
        seen_texts: set[str] = {topic.title.strip().lower()}
        for source in sources:
            snippet = source.content_snippet or source.title
            sentences = [
                s.strip()
                for s in re.split(r"(?<=[a-zA-Z0-9%\)\]'\"])\.\s+|\n+|;\s*", snippet)
                if len(s.strip()) > 20
            ]
            for sentence in sentences:
                norm = sentence.lower()
                if norm in seen_texts:
                    continue
                seen_texts.add(norm)
                claim_type = cls.classify_claim_type(sentence)
                evidence_prefix = "[DEMO DATA] " if source.is_mock else ""
                claims.append(
                    FactualClaim(
                        id=f"clm-{uuid4().hex[:12]}",
                        topic_id=topic.id,
                        claim_text=sentence,
                        source_id=source.id,
                        origin_source_id=source.id,
                        claim_type=claim_type,
                        evidence_text=f"{evidence_prefix}Reported by {source.publisher}: {sentence}",
                        is_mock=source.is_mock,
                    )
                )
                if len(claims) >= 6:
                    break
            if len(claims) >= 6:
                break

        return claims

    @classmethod
    def verify_claim(
        cls, claim: FactualClaim, sources: Sequence[ResearchSource]
    ) -> FactualClaim:
        """Deterministically verify a claim against provided research sources.

        Enforces:
        - Elimination of circular self-verification: copied source sentences cannot verify themselves.
        - Independent corroboration: at least one distinct, non-origin source is required for multi-source verification.
        - Exact supporting passage preservation and source attribution.
        - Genuine primary source support without arbitrary source count quotas.
        - Rejection of contradictory or negated claims.
        """
        if not sources:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=None,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.UNVERIFIED,
                confidence=0.1,
                evidence_text=claim.evidence_text,
                conflict_notes="No source evidence available for verification.",
                is_mock=claim.is_mock,
            )

        candidate_sources = [
            s
            for s in sources
            if not claim.topic_id or s.topic_id == claim.topic_id
        ]
        if not candidate_sources:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=None,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.UNVERIFIED,
                confidence=0.1,
                evidence_text=claim.evidence_text,
                conflict_notes="No matching-topic source evidence available for verification.",
                is_mock=claim.is_mock,
            )

        unique_snippets: set[str] = set()
        deduped_sources: list[ResearchSource] = []
        for s in candidate_sources:
            norm_snip = " ".join((s.content_snippet or s.title).lower().split()[:20])
            if norm_snip and norm_snip in unique_snippets:
                continue
            unique_snippets.add(norm_snip)
            deduped_sources.append(s)

        matching_sources: list[tuple[ResearchSource, str, float]] = []
        conflicting_notes: list[str] = []

        for source in deduped_sources:
            passage, score, contra = cls.find_supporting_passage(claim.claim_text, source)
            if contra:
                conflicting_notes.extend(contra)
            elif passage and score >= 0.30:
                matching_sources.append((source, passage, score * source.credibility_score))

        is_mock_claim = (
            claim.is_mock
            or (bool(matching_sources) and all(_is_mock_source(s) for s, _, _ in matching_sources))
            if matching_sources
            else claim.is_mock
        )

        if conflicting_notes:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=claim.source_id,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.CONFLICTING,
                confidence=0.20,
                evidence_text=claim.evidence_text,
                conflict_notes="; ".join(conflicting_notes),
                is_mock=is_mock_claim,
            )

        if not matching_sources:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=None,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.UNVERIFIED,
                confidence=0.15,
                evidence_text=claim.evidence_text,
                conflict_notes="Claim details could not be matched with sufficient context in retrieved source evidence.",
                is_mock=is_mock_claim,
            )

        # Distinguish independent sources from origin source for real-world claims.
        # For mock demo fixtures, synthetic claims are marked [DEMO FIXTURE] and lead to DEMO_APPROVED (never production approved).
        if not is_mock_claim:
            non_mock_matches = [
                (s, passg, sc)
                for (s, passg, sc) in matching_sources
                if not _is_mock_source(s)
            ]
            if not non_mock_matches:
                best_s = matching_sources[0][0]
                return FactualClaim(
                    id=claim.id,
                    topic_id=claim.topic_id,
                    claim_text=claim.claim_text,
                    source_id=None,
                    origin_source_id=claim.origin_source_id,
                    claim_type=claim.claim_type,
                    verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                    confidence=0.25,
                    evidence_text=(
                        f"Mock source ({best_s.publisher}) cannot corroborate non-mock claim."
                    ),
                    conflict_notes="",
                    is_mock=False,
                )

            primary_matches = [
                (s, passg, sc)
                for (s, passg, sc) in non_mock_matches
                if s.evidence_level in (EvidenceLevel.PRIMARY_SOURCE, "primary_source")
            ]

            if claim.origin_source_id is None:
                # Legacy unit-test direct verify_claim() path; production gates still fail closed on origin_source_id=None
                independent_matches = non_mock_matches
            elif not claim.origin_source_id.strip():
                independent_matches = primary_matches
                if not independent_matches:
                    best_s, best_p, _ = non_mock_matches[0]
                    return FactualClaim(
                        id=claim.id,
                        topic_id=claim.topic_id,
                        claim_text=claim.claim_text,
                        source_id=best_s.id,
                        origin_source_id=claim.origin_source_id,
                        claim_type=claim.claim_type,
                        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                        confidence=0.40,
                        evidence_text=(
                            f'[UNVERIFIED PROVENANCE] Reported by {best_s.publisher}: "{best_p}" '
                            "(origin_source_id is empty/invalid; requires independent corroboration or primary-source backing)"
                        ),
                        conflict_notes="",
                        is_mock=False,
                    )
            elif claim.origin_source_id.startswith("discovery_provenance_untracked"):
                independent_matches = primary_matches
                if not independent_matches:
                    independent_matches = [
                        (s1, p1, sc1)
                        for (s1, p1, sc1) in non_mock_matches
                        if any(
                            s1.id != s2.id and _sources_are_independent(s1, s2)
                            for (s2, _, _) in non_mock_matches
                        )
                    ]
                if not independent_matches:
                    best_s, best_p, _ = non_mock_matches[0]
                    return FactualClaim(
                        id=claim.id,
                        topic_id=claim.topic_id,
                        claim_text=claim.claim_text,
                        source_id=best_s.id,
                        origin_source_id=claim.origin_source_id,
                        claim_type=claim.claim_type,
                        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                        confidence=0.45,
                        evidence_text=(
                            f'[UNVERIFIED PROVENANCE] Reported by {best_s.publisher}: "{best_p}" '
                            "(headline provenance is untracked; requires independent multi-source corroboration or primary-source backing)"
                        ),
                        conflict_notes="",
                        is_mock=False,
                    )
            else:
                valid_sources_by_id = {
                    s.id: s for s in candidate_sources if not _is_mock_source(s)
                }
                origin_src = valid_sources_by_id.get(claim.origin_source_id)
                corr_matches: list[tuple[ResearchSource, str, float]] = []
                if origin_src is not None:
                    corr_matches = [
                        (s, passg, sc)
                        for (s, passg, sc) in non_mock_matches
                        if s.id != origin_src.id and _sources_are_independent(origin_src, s)
                    ]

                seen_indep_ids: set[str] = set()
                independent_matches = []
                for item in primary_matches + corr_matches:
                    if item[0].id not in seen_indep_ids:
                        seen_indep_ids.add(item[0].id)
                        independent_matches.append(item)

                if not independent_matches:
                    only_same_origin = all(
                        s.id == claim.origin_source_id for s, _, _ in non_mock_matches
                    )
                    best_s, best_p, _ = non_mock_matches[0]
                    if only_same_origin:
                        ev_msg = (
                            f'[SELF-EXTRACTED] Reported by {best_s.publisher}: "{best_p}" '
                            "(originating source cannot self-verify; requires independent corroboration or primary-source backing)"
                        )
                    else:
                        ev_msg = (
                            f'[INDEPENDENCE NOT ESTABLISHED] Reported by {best_s.publisher}: "{best_p}" '
                            "(corroborating source shares publisher/domain with origin or lacks valid provenance; requires independent corroboration or primary-source backing)"
                        )
                    return FactualClaim(
                        id=claim.id,
                        topic_id=claim.topic_id,
                        claim_text=claim.claim_text,
                        source_id=best_s.id,
                        origin_source_id=claim.origin_source_id,
                        claim_type=claim.claim_type,
                        verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                        confidence=0.40,
                        evidence_text=ev_msg,
                        conflict_notes="",
                        is_mock=False,
                    )
        else:
            independent_matches = matching_sources

        # Case 3: Independent source(s) or corroborated claim supported by source(s)
        independent_matches.sort(key=lambda item: item[2], reverse=True)
        best_source, best_passage, best_score = independent_matches[0]

        if claim.claim_type == ClaimType.OPINION:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=best_source.id,
                origin_source_id=claim.origin_source_id,
                claim_type=ClaimType.OPINION,
                verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                confidence=0.45,
                evidence_text=f"Reported opinion by {best_source.publisher}: \"{best_passage}\"",
                conflict_notes="",
                is_mock=is_mock_claim,
            )

        if claim.claim_type == ClaimType.ESTIMATE:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=best_source.id,
                origin_source_id=claim.origin_source_id,
                claim_type=ClaimType.ESTIMATE,
                verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                confidence=0.55,
                evidence_text=f"Projected forecast from {best_source.publisher}: \"{best_passage}\"",
                conflict_notes="",
                is_mock=is_mock_claim,
            )

        if cls._is_outdated(best_source.published_at):
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=best_source.id,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                confidence=0.50,
                evidence_text=f"Historical source ({best_source.publisher}): publication date is older than 365 days. \"{best_passage}\"",
                conflict_notes="",
                is_mock=is_mock_claim,
            )

        # Rule: An RSS snippet/title cannot independently establish a factual claim as VERIFIED.
        if best_source.evidence_level == EvidenceLevel.RSS_SNIPPET:
            return FactualClaim(
                id=claim.id,
                topic_id=claim.topic_id,
                claim_text=claim.claim_text,
                source_id=best_source.id,
                origin_source_id=claim.origin_source_id,
                claim_type=claim.claim_type,
                verification_status=VerificationStatus.PARTIALLY_VERIFIED,
                confidence=min(0.45, round(0.35 + (best_score * 0.10), 2)),
                evidence_text=(
                    f"[RSS SNIPPET ONLY] {best_source.publisher}: \"{best_passage}\" "
                    "(discovery evidence only; underlying article content or primary source required for factual verification)"
                ),
                conflict_notes="",
                is_mock=is_mock_claim,
            )

        # Authoritative Primary source
        if best_source.evidence_level == EvidenceLevel.PRIMARY_SOURCE:
            confidence = min(0.98, 0.85 + (best_score * 0.15))
            evidence_desc = f"Verified via primary authoritative source ({best_source.publisher}): \"{best_passage}\""
        elif best_source.is_mock:
            confidence = min(0.95, 0.70 + (best_score * 0.25))
            evidence_desc = f"[DEMO FIXTURE] Verified via {best_source.publisher}: \"{best_passage}\""
        else:
            confidence = min(0.95, 0.70 + (best_score * 0.25))
            evidence_desc = f"Verified via retrieved article content ({best_source.publisher}): \"{best_passage}\""

        return FactualClaim(
            id=claim.id,
            topic_id=claim.topic_id,
            claim_text=claim.claim_text,
            source_id=best_source.id,
            origin_source_id=claim.origin_source_id,
            claim_type=claim.claim_type,
            verification_status=VerificationStatus.VERIFIED,
            confidence=round(confidence, 2),
            evidence_text=evidence_desc,
            conflict_notes="",
            is_mock=is_mock_claim,
        )

    @classmethod
    def verify_all(
        cls, claims: Sequence[FactualClaim], sources: Sequence[ResearchSource]
    ) -> list[FactualClaim]:
        return [cls.verify_claim(c, sources) for c in claims]

    @classmethod
    def extract_numbers(cls, text: str) -> set[str]:
        """Extract numeric and percentage tokens, returning exact and base forms."""
        raw = set(re.findall(r"\b\d+(?:\.\d+)?%?", text))
        nums = set(raw)
        for n in raw:
            if n.endswith("%"):
                nums.add(n[:-1])
        return nums

    @classmethod
    def _normalize_tokens(cls, words: set[str]) -> set[str]:
        """Normalize word tokens including simple singularization."""
        res = set()
        for w in words:
            res.add(w)
            if len(w) > 3 and w.endswith("s"):
                res.add(w[:-1])
        return res

    @classmethod
    def _passage_traces_to_text(cls, passage: str, container: str) -> bool:
        """Check whether an evidence passage excerpt appears verbatim in container text."""
        if not passage.strip() or not container.strip():
            return False
        ep_core = " ".join(cls._strip_evidence_prefix(passage).lower().split()).rstrip(".,;:!?")
        ep_raw = " ".join(passage.lower().split()).rstrip(".,;:!?")
        container_clean = " ".join(container.lower().split())
        container_core = " ".join(cls._strip_evidence_prefix(container).lower().split())
        return bool(
            (len(ep_core) >= 8 and (ep_core in container_clean or ep_core in container_core))
            or (len(ep_raw) >= 8 and ep_raw in container_clean)
        )

    @classmethod
    def _validate_claim_correspondence(
        cls,
        ast: ScriptAssertion,
        mapped_claims: list[FactualClaim],
        filtered_ast_numbers: set[str],
        ast_words: set[str],
    ) -> list[str]:
        """Verify numbers and heuristic token correspondence against explicitly mapped claims only."""
        violations: list[str] = []
        if filtered_ast_numbers:
            claim_numbers: set[str] = set()
            for mc in mapped_claims:
                claim_numbers.update(cls.extract_numbers(mc.claim_text))
                claim_numbers.update(cls.extract_numbers(mc.evidence_text))
            unsupported_nums = filtered_ast_numbers - claim_numbers
            if unsupported_nums:
                violations.append(
                    f"{ast.assertion_type.value.capitalize()} assertion contains numbers not substantiated by mapped claims: "
                    f"{', '.join(sorted(unsupported_nums))}"
                )

        mapped_words: set[str] = set()
        for mc in mapped_claims:
            mapped_words |= cls._extract_substantive_tokens(mc.claim_text)
            mapped_words |= cls._extract_substantive_tokens(mc.evidence_text)

        shared_substantive = ast_words & mapped_words
        if ast.assertion_type == AssertionType.FACTUAL:
            if filtered_ast_numbers and len(shared_substantive) < 2:
                violations.append(
                    f"Factual assertion has matching numbers but incorrect meaning; lacks semantic support from mapped claims: "
                    f"'{ast.assertion_text[:60]}'"
                )
            elif len(shared_substantive) == 1:
                violations.append(
                    f"Factual assertion lacks demonstrable support from mapped claims (only 1 shared keyword): "
                    f"'{ast.assertion_text[:60]}'"
                )
            elif len(shared_substantive) == 0:
                violations.append(
                    f"Factual assertion lacks demonstrable support from mapped claims: '{ast.assertion_text[:60]}'"
                )
        elif len(shared_substantive) < 2:
            kind = "factual statement" if ast.assertion_type == AssertionType.PRESENTATION else "factual premise"
            violations.append(
                f"{ast.assertion_type.value.capitalize()} assertion {kind} lacks demonstrable support from mapped claims: "
                f"'{ast.assertion_text[:60]}'"
            )
        return violations

    @classmethod
    def _validate_evidence_passage(
        cls,
        ep: str,
        ast: ScriptAssertion,
        mapped_claims: list[FactualClaim],
        filtered_ast_numbers: set[str],
        ast_words: set[str],
        raw_ast_words: set[str],
        sources_by_id: dict[str, ResearchSource] | None,
    ) -> list[str]:
        """Validate a single attached evidence passage for content alignment and claim/source traceability."""
        if not ep or not ep.strip():
            return ["Assertion contains an empty evidence passage."]

        violations: list[str] = []
        ep_words = cls._extract_substantive_tokens(ep)
        raw_ep_words = cls._extract_substantive_tokens(ep, include_generic=True)
        ep_numbers = cls.extract_numbers(ep)
        shared_ep_words = ast_words & ep_words
        shared_raw_words = raw_ast_words & raw_ep_words
        shared_ep_numbers = filtered_ast_numbers & ep_numbers

        if len(shared_ep_words) == 0:
            if shared_ep_numbers and shared_raw_words:
                violations.append(
                    f"Assertion evidence passage shares only generic words and numbers without substantive support: '{ep[:60]}'"
                )
            elif shared_ep_numbers:
                violations.append(
                    f"Assertion evidence passage shares only matching number(s) "
                    f"({', '.join(sorted(shared_ep_numbers))}) without substantive correspondence: '{ep[:60]}'"
                )
            elif shared_raw_words:
                violations.append(
                    f"Assertion evidence passage shares only generic word(s) "
                    f"({', '.join(sorted(shared_raw_words))}) without substantive support: '{ep[:60]}'"
                )
            else:
                violations.append(
                    f"Assertion evidence passage does not support the assertion: '{ep[:60]}'"
                )
        elif len(shared_ep_words) == 1:
            only_word = next(iter(shared_ep_words))
            violations.append(
                f"Assertion evidence passage shares only a single keyword ('{only_word}') without sufficient support: '{ep[:60]}'"
            )

        if not mapped_claims:
            violations.append(
                f"Assertion evidence passage has no valid mapped verified claim for provenance: '{ep[:60]}'"
            )
            return violations

        claim_matches = [
            mc
            for mc in mapped_claims
            if cls._passage_traces_to_text(ep, mc.evidence_text)
            or cls._passage_traces_to_text(ep, mc.claim_text)
        ]
        if not claim_matches:
            violations.append(
                f"Assertion evidence passage is not traceable to any mapped claim's evidence: '{ep[:60]}'"
            )
            return violations

        if sources_by_id is not None and len(sources_by_id) > 0:
            sourced_claims = [mc for mc in claim_matches if mc.source_id]
            if not sourced_claims:
                violations.append(
                    f"Assertion evidence passage cannot be traced because mapped claim lacks source_id provenance: '{ep[:60]}'"
                )
                return violations

            matched_source_claim = False
            for mc in sourced_claims:
                src = sources_by_id.get(mc.source_id or "")
                if src is None:
                    continue
                src_text = f"{src.title}. {src.content_snippet}"
                if cls._passage_traces_to_text(ep, src_text):
                    if ast.source_ids and mc.source_id not in ast.source_ids:
                        violations.append(
                            f"Assertion source_ids {ast.source_ids} do not include mapped claim source '{mc.source_id}'."
                        )
                    matched_source_claim = True
                    break
            if not matched_source_claim:
                violations.append(
                    f"Assertion evidence passage is unrelated to mapped source '{sourced_claims[0].source_id}': '{ep[:60]}'"
                )

        return violations

    @classmethod
    def _check_section_level_grounding(
        cls,
        assertions: Sequence[ScriptAssertion],
        claims_by_id: dict[str, FactualClaim],
        per_index_violations: list[list[str]],
        per_index_statuses: list[VerificationStatus],
        per_index_reviews: list[AssertionReviewStatus],
    ) -> None:
        """Detect split unmapped factual premises and unmapped denials adjacent to mapped claims."""
        by_section: dict[str, list[int]] = {}
        all_mapped_claims: list[FactualClaim] = []
        seen_mapped_ids: set[str] = set()
        for idx, ast in enumerate(assertions):
            by_section.setdefault(ast.section, []).append(idx)
            for cid in ast.claim_ids:
                mc = claims_by_id.get(cid)
                if mc is not None and mc.verification_status == VerificationStatus.VERIFIED and cid not in seen_mapped_ids:
                    seen_mapped_ids.add(cid)
                    all_mapped_claims.append(mc)

        def _flag_index(i: int, msg: str, status: VerificationStatus) -> None:
            if msg not in per_index_violations[i]:
                per_index_violations[i].append(msg)
            if status == VerificationStatus.CONFLICTING or per_index_statuses[i] == VerificationStatus.VERIFIED:
                per_index_statuses[i] = status
            per_index_reviews[i] = AssertionReviewStatus.QUARANTINED

        for sec, idxs in by_section.items():
            # Bypass A: contiguous unmapped assertion runs evaluated as combined section prose
            unmapped_run: list[int] = []
            for idx in [*idxs, -1]:
                if idx != -1 and not assertions[idx].claim_ids:
                    unmapped_run.append(idx)
                    continue
                if len(unmapped_run) >= 2:
                    run_text = " ".join(assertions[i].assertion_text.strip() for i in unmapped_run if assertions[i].assertion_text.strip())
                    if run_text and cls.has_factual_premise(run_text):
                        kind = assertions[unmapped_run[0]].assertion_type.value.capitalize()
                        msg = (
                            f"{kind} assertion fragments in section '{sec}' jointly contain an ungrounded "
                            f"factual premise: '{run_text[:60]}'"
                        )
                        for i in unmapped_run:
                            _flag_index(i, msg, VerificationStatus.HUMAN_REVIEW_REQUIRED)
                unmapped_run = []

            # Also check adjacent pairs inside a section for cross-boundary split phrases/numbers
            for pos in range(len(idxs) - 1):
                i_a, i_b = idxs[pos], idxs[pos + 1]
                ast_a, ast_b = assertions[i_a], assertions[i_b]
                if ast_a.claim_ids and ast_b.claim_ids:
                    continue
                t_a = ast_a.assertion_text.strip()
                t_b = ast_b.assertion_text.strip()
                pair_text = f"{t_a} {t_b}".strip()
                new_phrase = any(
                    ph in pair_text.lower() and ph not in t_a.lower() and ph not in t_b.lower()
                    for ph in cls.FACTUAL_PREMISE_PHRASES
                )
                new_num = (cls._filter_non_editorial_numbers(pair_text) - cls._filter_non_editorial_numbers(t_a) - cls._filter_non_editorial_numbers(t_b))
                if new_phrase or new_num:
                    msg = f"Split assertion fragments in section '{sec}' combine into an unmapped factual premise: '{pair_text[:60]}'"
                    for i_target in (i_a, i_b):
                        if not assertions[i_target].claim_ids:
                            _flag_index(i_target, msg, VerificationStatus.HUMAN_REVIEW_REQUIRED)

            # Bypass B: unmapped denial or polarity reversal adjacent to mapped claims in same section
            sec_mapped_claims = [
                claims_by_id[cid]
                for i in idxs
                for cid in assertions[i].claim_ids
                if cid in claims_by_id and claims_by_id[cid].verification_status == VerificationStatus.VERIFIED
            ]
            combined_sec_text = " ".join(assertions[i].assertion_text.strip() for i in idxs if assertions[i].assertion_text.strip())
            for i in idxs:
                ast = assertions[i]
                if ast.claim_ids:
                    continue
                cleaned_u = cls._canonicalize_clause_idioms(ast.assertion_text, claim_has_steady_state=False)
                if not cleaned_u:
                    continue
                u_rev = cls._extract_reversal_markers(cleaned_u)
                u_neg = cls._extract_negation_tokens(cleaned_u)
                u_tokens_raw = set(re.findall(r"[a-z0-9']+", cleaned_u.lower()))

                for mc in sec_mapped_claims:
                    mc_ref = f"{mc.claim_text} {cls._strip_evidence_prefix(mc.evidence_text)}"
                    mc_rev = cls._extract_reversal_markers(mc_ref)
                    added_rev = u_rev - mc_rev
                    contra_reason: str | None = None
                    if added_rev:
                        contra_reason = f"denial/reversal marker(s): {', '.join(sorted(added_rev))}"
                    elif u_neg:
                        contra_reason = cls._has_asymmetric_negation(
                            ast.assertion_text, mc.claim_text, mc.evidence_text
                        )
                    if not contra_reason and (u_neg or u_rev):
                        contra_reason = cls._has_asymmetric_negation(
                            combined_sec_text, mc.claim_text, mc.evidence_text
                        )
                    if not contra_reason:
                        mc_tokens_raw = set(re.findall(r"[a-z0-9']+", mc.claim_text.lower()))
                        if (
                            (bool(mc_tokens_raw & cls.INCREASE_TERMS) and bool(u_tokens_raw & cls.DECREASE_TERMS))
                            or (bool(mc_tokens_raw & cls.DECREASE_TERMS) and bool(u_tokens_raw & cls.INCREASE_TERMS))
                        ):
                            contra_reason = "opposite directional trend"
                    if contra_reason:
                        msg = (
                            f"Unmapped {ast.assertion_type.value} assertion in section '{sec}' contradicts or "
                            f"undermines mapped claim {mc.id} ({contra_reason}): '{ast.assertion_text[:60]}'"
                        )
                        _flag_index(i, msg, VerificationStatus.CONFLICTING)
                        break
                else:
                    # Cross-section deictic denial (e.g. OPINION in takeaway rejecting "this/that report")
                    if all_mapped_claims and u_rev and cls._DEICTIC_CLAIM_REF_RE.search(cleaned_u):
                        all_mc_rev = set().union(
                            *(cls._extract_reversal_markers(f"{mc.claim_text} {mc.evidence_text}") for mc in all_mapped_claims)
                        )
                        if u_rev - all_mc_rev:
                            msg = (
                                f"Unmapped {ast.assertion_type.value} assertion in section '{sec}' rejects mapped script "
                                f"claims via denial ({', '.join(sorted(u_rev - all_mc_rev))}): '{ast.assertion_text[:60]}'"
                            )
                            _flag_index(i, msg, VerificationStatus.CONFLICTING)

    @classmethod
    def validate_assertion_grounding(
        cls,
        script: HinglishScript,
        verified_claims: Sequence[FactualClaim],
        sources: Sequence[ResearchSource] | None = None,
    ) -> tuple[bool, list[str], list[ScriptAssertion]]:
        """Validate each assertion in the script against mapped verified claims and sources.

        Guarantees:
        - Every factual premise (including OPINION, ANALYSIS, PRESENTATION, SPECULATION) requires
          explicit mapped VERIFIED claims; numbers in unrelated verified claims never substitute.
        - Factual assertions require non-empty evidence passages traceable to mapped claims and sources.
        - Single shared words, generic words, or matching numbers never qualify as support.
        - Combined section spans cannot split factual premises or place unmapped denials beside facts.
        - Deterministic heuristic checks fail closed to HUMAN_REVIEW_REQUIRED and quarantine when
          correspondence cannot be established; they do not claim full NLI semantic proof.
        """
        violations: list[str] = []
        validated_assertions: list[ScriptAssertion] = []
        claims_by_id = {c.id: c for c in verified_claims}
        sources_by_id = {s.id: s for s in sources} if sources is not None else None

        per_index_violations: list[list[str]] = []
        per_index_statuses: list[VerificationStatus] = []
        per_index_reviews: list[AssertionReviewStatus] = []

        for ast in script.assertions:
            ast_violations: list[str] = []
            ast_status = VerificationStatus.VERIFIED
            ast_review = AssertionReviewStatus.APPROVED

            filtered_ast_numbers = cls._filter_non_editorial_numbers(ast.assertion_text)
            ast_words = cls._extract_substantive_tokens(ast.assertion_text)
            raw_ast_words = cls._extract_substantive_tokens(ast.assertion_text, include_generic=True)

            # 1. Validate mapped claim existence, verification status, and contradictions
            mapped_claims: list[FactualClaim] = []
            for cid in ast.claim_ids:
                if cid not in claims_by_id:
                    ast_violations.append(
                        f"Assertion in section '{ast.section}' references non-existent claim ID: {cid}"
                    )
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                    ast_review = AssertionReviewStatus.QUARANTINED
                    continue
                target_claim = claims_by_id[cid]
                if target_claim.verification_status != VerificationStatus.VERIFIED:
                    ast_violations.append(
                        f"Assertion in section '{ast.section}' maps to non-verified claim {cid} ({target_claim.verification_status.value}): "
                        f"'{target_claim.claim_text[:60]}'"
                    )
                    ast_status = (
                        target_claim.verification_status
                        if target_claim.verification_status == VerificationStatus.CONFLICTING
                        else VerificationStatus.HUMAN_REVIEW_REQUIRED
                    )
                    ast_review = AssertionReviewStatus.QUARANTINED
                    continue
                mapped_claims.append(target_claim)

                if (
                    sources is not None
                    and not script.is_mock
                    and not _is_independently_corroborated_or_primary(target_claim, sources)
                ):
                        ast_violations.append(
                            f"Assertion in section '{ast.section}' maps to claim {cid} which lacks "
                            "independent corroboration or valid primary-source provenance."
                        )
                        if ast_status == VerificationStatus.VERIFIED:
                            ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                        ast_review = AssertionReviewStatus.QUARANTINED

                claim_lower = target_claim.claim_text.lower()
                ast_lower = ast.assertion_text.lower()
                claim_tokens_raw = set(re.findall(r"[a-z0-9']+", claim_lower))
                ast_tokens_raw = set(re.findall(r"[a-z0-9']+", ast_lower))
                is_opposite = (
                    (bool(claim_tokens_raw & cls.INCREASE_TERMS) and bool(ast_tokens_raw & cls.DECREASE_TERMS))
                    or (bool(claim_tokens_raw & cls.DECREASE_TERMS) and bool(ast_tokens_raw & cls.INCREASE_TERMS))
                )
                if is_opposite:
                    ast_violations.append(
                        f"Assertion contradicts mapped claim {cid} ('{target_claim.claim_text[:50]}'): '{ast.assertion_text[:60]}'"
                    )
                    ast_status = VerificationStatus.CONFLICTING
                    ast_review = AssertionReviewStatus.QUARANTINED
                else:
                    phrase_contradiction = False
                    for pos, neg in cls.NEGATION_CONTRADICTIONS:
                        if (pos in claim_lower and neg in ast_lower) or (neg in claim_lower and pos in ast_lower):
                            phrase_contradiction = True
                            break
                    neg_reason = (
                        "negation phrase contradiction"
                        if phrase_contradiction
                        else cls._has_asymmetric_negation(
                            ast.assertion_text,
                            target_claim.claim_text,
                            target_claim.evidence_text,
                        )
                    )
                    if neg_reason:
                        ast_violations.append(
                            f"Assertion contradicts mapped claim {cid} ({neg_reason}) "
                            f"('{target_claim.claim_text[:50]}'): '{ast.assertion_text[:60]}'"
                        )
                        ast_status = VerificationStatus.CONFLICTING
                        ast_review = AssertionReviewStatus.QUARANTINED

            # 2. Speculation requires explicit speculative markers
            if ast.assertion_type == AssertionType.SPECULATION:
                ast_lower = ast.assertion_text.lower()
                if not any(marker in ast_lower for marker in cls.SPECULATIVE_MARKERS):
                    ast_violations.append(
                        f"Speculative assertion in section '{ast.section}' lacks explicit speculative labelling: '{ast.assertion_text[:60]}'"
                    )
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                    ast_review = AssertionReviewStatus.QUARANTINED

            # 3. Factual assertions strictly require non-empty evidence passages
            if ast.assertion_type == AssertionType.FACTUAL:
                if not ast.evidence_passages:
                    ast_violations.append(
                        f"Factual assertion in section '{ast.section}' has empty or missing evidence passages: '{ast.assertion_text[:60]}'"
                    )
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                    ast_review = AssertionReviewStatus.QUARANTINED
                elif any(not ep or not ep.strip() for ep in ast.evidence_passages):
                    ast_violations.append(
                        f"Factual assertion in section '{ast.section}' contains an empty evidence passage."
                    )
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                    ast_review = AssertionReviewStatus.QUARANTINED

            # 4. Validate attached evidence passages (content correspondence + claim/source traceability)
            if ast.evidence_passages:
                for ep in ast.evidence_passages:
                    ep_violations = cls._validate_evidence_passage(
                        ep=ep,
                        ast=ast,
                        mapped_claims=mapped_claims,
                        filtered_ast_numbers=filtered_ast_numbers,
                        ast_words=ast_words,
                        raw_ast_words=raw_ast_words,
                        sources_by_id=sources_by_id,
                    )
                    if ep_violations:
                        ast_violations.extend(ep_violations)
                        if ast_status == VerificationStatus.VERIFIED:
                            ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                        ast_review = AssertionReviewStatus.QUARANTINED

            # 5. Mandatory mapping & correspondence for FACTUAL assertions OR any assertion with factual premise
            has_premise = cls.has_factual_premise(ast.assertion_text)
            requires_mapping = (ast.assertion_type == AssertionType.FACTUAL) or has_premise

            if requires_mapping:
                if not ast.claim_ids:
                    if ast.assertion_type == AssertionType.FACTUAL:
                        ast_violations.append(
                            f"Factual assertion in section '{ast.section}' has no mapped claim IDs: '{ast.assertion_text[:60]}'"
                        )
                    else:
                        if filtered_ast_numbers:
                            ast_violations.append(
                                f"{ast.assertion_type.value.capitalize()} assertion introduces unverified numerical premises: "
                                f"{', '.join(sorted(filtered_ast_numbers))}"
                            )
                        if ast.assertion_type == AssertionType.PRESENTATION:
                            ast_violations.append(
                                f"Presentation assertion in section '{ast.section}' contains ungrounded factual statement "
                                f"but lacks mapped verified claims: '{ast.assertion_text[:60]}'"
                            )
                        else:
                            ast_violations.append(
                                f"{ast.assertion_type.value.capitalize()} assertion contains ungrounded factual premise "
                                f"but lacks mapped verified claims: '{ast.assertion_text[:60]}'"
                            )
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                    ast_review = AssertionReviewStatus.QUARANTINED
                elif mapped_claims:
                    correspondence_violations = cls._validate_claim_correspondence(
                        ast=ast,
                        mapped_claims=mapped_claims,
                        filtered_ast_numbers=filtered_ast_numbers,
                        ast_words=ast_words,
                    )
                    if correspondence_violations:
                        ast_violations.extend(correspondence_violations)
                        if ast_status == VerificationStatus.VERIFIED:
                            ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
                        ast_review = AssertionReviewStatus.QUARANTINED

            if ast_violations:
                ast_review = AssertionReviewStatus.QUARANTINED
                if ast_status == VerificationStatus.VERIFIED:
                    ast_status = VerificationStatus.HUMAN_REVIEW_REQUIRED
            else:
                ast_review = AssertionReviewStatus.APPROVED
                ast_status = VerificationStatus.VERIFIED

            per_index_violations.append(ast_violations)
            per_index_statuses.append(ast_status)
            per_index_reviews.append(ast_review)

        cls._check_section_level_grounding(
            script.assertions,
            claims_by_id,
            per_index_violations,
            per_index_statuses,
            per_index_reviews,
        )

        for idx, ast in enumerate(script.assertions):
            ast_violations = per_index_violations[idx]
            ast_status = per_index_statuses[idx]
            ast_review = per_index_reviews[idx]
            if ast_violations:
                violations.extend(ast_violations)

            validated_assertions.append(
                ScriptAssertion(
                    id=ast.id,
                    script_id=ast.script_id,
                    section=ast.section,
                    assertion_text=ast.assertion_text,
                    assertion_type=ast.assertion_type,
                    claim_ids=ast.claim_ids,
                    source_ids=ast.source_ids,
                    evidence_passages=ast.evidence_passages,
                    verification_status=ast_status,
                    review_status=ast_review,
                    unsupported_reasons=tuple(ast_violations),
                )
            )

        return (len(violations) == 0, violations, validated_assertions)

    @classmethod
    def validate_script_against_claims(
        cls,
        script: HinglishScript | str,
        verified_claims: Sequence[FactualClaim],
        sources: Sequence[ResearchSource] | None = None,
    ) -> tuple[bool, list[str]]:
        """Validate script factual grounding against verified claims and optional sources.

        Guarantees:
        - Factual assertions and factual premises explicitly map to VERIFIED claims with evidence.
        - Blanket unmapped claims are eliminated.
        - Old scripts lacking assertion-level provenance cannot silently receive production approval.
        - Unmapped numbers, conflicting claims, or unsupported assertions trigger quarantine.
        """
        violations: list[str] = []

        if isinstance(script, HinglishScript):
            script_text = script.full_text
            script_words = set(re.findall(r"[a-z0-9]{4,}", script_text.lower()))
            filtered_script_numbers = cls._filter_non_editorial_numbers(script_text)

            all_verified_numbers: set[str] = set()
            for c in verified_claims:
                if c.verification_status == VerificationStatus.VERIFIED:
                    all_verified_numbers.update(cls.extract_numbers(c.claim_text))
                    all_verified_numbers.update(cls.extract_numbers(c.evidence_text))

            # 1. Section & full_text reconciliation + fail-closed provenance + assertion-level grounding
            violations.extend(cls._validate_script_section_reconciliation(script))

            mapped_claim_ids = sorted(
                {cid for a in script.assertions for cid in a.claim_ids if cid}
                | set(script.claim_mappings)
            )
            if not script.is_mock and mapped_claim_ids:
                if not sources:
                    violations.append(
                        "Source records are missing or empty; cannot verify provenance of mapped claims on a non-mock script."
                    )
                else:
                    claims_by_id = {c.id: c for c in verified_claims}
                    uncorroborated_ids = [
                        cid
                        for cid in mapped_claim_ids
                        if cid in claims_by_id
                        and claims_by_id[cid].verification_status == VerificationStatus.VERIFIED
                        and not _is_independently_corroborated_or_primary(claims_by_id[cid], sources)
                    ]
                    if uncorroborated_ids:
                        violations.append(
                            "Mapped claim(s) lack independent corroboration or valid primary-source provenance "
                            f"({', '.join(uncorroborated_ids)})."
                        )

            if script.assertions:
                _, ast_violations, _ = cls.validate_assertion_grounding(
                    script, verified_claims, sources=sources
                )
                for av in ast_violations:
                    if av not in violations:
                        violations.append(av)

                # Blanket claim mapping check: every claim in claim_mappings must belong to an assertion
                assertion_claim_ids = {cid for a in script.assertions for cid in a.claim_ids if cid}
                blanket_unmapped = set(script.claim_mappings) - assertion_claim_ids
                if blanket_unmapped:
                    violations.append(
                        f"Script contains blanket claim mappings not associated with any specific assertion: "
                        f"{', '.join(sorted(blanket_unmapped))}"
                    )
            else:
                # No assertions on script
                if not script.is_mock:
                    violations.append(
                        "Script lacks assertion-level provenance. Production approval blocked."
                    )
                else:
                    # Legacy mock script without assertions
                    if not script.claim_mappings:
                        pass

            # 2. Check for script-wide ungrounded numbers
            unsupported_numbers = filtered_script_numbers - all_verified_numbers
            if unsupported_numbers and not any("unverified numbers" in v.lower() for v in violations):
                violations.append(
                    f"Script contains unverified numbers or statistics unmapped to verified claims: "
                    f"{', '.join(sorted(unsupported_numbers))}"
                )

            # 3. Check for conflicting claims
            for claim in verified_claims:
                if claim.verification_status == VerificationStatus.CONFLICTING:
                    if claim.id in script.claim_mappings:
                        violations.append(f"Script maps to conflicting claim: {claim.claim_text[:80]}")
                    claim_words = set(re.findall(r"[a-z0-9]{4,}", claim.claim_text.lower())) - cls.STOPWORDS
                    if len(claim_words & script_words) >= 3:
                        violations.append(
                            f"Script relies on conflicting claim: {claim.claim_text[:80]}... ({claim.conflict_notes})"
                        )
                elif claim.verification_status in (VerificationStatus.UNVERIFIED, VerificationStatus.PARTIALLY_VERIFIED):
                    topic_headline_words = set(re.findall(r"[a-z0-9]{4,}", script.hook.lower()))
                    claim_words = set(re.findall(r"[a-z0-9]{4,}", claim.claim_text.lower())) - cls.STOPWORDS
                    if claim_words and claim_words.issubset(topic_headline_words):
                        continue
                    mapped_words = set()
                    for mc in verified_claims:
                        if mc.id in script.claim_mappings and mc.verification_status == VerificationStatus.VERIFIED:
                            mapped_words.update(re.findall(r"[a-z0-9]{4,}", mc.claim_text.lower()))
                    distinct_unverified = claim_words - mapped_words - cls.STOPWORDS
                    if len(distinct_unverified & script_words) >= 3:
                        violations.append(
                            f"Script asserts unverified or partially verified claim as fact: {claim.claim_text[:80]}..."
                        )

        else:
            # String script fallback (for simple string text validations)
            script_text = script
            has_verified_claim = any(
                c.verification_status == VerificationStatus.VERIFIED for c in verified_claims
            )
            if not has_verified_claim:
                violations.append("Topic lacks any verified factual claims to ground the script.")

            script_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", script_text))
            filtered_script_numbers = {
                num for num in script_numbers if num not in {"1", "2", "3", "4", "5", "45", "60"}
            }

            verified_numbers: set[str] = set()
            for claim in verified_claims:
                if claim.verification_status == VerificationStatus.VERIFIED:
                    verified_numbers.update(re.findall(r"\b\d+(?:\.\d+)?%?\b", claim.claim_text))
                    verified_numbers.update(re.findall(r"\b\d+(?:\.\d+)?%?\b", claim.evidence_text))

            unsupported_numbers = filtered_script_numbers - verified_numbers
            if unsupported_numbers:
                violations.append(
                    f"Script contains unverified numbers or statistics: {', '.join(sorted(unsupported_numbers))}"
                )

            for claim in verified_claims:
                if claim.verification_status == VerificationStatus.CONFLICTING:
                    claim_words = (
                        set(re.findall(r"[a-z0-9]{4,}", claim.claim_text.lower())) - cls.STOPWORDS
                    )
                    script_words = set(re.findall(r"[a-z0-9]{4,}", script_text.lower()))
                    if len(claim_words & script_words) >= 3:
                        violations.append(
                            f"Script relies on conflicting claim: {claim.claim_text[:80]}... ({claim.conflict_notes})"
                        )

        return (len(violations) == 0, violations)
