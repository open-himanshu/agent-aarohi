# Phase 2 - Intelligence & Goal Understanding

**Status:** Implementation accepted by user; model-performance validation ongoing  
**Provider strategy:** Hybrid-compatible, local-first  
**Initial budget:** INR 0  
**Primary local provider:** Ollama  
**Cloud provider:** Optional future adapter; disabled by default; no paid fallback

## Objective

Make Aarohi understand ordinary user instructions, use relevant confirmed context, propose structured plans, validate them independently, execute only registered tools through the existing approval/execution boundary, verify outcomes and report clearly.

## Locked architecture

- Preserve the Phase 1/1B modular monolith, SQLite, task state machine, queue, audit, memory, tool registry, approval engine and executor.
- LLM output is untrusted data. It never executes tools or overrides policy.
- Local Ollama is the initial provider. Provider interfaces remain replaceable.
- Mock providers are used for deterministic tests.
- Cloud integration is optional and requires explicit opt-in. No automatic cloud fallback and no paid calls under the initial INR 0 budget.
- Ollama runs on demand; model idle keep-alive is 2 minutes, after which Ollama can unload it.
- Initial model candidate is the already-installed `mistral:latest`; `qwen3.5:9b` remains a comparison candidate.
- Start with 4096 context and bounded output. Tune only from measured results.
- Existing workspace restrictions, exact-action approvals and destructive-action denial remain mandatory.

## Milestones

| ID | Scope | Acceptance |
|---|---|---|
| 2.1 | Provider interface, Ollama adapter, configuration, mock tests, local connectivity/model smoke test | Provider replaceable; malformed/failed responses fail closed; no paid usage |
| 2.2 | Natural-language goal understanding, constraints, ambiguity and clarification contract | Ambiguous/risky goals request clarification rather than guessing |
| 2.3 | AI planning integrated with deterministic validator and bounded replanning | Only registered tools and validated arguments reach executor |
| 2.4 | Confirmed memory retrieval and bounded context assembly | Unconfirmed or irrelevant memory is not treated as fact |
| 2.5 | Tool catalogue, capability matching and unsupported-task reporting | Planner selects only registered tools |
| 2.6 | Observe/plan/execute/verify loop, bounded retries and safe stopping | Multi-step supported tasks complete with verified outcomes |
| 2.7 | Natural-language CLI, plan preview, approval and progress reporting | User can operate common tasks without internal IDs/commands |
| 2.8 | End-to-end, adversarial, reliability and regression testing | Critical security and execution tests pass |

## Milestone 2.3 status

**Implemented, locally smoke-tested and regression-verified.** Tool contracts now include argument descriptions, defaults and deterministic semantic validators. Filesystem path arguments reject common model placeholders and workspace escapes before a plan is persisted. Optional read-tool arguments have explicit safe defaults. The hybrid planner retries one structurally/semantically invalid provider proposal with bounded validation feedback, then falls back deterministically after a second failure. Targeted and full regression tests passed. Live Mistral generated a valid workspace-list plan using `path='.'` and `limit=100` in 59.26 seconds; the plan was inspected but not executed against the real workspace.

### Milestone 2.3 implementation notes

- `ToolSpec` now supports bounded argument descriptions, optional defaults and deterministic validators. The provider sees these semantics, not just Python type names.
- Filesystem listing/search default to workspace root `.` with bounded limits. Read defaults to 100 KB. Path validators reject placeholders such as `str`/`string`, absolute paths, traversal and invalid Windows path syntax.
- Plan validation applies these tool-specific validators and inserts declared defaults into the validated plan.
- Provider receives at most one deterministic validation-feedback retry. A second invalid plan or provider failure uses the safe deterministic fallback. No unbounded loops.

## Milestone 2.4 status

