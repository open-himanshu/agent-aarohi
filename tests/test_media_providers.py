"""Tests for provider-neutral speech synthesis and the Gemini TTS adapter."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from aarohi.providers.media import (
    GeminiSpeechSynthesisProvider,
    SpeechSynthesisError,
    create_speech_synthesis_provider,
)

_WAV_BYTES = b"RIFF\x00\x00\x00\x00WAVEfmt "


def _response_with_audio(audio: bytes = _WAV_BYTES) -> MagicMock:
    encoded_audio = base64.b64encode(audio).decode("ascii")
    payload = {
        "steps": [
            {
                "type": "model_output",
                "content": [{"type": "audio", "data": encoded_audio}],
            }
        ]
    }
    response = MagicMock()
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    response.read.return_value = json.dumps(payload).encode("utf-8")
    return response


def _provider() -> GeminiSpeechSynthesisProvider:
    return GeminiSpeechSynthesisProvider(
        api_key="test-secret",
        model="gemini-3.8-flash-tts",
        voice_id="Kore",
    )


def test_factory_selects_gemini_from_profile_values() -> None:
    provider = create_speech_synthesis_provider(
        provider="google_gemini",
        model="gemini-3.8-flash-tts",
        voice_id="Kore",
        api_key="test-secret",
    )

    assert isinstance(provider, GeminiSpeechSynthesisProvider)
    assert provider.model == "gemini-3.8-flash-tts"
    assert provider.voice_id == "Kore"


def test_factory_rejects_unregistered_provider() -> None:
    with pytest.raises(SpeechSynthesisError, match="Unsupported speech provider"):
        create_speech_synthesis_provider(
            provider="future_provider",
            model="model-v1",
            voice_id="voice-1",
            api_key="test-secret",
        )


def test_factory_reads_key_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")

    provider = create_speech_synthesis_provider(
        provider="google_gemini",
        model="gemini-3.8-flash-tts",
        voice_id="Kore",
    )

    assert isinstance(provider, GeminiSpeechSynthesisProvider)


def test_factory_fails_without_key() -> None:
    with (
        patch.dict("os.environ", {}, clear=True),
        pytest.raises(SpeechSynthesisError, match="API key is not configured"),
    ):
        create_speech_synthesis_provider(
            provider="google_gemini",
            model="gemini-3.8-flash-tts",
            voice_id="Kore",
        )


def test_synthesize_sends_provider_request_and_writes_wav(tmp_path: Path) -> None:
    destination = tmp_path / "generated.wav"
    with patch("aarohi.providers.media.urlopen", return_value=_response_with_audio()) as request:
        result = _provider().synthesize(
            text="Hi, main Aarohi hoon.",
            voice_profile_id="aarohi-female-hinglish-v1",
            delivery="Soft and natural.",
            language="hi-IN",
            output_path=destination,
        )

    assert result == destination
    assert destination.read_bytes() == _WAV_BYTES
    request_obj = request.call_args.args[0]
    body = json.loads(request_obj.data.decode("utf-8"))
    assert request_obj.full_url.endswith("/v1beta/interactions")
    assert request_obj.get_header("X-goog-api-key") == "test-secret"
    assert body["model"] == "gemini-3.8-flash-tts"
    assert body["generation_config"]["speech_config"] == [{"voice": "Kore"}]
    text_part = body["input"][0]["content"][0]
    assert text_part["text"] == "Hi, main Aarohi hoon."
    assert text_part["annotations"][0]["style"] == "Soft and natural."
    request.assert_called_once()


def test_synthesize_rejects_existing_output_before_api_call(tmp_path: Path) -> None:
    destination = tmp_path / "existing.wav"
    destination.write_bytes(b"keep this file")

    with (
        patch("aarohi.providers.media.urlopen") as request,
        pytest.raises(SpeechSynthesisError, match="refusing to overwrite"),
    ):
        _provider().synthesize(
            text="Hello.",
            voice_profile_id="aarohi-female-hinglish-v1",
            delivery="Soft.",
            language="hi-IN",
            output_path=destination,
        )

    assert destination.read_bytes() == b"keep this file"
    request.assert_not_called()


def test_synthesize_does_not_leak_http_error_body_or_key(tmp_path: Path) -> None:
    with (
        patch(
            "aarohi.providers.media.urlopen",
            side_effect=HTTPError(
                url="https://generativelanguage.googleapis.com/v1beta/interactions",
                code=403,
                msg="forbidden",
                hdrs=None,
                fp=None,
            ),
        ),
        pytest.raises(SpeechSynthesisError, match="HTTP status 403") as error,
    ):
        _provider().synthesize(
            text="Hello.",
            voice_profile_id="aarohi-female-hinglish-v1",
            delivery="Soft.",
            language="hi-IN",
            output_path=tmp_path / "output.wav",
        )

    assert "test-secret" not in str(error.value)


@pytest.mark.parametrize("text", ["", "   "])
def test_synthesize_rejects_empty_text_before_api_call(tmp_path: Path, text: str) -> None:
    with (
        patch("aarohi.providers.media.urlopen") as request,
        pytest.raises(SpeechSynthesisError, match="text cannot be empty"),
    ):
        _provider().synthesize(
            text=text,
            voice_profile_id="aarohi-female-hinglish-v1",
            delivery="Soft.",
            language="hi-IN",
            output_path=tmp_path / "output.wav",
        )
    request.assert_not_called()
