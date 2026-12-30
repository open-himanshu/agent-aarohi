"""Provider contracts and swappable speech synthesis adapters.

Use the same voice_profile_id for agent speech and video narration. Provider
names, model IDs, and speaker IDs live in the identity profile; API keys are
passed from environment-backed configuration and never stored in the profile.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


class SpeechSynthesisError(RuntimeError):
    """Raised for safe, provider-neutral speech synthesis failures."""


class SpeechSynthesisProvider(Protocol):
    """Synthesize speech for a configured speaker identity and delivery mode."""

    def synthesize(
        self,
        *,
        text: str,
        voice_profile_id: str,
        delivery: str,
        language: str,
        output_path: Path,
    ) -> Path:
        """Write generated audio to output_path and return that path."""


class GeminiSpeechSynthesisProvider:
    """Gemini 3.8 TTS adapter using the standard-library REST client."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        voice_id: str,
        timeout_seconds: float = 60.0,
    ) -> None:
        if not api_key or not api_key.strip():
            raise SpeechSynthesisError("Gemini TTS API key is not configured")
        if not model or not model.strip():
            raise SpeechSynthesisError("Gemini TTS model is not configured")
        if not voice_id or not voice_id.strip():
            raise SpeechSynthesisError("Gemini TTS voice ID is not configured")
        if not 1 <= timeout_seconds <= 300:
            raise SpeechSynthesisError("Gemini TTS timeout must be between 1 and 300 seconds")
        self._api_key = api_key
        self.model = model
        self.voice_id = voice_id
        self.timeout_seconds = timeout_seconds

    def synthesize(
        self,
        *,
        text: str,
        voice_profile_id: str,
        delivery: str,
        language: str,
        output_path: Path,
    ) -> Path:
        """Generate a WAV file; do not overwrite an existing destination.

        Gemini detects the language from the transcript, so `language` is
        accepted to satisfy the shared provider contract but is not sent as an
        unsupported Gemini TTS field.
        """
        if not text or not text.strip():
            raise SpeechSynthesisError("Speech text cannot be empty")
        if not voice_profile_id or not voice_profile_id.strip():
            raise SpeechSynthesisError("Voice profile ID cannot be empty")
        if not delivery or not delivery.strip():
            raise SpeechSynthesisError("Speech delivery instructions cannot be empty")
        if not language or not language.strip():
            raise SpeechSynthesisError("Speech language cannot be empty")
        destination = Path(output_path)
        if destination.exists():
            raise SpeechSynthesisError("Speech output already exists; refusing to overwrite it")
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise SpeechSynthesisError("Unable to prepare the speech output directory") from None

        request_body = {
            "model": self.model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {"type": "speech_metadata", "style": delivery}
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": self.voice_id}]},
        }
        request = Request(
            _GEMINI_INTERACTIONS_URL,
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise SpeechSynthesisError(
                f"Gemini TTS request failed with HTTP status {exc.code}"
            ) from None
        except (URLError, TimeoutError, OSError):
            raise SpeechSynthesisError("Gemini TTS request failed due to a network error") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise SpeechSynthesisError("Gemini TTS returned an invalid JSON response") from None

        audio_data = _extract_gemini_audio(payload)
        try:
            audio_bytes = base64.b64decode(audio_data, validate=True)
        except (binascii.Error, ValueError):
            raise SpeechSynthesisError("Gemini TTS returned invalid audio data") from None
        if len(audio_bytes) < 12 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
            raise SpeechSynthesisError("Gemini TTS response was not a WAV file")

        try:
            with destination.open("xb") as audio_file:
                audio_file.write(audio_bytes)
        except FileExistsError:
            raise SpeechSynthesisError("Speech output already exists; refusing to overwrite it") from None
        except OSError:
            raise SpeechSynthesisError("Unable to write the speech output file") from None
        return destination


def _extract_gemini_audio(payload: object) -> str:
    """Extract the final audio block from a Gemini Interactions REST response."""
    if not isinstance(payload, dict):
        raise SpeechSynthesisError("Gemini TTS returned an invalid response")
    steps = payload.get("steps")
    if not isinstance(steps, list):
        raise SpeechSynthesisError("Gemini TTS response did not contain output steps")
    for step in reversed(steps):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content")
        if not isinstance(content, list):
            continue
        for item in reversed(content):
            if isinstance(item, dict) and item.get("type") == "audio":
                data = item.get("data")
                if isinstance(data, str) and data:
                    return data
    raise SpeechSynthesisError("Gemini TTS response did not contain audio")


def create_speech_synthesis_provider(
    *,
    provider: str | None,
    model: str | None,
    voice_id: str | None,
    api_key: str | None = None,
    timeout_seconds: float = 60.0,
) -> SpeechSynthesisProvider:
    """Build the adapter selected by the identity profile.

    Adding a provider means implementing `SpeechSynthesisProvider` and adding
    one mapping here. Existing agent/video callers keep the same contract.
    """
    provider_key = (provider or "").strip().lower()
    if provider_key != "google_gemini":
        raise SpeechSynthesisError(f"Unsupported speech provider: {provider_key or 'unset'}")
    resolved_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
    return GeminiSpeechSynthesisProvider(
        api_key=resolved_key,
        model=model or "",
        voice_id=voice_id or "",
        timeout_seconds=timeout_seconds,
    )


class SpeechRecognitionProvider(Protocol):
    """Transcribe user speech; implementations must not retain audio by default."""
    def transcribe(self, *, audio_path: Path, language: str) -> str:
        """Return a transcript without executing any instruction."""

class AvatarRenderer(Protocol):
    """Render the shared fictional avatar as a still or audio-driven animation."""
    def render(
        self,
        *,
        portrait_path: Path,
        output_path: Path,
        audio_path: Path | None = None,
        expression: str = "neutral",
    ) -> Path:
        """Render an avatar asset; caller owns output-path validation."""