**Implemented and regression-verified.** Task context remains confirmed-only and relevance-filtered. Context assembly now classifies memory freshness, marks stale facts as historical/reconfirmation-required, surfaces same-scope/category lexical-overlap candidates without claiming they are proven contradictions, excludes unconfirmed records, and enforces the character budget against the complete serialized context including metadata/conflict annotations. Provider prompts explicitly prohibit treating historical memory or possible conflicts as settled current facts.

### Milestone 2.4 implementation notes

- Freshness windows: preferences 365 days, decisions 180 days, facts/other categories 90 days. Items are labelled current, aging or stale; malformed timestamps require reconfirmation.
- Possible conflicts are surfaced only as review candidates, based on lexical Jaccard overlap (0.6 threshold) within the same category/scope. This is not semantic contradiction detection. Unconfirmed candidates are not included in model context.
- Total serialized context size, not just memory text, is bounded by `max_chars`.
- Existing task submission snapshots the resulting context in SQLite; forgetting a memory still scrubs its ID from saved snapshots.

## Milestone 2.5 status

**Implemented and regression-verified.** Registered tools now declare explicit capabilities. Deterministic discovery ranks only capability metadata, excludes destructive tools, and reports when no supported capability matches. Hybrid planning limits the provider's candidate catalogue and independently rejects any registered tool outside the goal-matched set. Unsupported tasks are marked failed with an explicit audit event instead of receiving a fake successful no-op plan.

### Milestone 2.5 implementation notes

- `ToolSpec.capabilities` is immutable, bounded metadata. Initial filesystem capabilities cover list/read/search/create/move/rename/write.
- `ToolRegistry.discover(query)` ranks capability matches and never returns destructive tools.
- CLI: `aarohi discover "..."` shows matching registered tools or an unsupported message.
- HybridPlanner sends a server-generated candidate set to the provider and passes the same allow-list to deterministic plan validation. The provider only receives goal-matched tools plus the internal goal-capture tool.
- No capability match short-circuits model inference and returns an unsupported result. `TaskExecutor.plan_task` marks the task failed and records `plan.unsupported`; it does not create an executable step.
- Final full suite: 209 passed, 1 skipped. Ruff, compileall and git diff check passed.

## Milestone 2.6 status

**Implemented and regression-verified.** The sequential executor verifies every tool postcondition and stops after failures. This milestone fixes the automatic-run path for unsupported plans, adds one bounded retry only for transient read-only timeouts/connection failures, persists invocation counts in the audit trail so retry limits survive restarts, preserves cooperative cancellation and caps persisted execution plans at 20 steps. Mutation/external actions are never automatically retried; uncertain outcomes fail closed.

### Milestone 2.6 implementation notes

- `run_task` now returns an explicit unsupported result when planning cannot find a supported tool; it does not try to transition a failed task to running.
- Read-only handlers may be retried once for `TimeoutError` or `ConnectionError` only. Permission errors, validation errors, mutation failures and external actions are not retried.
- Retry attempts are derived from persisted `tool.invocation_started` audit events, preventing a process restart from resetting the retry budget.
- Repeated read failures fail the task and stop all later steps. Cancellation is checked between steps and before tool invocation; an in-flight synchronous handler remains cooperative.
- Runtime execution limit is 20 persisted steps, matching the plan validator limit.
- Final full suite: 213 passed, 1 skipped. Ruff, compileall and git diff check passed.

## Milestone 2.7 status

**Implemented and regression-verified.** Added a single natural-language `do` command that runs goal understanding, tool discovery, planning and plan preview without requiring task IDs or separate internal commands. Preview is the default and executes nothing. `--run` starts sequential execution after showing the plan. Sensitive actions display their exact arguments and require the user to type `APPROVE`; existing exact-action approval validation remains authoritative. Unsupported or ambiguous goals stop before task creation/execution.

### Milestone 2.7 implementation notes

