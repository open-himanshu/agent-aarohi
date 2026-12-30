"""Local WAV playback tests using a mocked Windows audio service."""
import sys
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aarohi.audio_playback import AudioPlaybackError, play_wav
from aarohi.cli import main


def _pcm_fixture(path) -> None:
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x00")


def test_play_wav_uses_windows_audio_service(tmp_path, monkeypatch) -> None:
    path = tmp_path / "sample.wav"
    _pcm_fixture(path)
    windows = SimpleNamespace(PlaySound=MagicMock(), SND_FILENAME=1, SND_SYNC=0, SND_NODEFAULT=2)
    monkeypatch.setitem(sys.modules, "winsound", windows)

    play_wav(path)

    windows.PlaySound.assert_called_once_with(str(path.resolve()), 3)


def test_play_wav_rejects_invalid_file_without_playing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "invalid.wav"
    path.write_text("not a WAV", encoding="utf-8")
    windows = SimpleNamespace(PlaySound=MagicMock())
    monkeypatch.setitem(sys.modules, "winsound", windows)

    with pytest.raises(AudioPlaybackError, match="readable PCM WAV"):
        play_wav(path)
    windows.PlaySound.assert_not_called()


def test_play_wav_reports_windows_failure(tmp_path, monkeypatch) -> None:
    path = tmp_path / "sample.wav"
    _pcm_fixture(path)
    windows = SimpleNamespace(
        PlaySound=MagicMock(side_effect=RuntimeError), SND_FILENAME=1, SND_SYNC=0, SND_NODEFAULT=2,
    )
    monkeypatch.setitem(sys.modules, "winsound", windows)

    with pytest.raises(AudioPlaybackError, match="could not play"):
        play_wav(path)


def test_cli_play_needs_no_provider_or_settings(tmp_path, monkeypatch, capsys) -> None:
    playback = MagicMock()
    monkeypatch.setattr("aarohi.cli.play_wav", playback)
    monkeypatch.setattr("aarohi.cli.load_settings", MagicMock(side_effect=AssertionError))
    path = tmp_path / "sample.wav"

    assert main(["tts", "play", str(path)]) == 0
    playback.assert_called_once_with(path)
    assert '"status": "played"' in capsys.readouterr().out


def test_cli_synthesis_only_plays_when_requested(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "sample.wav"
    playback = MagicMock()
    monkeypatch.setattr("aarohi.cli.load_settings", MagicMock())
    monkeypatch.setattr("aarohi.cli._synthesize_speech", MagicMock(return_value={"output": str(path)}))
    monkeypatch.setattr("aarohi.cli.play_wav", playback)
    args = ["tts", "synthesize", "Hello", "--output", str(path), "--i-verified-free-tier"]

    assert main(args) == 0
    playback.assert_not_called()
    assert main([*args, "--play"]) == 0
    playback.assert_called_once_with(path)
    capsys.readouterr()
