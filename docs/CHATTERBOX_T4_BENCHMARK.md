# Chatterbox Multilingual V3 Hindi benchmark

## Decision

Replace Veena for the next voice audition with `ResembleAI/chatterbox` Multilingual V3. The upstream repository documents a 500M multilingual model supporting Hindi (`hi`), provides a Hindi single-language fine-tune, and is MIT-licensed. Its README states that the project was retired/archived in August 2026 and is no longer maintained. This is a free/open-weight candidate for evaluation, not an automatic production approval.

Sources:
- https://github.com/resemble-ai/chatterbox
- https://huggingface.co/ResembleAI/chatterbox
- https://huggingface.co/ResembleAI/Chatterbox-Multilingual-hi

## Benchmark notebook

`notebooks/Aarohi_Chatterbox_T4_Benchmark.ipynb`

- Requires a fresh Colab T4 runtime; local 16 GB Windows laptop is not the inference target.
- Installs `chatterbox-tts==0.1.7` with `--no-deps`, then installs its non-Torch inference dependencies separately.
- Deliberately preserves Colab's preinstalled CUDA-enabled `torch` and `torchaudio`; does not install Chatterbox's pinned Torch 2.6.0, Torchaudio 2.6.0 or Gradio dependency.
- Preflight checks that CUDA is active and Torch/Torchaudio versions match before installing anything.
- Loads `ChatterboxMultilingualTTS` V3 on CUDA.
- Uses Hindi language ID `hi` and generates two samples: Devanagari Hindi and Roman Hinglish.
- No reference audio is supplied; no real person's voice is cloned.
- Saves WAV files and a JSON benchmark manifest.
- Reports load/generation time and peak VRAM.

## Known limitations

- The package's declared dependencies pin Torch/Torchaudio 2.6.0 for Python 3.13 and include Gradio. Installing the package normally can downgrade Colab's CUDA stack and create unrelated dependency conflicts. The benchmark intentionally avoids those dependencies; compatibility of the retained Colab stack still needs a real inference run.
- No-reference mode does not guarantee a female-sounding or uniquely controllable voice. This is intentionally tested before introducing voice cloning.
- For a consistent fictional female voice identity, a reference clip may be needed. Use only an original, properly licensed synthetic voice or a recording with explicit consent and commercial rights. Do not use random demo audio as a voice identity.
- A model being MIT-licensed does not automatically settle every upstream dataset, checkpoint, dependency, or commercial-use question. Verify these before production.
- The model repository is archived/retired research and may have compatibility or maintenance risk.
- The earlier Veena audition was rejected by the user; no Veena voice is selected.

## Acceptance gate

User must listen and rate warmth, softness, nasal quality, naturalness, Hindi pronunciation, English pronunciation, and overall preference. Reject the model if it sounds nasal or unsuitable. Do not apply EQ to disguise an unsuitable voice. No production identity/provider is selected until user approves an actual sample.

## Colab PyTorch compatibility repair

The user's Colab runtime reported `torch 2.14.1+cu130`, `torchaudio 2.11.0+cu130`, and `torchvision 0.29.1+cu130`. The earlier attempt to install `torchaudio==2.14.1` was invalid: that version is not listed on the official CUDA 13.0 index.

On the PAPER development machine, the official PyTorch CUDA 13.0 index was queried. It lists these mutually aligned release versions:

- `torch==2.11.0+cu130`
- `torchaudio==2.11.0+cu130`
- `torchvision==0.26.0+cu130`

The exact CPython 3.13 Linux x86_64 wheel links were also found for all three packages (manylinux_2_28_x86_64). This validates wheel availability for Colab's Python 3.13/Linux platform; it does **not** validate successful installation or Chatterbox inference on a Colab T4.

The notebook now updates all three packages together with `--no-deps`, prints complete pip stdout/stderr on failure, and stops for a runtime restart after a successful replacement. On rerun it checks exact package versions, installs Chatterbox without its pinned Torch/Torchaudio/Gradio dependencies, constrains the remaining dependency resolver to preserve the verified CUDA stack, and checks the versions again before model loading.

Still unverified: actual Colab installation, Chatterbox import, V3 model loading, Hindi/Hinglish audio generation, VRAM use, and generated voice quality. Do not treat the notebook as passing until those steps complete in the user's Colab T4 runtime.