- CLI: `aarohi do "..."` for understand + discover + plan + preview; add `--run` to execute.
- Ambiguity/destructive intent asks for clarification before task creation.
- No capability match reports unsupported without creating a task.
- Planner fallback that contains only the internal capture-goal step is cancelled and reported as planner unavailable, never presented as an executable plan.
- Reversible actions show exact approval details and require an explicit typed confirmation. Declining leaves the task waiting for approval; no mutation is performed.
- Tests cover clarification, preview-only, read-only execution and inline approval of a reversible action.
- Final full suite: 217 passed, 1 skipped. Ruff, compileall and git diff check passed.

## Milestone 2.8 status

**Implemented and regression-verified; Phase 2 implementation was ready for user acceptance review.** Added both a 10-goal understanding/discovery matrix and a 10-goal end-to-end CLI matrix. Seven supported tasks execute and verify real filesystem operations (list, read, search, create folder, move, rename, write file) using Roman-script Hinglish instructions; two ambiguous/destructive Hinglish tasks request clarification; one unsupported booking request stops before task creation. Additional tests cover Hinglish tool discovery and safety classification. Added adversarial tests proving prompt injection cannot introduce an unregistered shell tool and the model cannot select the destructive delete tool even when deletion appears in the goal. Existing suites cover provider malformed/oversized responses, timeouts, path traversal, links/junctions, exact-action approval binding, retry limits, cancellation, duplicate queue handling and recovery. Final full suite: 228 passed, 1 skipped. Ruff, compileall and git diff check passed. The single skipped test requires Windows symlink creation permission unavailable to this account; deterministic link/junction rejection tests pass.

## Milestone 2.1 status

**Implemented and locally smoke-tested.** Provider protocol, Ollama adapter, configuration, CLI integration and deterministic tests are complete. The live model smoke test confirms connectivity and structured output, but not reliable semantic planning. Full model quality/latency evaluation remains provisional; do not treat the current model as production-ready.

## Milestone 2.2 status

**Implemented and locally smoke-tested.** Added a strict goal-understanding contract, replaceable provider method, deterministic ambiguity/destructive-intent guard, hybrid interpreter and CLI `understand` command. Malformed provider output falls back to conservative deterministic interpretation. A model cannot overrule deterministic clarification or destructive-action guards. The `do` workflow now gates natural-language task creation on clarification and capability checks; lower-level `submit`/`plan` commands remain available for development and diagnostics.

### Milestone 2.2 implementation notes

- `src/aarohi/agent/understanding.py` defines the structured interpretation contract: intent, objective, constraints, expected outcomes, assumptions, risk level/flags, confidence and optional clarification question.
- `HybridGoalUnderstander` validates provider output and falls back to deterministic interpretation if the provider fails or returns malformed data.
- Deterministic guards flag vague references/actions and destructive language. Destructive intent always requests clarification and states that current policy denies the action.
- Ollama has a separate understanding request; it does not generate a tool plan in this call.
- CLI: `aarohi understand "..."` returns structured JSON. It does not create a task or execute any tool.
- The standalone `understand` command remains preview-only; the later `do` workflow integrates understanding with capability checks, planning, preview and optional execution.
- Live Mistral smoke test on `Clean my laptop` returned a physical-cleaning interpretation. The deterministic guard overrode the model's `requires_clarification=false`, set `source=hybrid_guarded`, and asked the user to distinguish physical cleaning from file cleanup/organisation.
- The model returned enum casing `Read` and an empty optional question string on the first run. The validator now normalises enum case and treats an empty optional question as null when clarification is false; invalid clarification responses still fail closed.
- Final suite: 185 passed, 1 skipped. Ruff, compileall and git diff check passed.

## Milestone 2.1 implementation notes

