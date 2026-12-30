"""Tests for local LLM provider adapters."""
import json
from urllib.error import URLError

import pytest

from aarohi.agent.providers import OllamaPlannerProvider, ProviderError


def valid_proposal():
    return {
        "version": 1,
        "goal": "Inspect workspace",
        "rationale": "Read-only inspection first.",
        "steps": [{
            "step_id": "inspect",
            "description": "Capture goal.",
            "tool_name": "planning.capture_goal",
            "arguments": {"goal": "Inspect workspace"},
            "expected_result": "Goal captured.",
        }],
    }


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size=-1):
        return self.payload[:size]


def test_ollama_provider_posts_json_and_parses_proposal(monkeypatch):
    proposal = valid_proposal()
    response_body = json.dumps({
        "message": {"content": json.dumps(proposal)}
    }).encode()
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data)
        return FakeResponse(response_body)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = OllamaPlannerProvider("qwen3.5:9b")
    result = provider.propose("Inspect workspace", [{"content": "trusted memory"}])

    assert result == proposal
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["body"]["format"] == "json"
    assert captured["body"]["stream"] is False
    assert captured["body"]["keep_alive"] == 0
    user_payload = json.loads(captured["body"]["messages"][1]["content"])
    assert user_payload["goal"] == "Inspect workspace"
    assert user_payload["context"] == [{"content": "trusted memory"}]
    assert user_payload["available_tools"] == []


def test_provider_rejects_non_local_endpoint():
    with pytest.raises(ValueError, match="local machine"):
        OllamaPlannerProvider("model", base_url="http://192.168.1.10:11434")


def test_provider_rejects_invalid_limits():
    with pytest.raises(ValueError):
        OllamaPlannerProvider("model", timeout_seconds=0.1)
    with pytest.raises(ValueError):
        OllamaPlannerProvider("model", context_window=512)


def test_provider_maps_connection_errors_without_leaking_details(monkeypatch):
    def broken(*args, **kwargs):
        raise URLError("sensitive internal detail")

    monkeypatch.setattr("urllib.request.urlopen", broken)
    with pytest.raises(ProviderError, match="unavailable") as error:
        OllamaPlannerProvider("model").propose("goal", [])
    assert "sensitive internal detail" not in str(error.value)


def test_provider_rejects_malformed_envelope(monkeypatch):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse(b'{"message":{"content":"not json"}}'),
    )
    with pytest.raises(ProviderError, match="invalid structured"):
        OllamaPlannerProvider("model").propose("goal", [])


def test_provider_rejects_non_object_proposal(monkeypatch):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse(
            json.dumps({"message": {"content": "[]"}}).encode()
        ),
    )
    with pytest.raises(ProviderError, match="JSON object"):
        OllamaPlannerProvider("model").propose("goal", [])


def test_provider_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse(b" " * 2_000_001),
    )
    with pytest.raises(ProviderError, match="2 MB"):
        OllamaPlannerProvider("model").propose("goal", [])


def test_provider_factory_includes_registered_tool_catalogue(tmp_path, monkeypatch):
    from aarohi.agent.providers import build_planner_provider
    from aarohi.config import load_settings
    from aarohi.security.policy import Risk
    from aarohi.tools.registry import ToolRegistry, ToolSpec

    monkeypatch.delenv("AAROHI_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("AAROHI_HOME", raising=False)
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    registry = ToolRegistry()
    registry.register(ToolSpec(
        "filesystem.list", "List workspace files", Risk.READ,
        lambda path: {"path": path}, {"path": str}, frozenset({"path"}),
    ))
    provider = build_planner_provider(settings, registry)
    assert isinstance(provider, OllamaPlannerProvider)
    assert provider.tools[0]["name"] == "filesystem.list"
    assert provider.tools[0]["risk"] == "read"
    assert provider.keep_alive == "2m"


def test_disabled_provider_factory_returns_none(tmp_path, monkeypatch):
    from aarohi.agent.providers import build_planner_provider
    from aarohi.config import load_settings
    from aarohi.tools.registry import ToolRegistry

    monkeypatch.setenv("AAROHI_LLM_PROVIDER", "disabled")
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    assert build_planner_provider(settings, ToolRegistry()) is None


def test_ollama_goal_understanding_posts_context_and_parses_json(monkeypatch):
    from aarohi.agent.understanding import validate_understanding

    proposal = {
        "intent": "inspect workspace",
        "objective": "List workspace entries",
        "constraints": ["Read-only"],
        "expected_outcomes": ["Entry list"],
        "assumptions": [],
        "risk_level": "read",
        "risk_flags": [],
        "confidence": 0.9,
        "requires_clarification": False,
        "clarification_question": None,
    }
    response_body = json.dumps({
        "message": {"content": json.dumps(proposal)}
    }).encode()
    captured = {}

    def fake_urlopen(request, timeout):
        captured["body"] = json.loads(request.data)
        return FakeResponse(response_body)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = OllamaPlannerProvider("mistral:latest")
    raw = provider.understand("List workspace entries", [{"content": "confirmed"}])
    result = validate_understanding(raw, original_goal="List workspace entries")
    assert result.intent == "inspect workspace"
    assert captured["body"]["options"]["num_predict"] <= 700
    user_payload = json.loads(captured["body"]["messages"][1]["content"])
    assert user_payload["context"] == [{"content": "confirmed"}]


def test_provider_catalogue_includes_argument_semantics_and_defaults(tmp_path, monkeypatch):
    from aarohi.agent.providers import build_planner_provider
    from aarohi.config import load_settings
    from aarohi.tools.filesystem import build_filesystem_registry

    monkeypatch.delenv("AAROHI_LLM_PROVIDER", raising=False)
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    registry, _ = build_filesystem_registry(settings.workspace)
    provider = build_planner_provider(settings, registry)
    tools = {tool["name"]: tool for tool in provider.tools}
    listing = tools["filesystem.list"]
    assert listing["defaults"] == {"path": ".", "limit": 100}
    assert "Use '.'" in listing["argument_descriptions"]["path"]
    assert "list files" in listing["capabilities"]


def test_ollama_provider_filters_catalogue_to_goal_matched_candidates(monkeypatch):
    proposal = valid_proposal()
    response_body = json.dumps({
        "message": {"content": json.dumps(proposal)}
    }).encode()
    captured = {}

    def fake_urlopen(request, timeout):
        captured["body"] = json.loads(request.data)
        return FakeResponse(response_body)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = OllamaPlannerProvider("model", tools=[
        {"name": "filesystem.list", "risk": "read"},
        {"name": "filesystem.read", "risk": "read"},
        {"name": "filesystem.delete", "risk": "destructive"},
    ])
    provider.propose("List files", [{
        "aarohi_internal": "tool_candidates_v1",
        "tool_names": ["filesystem.list", "planning.capture_goal"],
    }])
    payload = json.loads(captured["body"]["messages"][1]["content"])
    assert [item["name"] for item in payload["available_tools"]] == ["filesystem.list"]
