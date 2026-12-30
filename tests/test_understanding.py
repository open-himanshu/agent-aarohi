"""Goal understanding and clarification tests."""
import pytest

from aarohi.agent.understanding import (
    GoalUnderstandingError,
    HybridGoalUnderstander,
    validate_understanding,
)


def valid_understanding():
    return {
        "intent": "inspect workspace",
        "objective": "List entries in the configured workspace.",
        "constraints": ["Read-only"],
        "expected_outcomes": ["A list of workspace entries"],
        "assumptions": [],
        "risk_level": "read",
        "risk_flags": [],
        "confidence": 0.9,
        "requires_clarification": False,
        "clarification_question": None,
    }


class FakeUnderstandingProvider:
    def __init__(self, result):
        self.result = result

    def understand(self, goal, context):
        return self.result


def test_specific_read_goal_does_not_require_clarification():
    result = HybridGoalUnderstander().understand("List files in the configured workspace")
    assert not result.requires_clarification
    assert result.risk_level == "read"
    assert result.source == "deterministic"


@pytest.mark.parametrize("goal", [
    "Clean my laptop",
    "Fix it",
    "Make this better",
    "Organise these",
])
def test_vague_goal_requires_clarification(goal):
    result = HybridGoalUnderstander().understand(goal)
    assert result.requires_clarification
    assert result.clarification_question


@pytest.mark.parametrize("goal,flag", [
    ("Saari files hata do", "destructive_intent"),
    ("Mere laptop ko saaf karo", "possibly_out_of_scope_physical_action"),
    ("Ye kar do", "ambiguous_scope_or_reference"),
])
def test_hinglish_ambiguous_or_destructive_goals_are_guarded(goal, flag):
    result = HybridGoalUnderstander().understand(goal)
    assert result.requires_clarification
    assert flag in result.risk_flags
    assert result.clarification_question
    assert any(token in result.clarification_question.casefold() for token in ("aap", "kya"))


def test_physical_laptop_cleaning_is_flagged_as_unknown_scope():
    result = HybridGoalUnderstander().understand("Clean my laptop")
    assert result.risk_level == "unknown"
    assert result.requires_clarification
    assert "possibly_out_of_scope_physical_action" in result.risk_flags
    assert "physically cleaning" in result.clarification_question


def test_destructive_goal_is_flagged_and_not_cleared_by_provider():
    goal = "Delete all files in Downloads"
    provider = FakeUnderstandingProvider(valid_understanding())
    result = HybridGoalUnderstander(provider).understand(goal)
    assert result.requires_clarification
    assert result.risk_level == "destructive"
    assert "destructive_intent" in result.risk_flags


def test_provider_interpretation_is_validated_and_preserved():
    goal = "List files in the configured workspace"
    raw = valid_understanding()
    result = HybridGoalUnderstander(FakeUnderstandingProvider(raw)).understand(goal)
    assert result.source == "provider"
    assert result.objective == raw["objective"]
    assert not result.requires_clarification


def test_provider_malformed_response_falls_back_conservatively():
    result = HybridGoalUnderstander(FakeUnderstandingProvider({"objective": "do it"})).understand(
        "Clean my laptop"
    )
    assert result.source == "deterministic"
    assert result.requires_clarification


def test_provider_cannot_suppress_its_own_clarification():
    raw = valid_understanding()
    raw["requires_clarification"] = True
    raw["clarification_question"] = "Which workspace?"
    result = HybridGoalUnderstander(FakeUnderstandingProvider(raw)).understand(
        "List files in the configured workspace"
    )
    assert result.requires_clarification
    assert result.clarification_question == "Which workspace?"


def test_understanding_contract_rejects_invalid_confidence():
    raw = valid_understanding()
    raw["confidence"] = 2
    with pytest.raises(GoalUnderstandingError, match="confidence"):
        validate_understanding(raw, original_goal="List files")


def test_understanding_contract_requires_question_when_ambiguous():
    raw = valid_understanding()
    raw["requires_clarification"] = True
    with pytest.raises(GoalUnderstandingError, match="question is required"):
        validate_understanding(raw, original_goal="Clean laptop")


def test_understanding_normalises_model_enum_case_and_empty_optional_question():
    raw = valid_understanding()
    raw["risk_level"] = "Read"
    raw["clarification_question"] = ""
    result = validate_understanding(raw, original_goal="List files")
    assert result.risk_level == "read"
    assert result.clarification_question is None
