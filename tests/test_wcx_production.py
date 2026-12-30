"""Tests for the local WealthCodeX production flow without external services."""
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aarohi.skills.wealthcodex import production
from aarohi.skills.wealthcodex.models import AssertionReviewStatus, CheckSeverity, ScriptStatus


def test_blocked_editorial_never_synthesizes(tmp_path, monkeypatch):
    service = MagicMock()
    service.run_daily_pipeline.return_value = {"production_eligible": False, "is_mock": True}
    renderer = MagicMock()
    monkeypatch.setattr(production, "render_video", renderer)
    output = tmp_path / "draft"

    result = production.produce_daily_video(
        service=service, category=None, output=output, profile_path=tmp_path / "profile.json",
        project_root=tmp_path,
    )

    assert result["status"] == "blocked"
    assert not output.exists()
    renderer.assert_not_called()


def test_approved_editorial_uses_profile_and_renders(tmp_path, monkeypatch):
    script = SimpleNamespace(
        id="script-1", topic_id="topic-1", is_mock=False, status=ScriptStatus.APPROVED,
        assertions=[SimpleNamespace(review_status=AssertionReviewStatus.APPROVED)],
        full_text="One Two Three Four Five", hook="One", setup="Two", core_insight="Three",
        takeaway="Four", call_to_action="Five",
    )
    service = MagicMock()
    service.run_daily_pipeline.return_value = {
        "production_eligible": True, "is_mock": False,
        "selected_topic": {"id": "topic-1"}, "script": {"id": "script-1"},
    }
    service.get_script_by_topic.return_value = script
    service.get_quality_checks_for_script.return_value = [
        SimpleNamespace(passed=True, severity=CheckSeverity.CRITICAL),
    ]
    service.get_sources_for_topic.return_value = []
    profile = SimpleNamespace(
        voice_provider="google_gemini", voice_model="model", voice_id="Kore",
        voice_profile_id="aarohi", presenter_delivery="soft", language="hi-IN",
        validate_avatar_asset=MagicMock(return_value=tmp_path / "portrait.png"),
    )
    monkeypatch.setattr(production, "load_identity_profile", MagicMock(return_value=profile))
    renderer = MagicMock(return_value=48.0)
    monkeypatch.setattr(production, "render_video", renderer)
    output = tmp_path / "draft"

    result = production.produce_daily_video(
        service=service, category=None, output=output, profile_path=tmp_path / "profile.json",
        project_root=tmp_path,
    )

    assert result["status"] == "rendered" and result["published"] is False
    renderer.assert_called_once_with(
        script, None, tmp_path / "portrait.png", output / "video.mp4",
        preview_label="SILENT PREVIEW • AI presenter",
    )
    assert result["voice"] == "pending"
    assert (output / "manifest.json").is_file()


def test_render_rejects_short_narration(tmp_path):
    narration = tmp_path / "short.wav"
    with wave.open(str(narration), "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x00")
    with pytest.raises(ValueError, match="expected 45"):
        production.render_video(None, narration, tmp_path / "portrait.png", tmp_path / "video.mp4")


def test_cli_produce_runs_without_voice_configuration(tmp_path, monkeypatch, capsys):
    from aarohi.cli import main

    settings = SimpleNamespace(database_path=tmp_path / "test.db", ollama_model="test", ollama_url="http://localhost:11434")
    monkeypatch.setattr("aarohi.cli.load_settings", MagicMock(return_value=settings))
    monkeypatch.setattr("aarohi.cli.initialise", MagicMock())
    monkeypatch.setattr(production, "produce_daily_video", MagicMock(return_value={"status": "rendered", "voice": "pending"}))
    assert main(["wcx", "produce", "--output", str(tmp_path / "draft")]) == 0
    assert '"pending"' in capsys.readouterr().out
