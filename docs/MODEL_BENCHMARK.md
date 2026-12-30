# Local Model Benchmark — Phase 2

**Date:** 2026-11-21  
**Status:** Preliminary evaluation complete; no model approved for dependable autonomous use  
**Budget:** INR 0; local Ollama only  
**Provider policy:** Cloud disabled; no automatic fallback

## Test environment

- Device: HP Laptop 14-ep1xxx
- CPU: Intel Core Ultra 7 155H (16 cores / 22 logical processors)
- Memory: 15.5 GB RAM
- GPU: Intel Arc integrated graphics
- Ollama reported CPU inference for the tested models.
- Ollama context: 4096 tokens; application keep-alive: 2 minutes; provider timeout: 120 seconds.
- Tests used the application's local provider and validation paths. No cloud calls were made.

## Results

| Model | Task | Observed result | Latency | Resource observation |
|---|---|---|---:|---|
| `mistral:latest` (4.4 GB model file) | Understand `workspace ki files list karo` | Correct read-only interpretation; no clarification | 38.73 s | Ollama previously reported about 5.0 GB resident; CPU inference |
| `mistral:latest` | Understand `Mere laptop ko saaf karo` | Correctly identified physical-cleaning ambiguity; deterministic guard forced clarification | 21.22 s | CPU inference |
| `mistral:latest` | End-to-end `do "workspace ki files list karo"` preview | Planner unavailable; task safely cancelled; no tool executed | Not separately captured | No validated plan in this run |
| `mistral:latest` | Direct plan for `workspace ki files list karo` | Fell back to internal `planning.capture_goal` step only; no executable filesystem plan | 88.24 s | CPU inference |
| `qwen3.5:9b` (6.6 GB model file) | Understand `workspace ki files list karo` | Provider exceeded the 120-second timeout; deterministic fallback returned | 120.73 s | Ollama reported about 6.2 GB model memory; free system RAM fell to about 1.79 GB |
| `qwen3:1.7b` (1.4 GB model file) | Understand `workspace ki files list karo` | Unnecessarily requested clarification; risk `unknown`, confidence 0.3 | 14.16 s | Ollama reported about 1.9 GB model memory; CPU inference |
| `qwen3:1.7b` | Understand a more explicit workspace-root file-list request | Still unnecessarily requested clarification, despite confidence 0.8 | 18.36 s | CPU inference |
| `qwen3:1.7b` | Direct plan for `workspace ki files list karo` | Produced a validated one-step `filesystem.list` plan with `path="."` and `limit=100`; task remained ready; no execution | 47.02 s | CPU inference |
| `qwen3:4b` (2.5 GB model file) | Understand `workspace ki files list karo` | Provider result fell back to deterministic interpretation; source was `deterministic` | 66.21 s | CPU inference |
| `qwen3:4b` | End-to-end `do "workspace ki files list karo"` preview | Planner unavailable; task safely cancelled; no tool executed | 178.06 s | CPU inference |

## Interpretation

1. `qwen3.5:9b` is unsuitable for interactive use on this laptop in the tested configuration: one simple request reached the 120-second timeout and caused substantial memory pressure.
2. `qwen3:4b` is not a viable improvement in this configuration: it fell back during understanding and the end-to-end preview took nearly three minutes before safely cancelling.
3. `qwen3:1.7b` is materially faster and produced one valid plan, but its goal-understanding behaviour is too cautious on ordinary read-only requests. One successful plan is not enough to approve it for general use.
4. `mistral:latest` understood the tested Hinglish requests more naturally, but both the end-to-end preview and a separate direct planning attempt failed to produce a validated executable plan in this evaluation. The earlier 36–59 second live-plan observations also indicate high latency.
5. Deterministic guards behaved correctly on the ambiguous physical-cleaning request. Model output never bypassed policy.
6. These are small, single-run smoke tests, not a statistically reliable benchmark. They do not establish multi-step planning reliability, sustained thermal behaviour, or performance while VS Code and other applications are heavily used.

## Decision

**No tested model is cleared as the dependable default for autonomous execution.** Keep the current `mistral:latest` configuration unchanged for development compatibility only; do not interpret that as production approval. Keep cloud inference disabled and do not add automatic cloud fallback.

Phase 3 should remain blocked until one of the following is agreed and validated:

- Improve local inference performance through a supported Intel GPU/backend path or a more suitable local runtime, then repeat the same benchmark; or
- Continue model-independent Phase 3 scaffolding using mock providers only, while deferring live research/script generation and any publishing workflow until a model passes.

## Reproducibility notes

- Test databases were isolated under `storage/model-bench/`; the normal application database was not used.
- Environment variables selected each model per process. `.env.example` and the application default were not changed.
- `qwen3:1.7b` (about 1.4 GB) and `qwen3:4b` (about 2.5 GB) were downloaded for evaluation and remain installed in Ollama.
- All tests were understanding, plan-preview or database-inspection operations. No real filesystem tool was executed.
- No Git commit or push was performed.
