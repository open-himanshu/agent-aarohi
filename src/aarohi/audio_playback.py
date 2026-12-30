"""Local playback of PCM WAV files on Windows."""
from __future__ import annotations

import wave
from pathlib import Path


class AudioPlaybackError(RuntimeError):
    """Raised when a local WAV cannot be played."""


def play_wav(path: Path) -> None:
    """Play a local PCM WAV synchronously using Windows audio services."""
    path = Path(path).resolve()
    if not path.is_file():
        raise AudioPlaybackError("WAV file does not exist")
    try:
        with wave.open(str(path), "rb") as audio:
            if audio.getnframes() < 1 or not audio.readframes(1):
                raise AudioPlaybackError("WAV file contains no audio frames")
    except (OSError, EOFError, wave.Error):
        raise AudioPlaybackError("File is not a readable PCM WAV") from None

    try:
        import winsound
    except ImportError:
        raise AudioPlaybackError("Local WAV playback requires Windows") from None

    try:
        winsound.PlaySound(
            str(path), winsound.SND_FILENAME | winsound.SND_SYNC | winsound.SND_NODEFAULT,
        )
    except RuntimeError:
        raise AudioPlaybackError("Windows could not play the WAV file") from None
