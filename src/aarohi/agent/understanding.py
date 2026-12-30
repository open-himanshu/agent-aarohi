"""Natural-language goal understanding and clarification contracts.

The model may interpret language, but deterministic guards decide whether a goal
is sufficiently specific to proceed to planning.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Protocol


class GoalUnderstandingError(ValueError):
    """Raised when an understanding proposal violates its contract."""


@dataclass(frozen=True)
class GoalUnderstanding:
    original_goal: str
    intent: str
    objective: str
    constraints: tuple[str, ...]
    expected_outcomes: tuple[str, ...]
    assumptions: tuple[str, ...]
    risk_level: str
    risk_flags: tuple[str, ...]
    confidence: float
    requires_clarification: bool
    clarification_question: str | None
    source: str = "provider"

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        for key in ("constraints", "expected_outcomes", "assumptions", "risk_flags"):
            result[key] = list(result[key])
        return result


class UnderstandingProvider(Protocol):
    def understand(self, goal: str, context: Sequence[Mapping[str, object]]) -> object:
        """Return untrusted structured understanding data."""


def _text(value: object, field: str, *, maximum: int = 500) -> str:
    if not isinstance(value, str):
        raise GoalUnderstandingError(f"{field} must be text")
    value = value.strip()
    if not value or len(value) > maximum:
        raise GoalUnderstandingError(f"{field} must contain 1 to {maximum} characters")
    return value


def _string_list(value: object, field: str, *, maximum_items: int = 10) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > maximum_items:
        raise GoalUnderstandingError(f"{field} must be a list of at most {maximum_items} items")
    return tuple(_text(item, field, maximum=300) for item in value)


def validate_understanding(raw: object, *, original_goal: str) -> GoalUnderstanding:
    if not isinstance(raw, Mapping):
        raise GoalUnderstandingError("Understanding must be a JSON object")
    expected = {
        "intent", "objective", "constraints", "expected_outcomes", "assumptions",
        "risk_level", "risk_flags", "confidence", "requires_clarification",
        "clarification_question",
    }
    if set(raw) != expected:
        raise GoalUnderstandingError("Understanding contains missing or unexpected fields")
    intent = _text(raw["intent"], "intent")
    objective = _text(raw["objective"], "objective", maximum=1000)
    constraints = _string_list(raw["constraints"], "constraints")
    outcomes = _string_list(raw["expected_outcomes"], "expected_outcomes")
    assumptions = _string_list(raw["assumptions"], "assumptions")
    flags = _string_list(raw["risk_flags"], "risk_flags")
    risk = raw["risk_level"]
    if not isinstance(risk, str):
        raise GoalUnderstandingError("risk_level is unsupported")
    risk = risk.strip().lower()
    if risk not in {"read", "reversible", "external", "destructive", "unknown"}:
        raise GoalUnderstandingError("risk_level is unsupported")
    confidence = raw["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise GoalUnderstandingError("confidence must be a number between 0 and 1")
    needs_clarification = raw["requires_clarification"]
    if not isinstance(needs_clarification, bool):
        raise GoalUnderstandingError("requires_clarification must be boolean")
    question = raw["clarification_question"]
    if question == "" and not needs_clarification:
        question = None
    elif question is not None:
        question = _text(question, "clarification_question", maximum=500)
    if needs_clarification and question is None:
        raise GoalUnderstandingError("A clarification question is required")
    if not needs_clarification and question is not None:
        raise GoalUnderstandingError("Clarification question must be null when not required")
    return GoalUnderstanding(
        original_goal.strip(), intent, objective, constraints, outcomes, assumptions,
        risk, flags, float(confidence), needs_clarification, question,
    )


class DeterministicGoalUnderstander:
    """Conservative English/Roman-Hinglish baseline; never assumes missing scope."""

    _vague_patterns = (
        r"\b(clean|tidy|organize|organise|optimise|optimize|fix|improve|handle|sort|saaf)\b",
        r"\b(it|this|that|these|those|ye|yeh|woh|wo|isko|usko|isse|usse)\b",
        r"\b(make it better|do the needful|take care of it)\b",
    )
    _destructive = re.compile(
        r"\b(delete|erase|wipe|destroy|permanently remove|format|hata(?:\s+do)?|"
        r"hatao|mita(?:\s+do)?|mitao|delete\s+karo)\b", re.IGNORECASE,
    )
    _external = re.compile(
        r"\b(send|publish|post|email|message|buy|purchase|submit|bhejo|share\s+karo|"
        r"post\s+karo|publish\s+karo|email\s+karo|message\s+bhejo|kharido)\b", re.IGNORECASE,
    )
    _mutation = re.compile(
        r"\b(create|edit|modify|move|rename|write|install|change|banao|bana\s+do|"
        r"likho|likh\s+do|shift\s+karo|move\s+karo|rename\s+karo|naam\s+badlo|"
        r"badlo|edit\s+karo)\b", re.IGNORECASE,
    )

    def understand(self, goal: str) -> GoalUnderstanding:
        cleaned = _text(goal, "goal", maximum=4000)
        vague = any(re.search(pattern, cleaned, re.IGNORECASE) for pattern in self._vague_patterns)
        physical_clean = bool(
            re.search(r"\b(clean|saaf)\b.*\b(laptop|computer|pc)\b", cleaned, re.IGNORECASE)
            or re.search(r"\b(laptop|computer|pc)\b.*\b(clean|saaf)\b", cleaned, re.IGNORECASE)
        )
        destructive = bool(self._destructive.search(cleaned))
        external = bool(self._external.search(cleaned))
        mutation = bool(self._mutation.search(cleaned))
        risk = "destructive" if destructive else "external" if external else (
            "unknown" if physical_clean else "reversible" if mutation else "read"
        )
        flags = []
        if destructive:
            flags.append("destructive_intent")
        if external:
            flags.append("external_side_effect")
        if vague:
            flags.append("ambiguous_scope_or_reference")
        if physical_clean:
            flags.append("possibly_out_of_scope_physical_action")
        needs_clarification = vague or destructive or risk == "unknown"
        hinglish = bool(re.search(
            r"\b(karo|kijiye|banao|bana|hata|hatao|mita|saaf|padh|dikhao|mere|meri|"
            r"ki|ko|ye|yeh|woh|wo|batao|bhejo)\b", cleaned, re.IGNORECASE,
        ))
        question = None
        if destructive:
            question = (
                "Is request mein deletion/destructive action ka intent lag raha hai. Current policy "
                "ise allow nahi karti. Kya main pehle read-only file inventory dikhaun ya reversible "
                "alternative suggest karun?" if hinglish else
                "This request appears to involve deletion or another destructive action, "
                "which Aarohi's current policy does not permit. Would you like a read-only "
                "inventory or a reversible alternative instead?"
            )
        elif physical_clean:
            question = (
                "Aapka matlab laptop ko physically saaf karna hai, unwanted files dhoondhna hai, "
                "ya files organise karni hain? Aarohi abhi sirf configured workspace ke andar "
                "kaam kar sakti hai. Agar files ki baat hai, folder aur expected result specify kijiye."
                if hinglish else
                "Do you mean physically cleaning the laptop, finding unwanted files, or "
                "organising files? Aarohi currently works only inside its configured workspace. "
                "If you mean files, specify the folder and the outcome you want."
            )
        elif vague:
            question = (
                "Aap exactly kis file, folder ya application par kaam karwana chahte hain? Scope "
                "aur expected result specify kijiye." if hinglish else
                "What exactly should I work on, and which folder, file, application or "
                "outcome do you mean? Please specify the scope."
            )
        return GoalUnderstanding(
            original_goal=cleaned,
            intent=" ".join(cleaned.split()[:12]),
            objective=cleaned,
            constraints=(),
            expected_outcomes=(),
            assumptions=(),
            risk_level=risk,
            risk_flags=tuple(flags),
            confidence=0.45 if needs_clarification else 0.65,
            requires_clarification=needs_clarification,
            clarification_question=question,
            source="deterministic",
        )


class HybridGoalUnderstander:
    """Use a provider for interpretation, with deterministic safety overrides."""

    def __init__(self, provider: UnderstandingProvider | None = None):
        self.provider = provider
        self.fallback = DeterministicGoalUnderstander()

    def understand(
        self, goal: str, context: Sequence[Mapping[str, object]] = (),
    ) -> GoalUnderstanding:
        baseline = self.fallback.understand(goal)
        if self.provider is None:
            return baseline
        try:
            raw = self.provider.understand(goal.strip(), context)
            parsed = validate_understanding(raw, original_goal=goal)
        except Exception:  # noqa: BLE001 - provider boundary must fail closed
            return baseline
        # Deterministic guards can only increase caution, never be overruled by a model.
        if baseline.requires_clarification:
            return GoalUnderstanding(
                **{
                    **parsed.__dict__,
                    "requires_clarification": True,
                    "clarification_question": baseline.clarification_question,
                    "risk_level": baseline.risk_level,
                    "risk_flags": tuple(sorted(set(parsed.risk_flags) | set(baseline.risk_flags))),
                    "source": "hybrid_guarded",
                }
            )
        if baseline.risk_level == "destructive" or parsed.risk_level == "destructive":
            return GoalUnderstanding(
                **{
                    **parsed.__dict__,
                    "risk_level": "destructive",
                    "risk_flags": tuple(sorted(set(parsed.risk_flags) | {"destructive_intent"})),
                    "requires_clarification": True,
                    "clarification_question": (
                        "This request appears to involve a destructive action, which current "
                        "policy denies. Would you like a read-only inventory or reversible alternative?"
                    ),
                    "source": "hybrid_guarded",
                }
            )
        return parsed