- `src/aarohi/agent/providers.py`: provider protocol, Ollama adapter and provider factory.
- Ollama uses local `/api/chat`, JSON response mode, bounded timeout/context/output and a 2 MB response cap.
- Provider URL is restricted to loopback HTTP; remote endpoints are rejected.
- Request contains goal, supplied context and registered tool catalogue. Provider output remains untrusted and is validated by the existing planner.
- `AAROHI_LLM_PROVIDER=ollama|disabled`; default is `ollama`.
- Defaults: model `mistral:latest`, idle keep-alive 2 minutes, timeout 120 seconds, context 4096, output 1200 tokens.
- CLI task executor receives the configured provider.
- Provider failures are handled by existing deterministic planner fallback. No action can bypass the existing plan validator, approval manager or executor.
- No cloud adapter or cloud credentials are implemented in 2.1.

### Initial local smoke observations

- Ollama 0.40.16 is installed. Available models before the current benchmark: `mistral:latest` (4.4 GB) and `qwen3.5:9b` (6.6 GB).
- Qwen 9B cold inference exceeded a 90-second timeout in the initial test.
- Mistral generated a structured plan in 45.72 seconds with immediate unload and 35.8 seconds with 2-minute keep-alive. A further call took 37.97 seconds. Observed inference was CPU-only, with approximately 4.8-5.0 GB resident model memory.
- These are single-run observations, not a statistically reliable benchmark. Current latency is high for interactive use; smaller-model evaluation remains open.
- Mistral produced a structurally valid filesystem plan but used the placeholder `path: "str"` instead of workspace root `path: "."`. The current type-only schema accepts this string. Stronger semantic argument hints/defaults and validation are required before trusting multi-step plans.

## User acceptance and model-performance validation (2026-11-21)

**Phase 2 implementation:** Accepted by the user.  
**Live model selection:** Still provisional; no model cleared for dependable autonomous use.  
**Benchmark report:** [`docs/MODEL_BENCHMARK.md`](MODEL_BENCHMARK.md)

- Mistral understood the tested Hinglish requests, but the live end-to-end planning preview fell back to `planner_unavailable` and safely cancelled the task.
- Qwen 9B exceeded the 120-second provider timeout on a simple understanding request and caused substantial memory pressure (about 1.79 GB free RAM while loaded).
- Qwen 3 1.7B was faster (14–18 seconds for understanding), but incorrectly requested clarification on ordinary read-only workspace-list requests. Its direct one-step filesystem-list plan passed validation in 47.02 seconds.
- All tests were preview/understanding/planning only; no real filesystem operation was executed. Benchmark databases are isolated under `storage/model-bench/`.
- Keep the current Mistral development default unchanged, cloud disabled, and no automatic cloud fallback. This is not production approval.
- Qwen 3 4B was evaluated: understanding fell back to deterministic interpretation in 66.21 seconds; end-to-end preview took 178.06 seconds and safely returned planner-unavailable.
- No tested model is cleared for dependable autonomous execution. Phase 3 remains blocked until the user chooses either a supported local-inference optimisation path or mock-only, model-independent scaffolding with live content generation deferred.

## Security and privacy

- Local inference is the default; goal/context are sent to the local Ollama endpoint only.
- Loopback endpoint validation prevents accidental transmission to a remote host.
- Never put credentials, raw environment variables or unrelated private files into model context.
- Treat user goals, retrieved memory and model output as untrusted prompt content.
- Do not execute shell commands suggested by the model.
- Never permit destructive operations or bypass exact-action approvals.

## Out of scope

Voice, GUI/dashboard, remote phone control, unrestricted shell, autonomous scheduling, WealthCodeX publishing and always-on inference.

## Completion criteria

Aarohi must pass a practical set of 10 natural-language tasks spanning simple read-only requests, ambiguity, unsupported requests, sensitive actions, invalid plans and provider failures. Each task must have an inspectable plan, audit trail and truthful outcome report.

## Development protocol

Inspect before modifying. Work one milestone at a time. Run targeted and full tests, Ruff, compileall and diff checks. Update this plan, `PROJECT_CONTEXT.md` and `docs/WORK_LOG.md`. Do not commit or push without explicit approval. Do not begin Phase 3 before Phase 2 acceptance and model-performance validation.
