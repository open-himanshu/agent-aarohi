# Microsoft Edge TTS Windows Audition Benchmark

## Purpose

Provide a Windows-compatible local orchestration workflow to audition Microsoft Edge neural voices for Agent Aarohi and WealthCodeX without Google Colab, CUDA, or PyTorch. This is an **audition experiment only**—no voice is locked, `assets/identity/aarohi/profile.json` is unchanged, and no TTS provider is integrated into `src/aarohi/`.

## Service, Licensing, and Privacy Warnings

- **Not an offline engine:** `edge-tts` connects over HTTPS/WebSocket to Microsoft's remote Edge ReadAloud service (`speech.platform.bing.com`). Network access is required.
- **Commercial-use terms require review:** Although the `edge-tts` Python client package is open-source, the backing speech endpoint is a Microsoft online service. Commercial deployment rights, rate limits, availability guarantees, and Terms of Service must be explicitly reviewed and approved before production use.
- **No secrets or private data:** Never pass API keys, tokens, credentials, or confidential user/project details to the remote synthesis endpoint.

## Environment & Dependencies

- **Project Python 3.12 environment:** `C:\Users\himan\miniconda3\envs\ml\python.exe` (`Python 3.12.15`, matching `.vscode/settings.json` and `pyproject.toml`). Global Python (`3.13`) was not modified.
- **Packages installed inside `ml`:**
  - `edge-tts==7.3.1` (with `aiohttp==3.14.5`, `tabulate==0.10.0`, and pure aiohttp dependencies)
  - `miniaudio==1.73` (used to decode Edge TTS's native 24 kHz mono MP3 stream into uncompressed 16-bit PCM WAV locally without requiring a system `ffmpeg` binary)
- `pyproject.toml` was intentionally left unchanged because this is a temporary audition benchmark rather than a production runtime dependency.

## Live Voice Discovery (2026-11-26)

Queried live via `C:\Users\himan\miniconda3\envs\ml\Scripts\edge-tts.exe --list-voices` and `edge_tts.list_voices()` (`2026-11-26`). Eleven Indian (`-IN`) female voices were returned by the live service:

| Voice ShortName | Locale | Gender | Personalities / Category | Default Audition Cohort |
|---|---|---|---|---|
| `hi-IN-SwaraNeural` | `hi-IN` | Female | General (`Friendly, Positive`) | Yes (`hi-IN`) |
| `en-IN-NeerjaNeural` | `en-IN` | Female | General (`Friendly, Positive`) | Yes (`en-IN`) |
| `en-IN-NeerjaExpressiveNeural` | `en-IN` | Female | General (`Friendly, Positive`) | Yes (`en-IN`) |
| `bn-IN-TanishaaNeural` | `bn-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `gu-IN-DhwaniNeural` | `gu-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `kn-IN-SapnaNeural` | `kn-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `ml-IN-SobhanaNeural` | `ml-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `mr-IN-AarohiNeural` | `mr-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `ta-IN-PallaviNeural` | `ta-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `te-IN-ShrutiNeural` | `te-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |
| `ur-IN-GulNeural` | `ur-IN` | Female | General (`Friendly, Positive`) | Optional (`AUDITION_LOCALES = None`) |

## Audition Notebook & Outputs

Notebook: `notebooks/Aarohi_Edge_TTS_Benchmark.ipynb`

- Runs live discovery first rather than hardcoding voice availability.
- Evaluates each selected candidate voice across **two equivalent ~25–30s scripts** under identical neutral speech settings (`rate="+0%"`, `pitch="+0Hz"`, `volume="+0%"`):
  1. `hindi_devanagari` (Devanagari Hindi with female grammatical cues)
  2. `hinglish_roman` (Roman Hinglish with female grammatical cues)
- Retries transient failures up to `3` attempts (`MAX_ATTEMPTS = 3`), records errors cleanly if a voice rejects a script or fails, decodes received audio at native `24000 Hz` mono into WAV, verifies WAV readability via Python's `wave` module, and saves:
  - `storage/edge_tts_audition/<voice_id>_<variant>.wav`
  - `storage/edge_tts_audition/aarohi_edge_tts_manifest.json`
  - A printed candidate summary comparison table

## Quality Evaluation Criteria

Audition outputs must be scored (`1–5`) on:
1. Female voice suitability
2. Hindi pronunciation
3. English word pronunciation
4. Naturalness (non-robotic delivery)
5. Nasal quality (`5` = least nasal)
6. Consistency across Devanagari Hindi and Roman Hinglish
7. Generation failures and retries

If Roman Hinglish pronunciation is poor on any candidate, record that issue explicitly rather than rewriting the script to hide it.

## Verification & Current Status (2026-11-26)

- **Live voice discovery:** Verified (`11` Indian female voices returned by `edge-tts --list-voices`).
- **Notebook execution (`notebooks/Aarohi_Edge_TTS_Benchmark.ipynb` in `ml` Python 3.12 kernel):** Executed on `2026-11-26`, saving outputs under gitignored `storage/edge_tts_audition/`:
  - **Manifest:** `storage/edge_tts_audition/aarohi_edge_tts_manifest.json` (`6` entries total)
  - **Executed notebook snapshot:** `storage/edge_tts_audition/Aarohi_Edge_TTS_Benchmark_executed.ipynb`
  - **4 verified WAV outputs (`24000 Hz`, mono, 16-bit PCM, `wave.open` + SHA-256 verified):**
    - `hi-IN-SwaraNeural` (`hindi_devanagari`): `31.37s`, `5.991s` gen, `1,505,708` bytes
    - `hi-IN-SwaraNeural` (`hinglish_roman`): `32.30s`, `7.005s` gen, `1,550,636` bytes
    - `en-IN-NeerjaNeural` (`hinglish_roman`): `30.74s`, `6.805s` gen, `1,475,756` bytes
    - `en-IN-NeerjaExpressiveNeural` (`hinglish_roman`): `30.36s`, `6.344s` gen, `1,457,324` bytes
  - **2 synthesis failures (`3` attempts each, `NoAudioReceived`):**
    - `en-IN-NeerjaNeural` (`hindi_devanagari`) and `en-IN-NeerjaExpressiveNeural` (`hindi_devanagari`) both failed with `NoAudioReceived: No audio was received. Please verify that your parameters are correct.` Direct probing confirmed Microsoft's `en-IN` voices do not synthesize Devanagari Unicode text (returning `0` audio bytes on pure Devanagari input).
- **Voice lock status:** No voice has been selected or locked (`voice_locked: false`; `profile.json` unchanged). User listening review of the 4 generated WAVs is required before choosing any voice or proceeding further.
- **Archived experiments:** `notebooks/Aarohi_Veena_T4_Benchmark.ipynb` remains rejected, and `notebooks/Aarohi_Chatterbox_T4_Benchmark.ipynb` is preserved unchanged as an archived Colab experiment.
