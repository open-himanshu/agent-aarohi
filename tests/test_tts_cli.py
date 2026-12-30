"""Explicit TTS CLI wiring tests; provider requests are mocked."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from aarohi.cli import _synthesize_speech, main


def test_tts_command_requires_free_tier_ack_before_loading_settings(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        "aarohi.cli.load_settings",
        lambda: (_ for _ in ()).throw(AssertionError("settings must not load before acknowledgement")),
    )

    assert main(["tts", "synthesize", "Hello", "--output", "out.wav"]) == 2

    assert "billing status cannot be checked" in capsys.readouterr().err


def test_synthesis_uses_profile_model_voice_and_requested_delivery(tmp_path: Path, monkeypatch) -> None:
    profile_path = Path(__file__).parents[1] / "assets" / "identity" / "aarohi" / "profile.json"
    provider = MagicMock()
    destination = tmp_path / "generated.wav"
    provider.synthesize.return_value = destination
    factory = MagicMock(return_value=provider)
    monkeypatch.setattr("aarohi.cli.create_speech_synthesis_provider", factory)
    result = _synthesize_speech(
        text="Aaj ek exciting update hai.",
        delivery_mode="presenter",
        output_path=str(destination),
    )

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    factory.assert_called_once_with(
        provider=profile["voice_provider"],
        model=profile["voice_model"],
        voice_id=profile["voice_id"],
    )
    provider.synthesize.assert_called_once_with(
        text="Aaj ek exciting update hai.",
        voice_profile_id=profile["voice_profile_id"],
        delivery=profile["presenter_delivery"],
        language=profile["language"],
        output_path=destination,
    )
    assert result == {
        "status": "synthesized",
        "output": str(destination),
        "provider": profile["voice_provider"],
        "model": profile["voice_model"],
        "voice_id": profile["voice_id"],
        "delivery_mode": "presenter",
    }

