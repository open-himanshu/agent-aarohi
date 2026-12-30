# Veena T4 benchmark

## Purpose

Evaluate whether the Veena Hindi/English code-mixed TTS model can run on the first remote GPU target (Google Colab Tesla T4), and whether the existing Kavya audition can become the shared Aarohi / WealthCodeX voice. This is a benchmark, not a production approval.

## Source inspection (2026-11-21)

- Canonical Hugging Face repository: https://huggingface.co/maya-research/Veena
- Model card declares Apache-2.0, Hindi and English, including code-mixed speech.
- Model card describes a 3B-parameter Llama autoregressive TTS model and four named speakers, including `kavya`.
- Hugging Face model metadata reports 3,783,054,336 BF16 parameters and 7,566,108,672 bytes of tensor weights (about 7.05 GiB; repository storage about 7.59 GB).
- The model card reports proprietary training datasets. The model-card licence declaration does not by itself settle rights/terms for all dependencies, training data, speaker likeness or generated audio; legal/commercial review remains a release gate.
- Repository config declares a standard `LlamaForCausalLM` architecture. The benchmark therefore sets `trust_remote_code=False` rather than executing repository Python code.
- The README example uses BF16 compute. Tesla T4 has compute capability 7.5 and does not provide native BF16, so the benchmark uses 4-bit NF4 quantisation with FP16 compute.
- README example loads `hubertsiuzdak/snac_24khz` for 24 kHz audio decoding.
- README lists four speaker names, while the tokenizer metadata exposes additional speaker special tokens. The benchmark deliberately uses only Kavya, the voice the user previously auditioned and provisionally preferred. Do not assume other tokens are approved voice options.

## Benchmark notebook

`notebooks/Aarohi_Veena_T4_Benchmark.ipynb`

- Checks GPU model, compute capability and free VRAM before loading.
- Installs dependencies in the temporary Colab runtime only; it does not reinstall PyTorch.
- Loads Veena with 4-bit NF4 / FP16 compute, then loads the SNAC decoder.
- Generates two synthetic-text samples using the same Kavya speaker token: conversational assistant delivery and cinematic presenter delivery.
- Reports model-load time, generation time, output duration, real-time factor and peak allocated VRAM, and displays audio for listening.
- Does not connect to the Aarohi broker, fetch remote jobs, enable remote execution, use credentials, or send audio to any service.

## Status

- Colab Tesla T4 CUDA smoke test: PASS (2026-11-21). PyTorch 2.14.1+cu130; CUDA available; 14.56 GiB reported VRAM; 2048x2048 CUDA matmul completed in 0.109 s.
- Veena model load/inference on T4: **NOT YET RUN**.
- User's Kavya preference remains provisional; assistant has not heard the prior demo audio.
- Production voice selection, commercial rights review, persistent speaker identity validation, and integration into the media provider remain pending.
- The benchmark notebook is local and uncommitted. User must upload it to Colab and run all cells in the existing GPU runtime.

## Controlled voice-softness comparison

The notebook now retains the two raw Kavya recordings and derives three variants from each identical recording:

- A ? natural reference with RMS loudness matching only.
- B ? warm soft: a modest high-frequency reduction above 3.2 kHz.
- C ? warm soft fuller: B plus a subtle low-frequency lift below 180 Hz.

The six resulting WAVs are written to `aarohi_voice_variants/`, alongside a JSON manifest. The variants preserve the same speaker performance, duration and pitch; only EQ differs. Loudness is matched to a common RMS target, with peak protection. These are listening candidates, not model-native voice controls or production approval. The Colab cell has not yet been run, so no audio-quality winner is claimed.


## Four-speaker audition (2026-11-21)

The notebook compares `kavya`, `maitri`, `vinaya`, and `agastya` with the same Hinglish audition text, identical generation settings and a reset random seed per speaker. It saves four WAV files and prints generation timing. Speaker gender/voice character is not documented in the model card; no assumptions are made. The previous EQ-only variants were removed because they did not produce a perceptible change for the user. The Colab run and listening scores are pending.


## Status ? replaced for next audition (2026-11-21)

The user rejected the Veena speaker-token audition: three tokens sounded effectively identical and the remaining voice sounded nasal. Veena is no longer the active voice candidate. Do not continue EQ experiments or treat a Veena token as selected. The replacement benchmark is `notebooks/Aarohi_Chatterbox_T4_Benchmark.ipynb` using Chatterbox Multilingual V3, Hindi language ID, and no real-person reference voice.
