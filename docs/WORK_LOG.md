# Work Log

## 2026-11-20 — Phase 1 audit and project continuity
- Re-inspected the repository before further changes.
- Confirmed Python 3.13.16 is installed; Python 3.12 is absent.
- Ran `py -3.13 -m pytest -q`: 5 passed.
- Confirmed current modules: SQLite schema/connection, minimal task persistence, risk policy, tool registry and basic CLI.
- Confirmed scheduler, configuration, structured logging and actual queue worker/retry/recovery are not implemented.
- Confirmed Git branch tracks origin/main and is synchronised. Untracked `Context/Chat 1.pdf` is intentionally not staged.
- Created/updated durable project context and Phase 1 acceptance checklist.
- Decision: do not start Phase 1B until Phase 1 acceptance gates pass and user approves.

## 2026-11-20 - VS Code Python 3.12 environment verified
- Selected the existing Conda ml interpreter in VS Code; no separate Python installation was needed.
- Verified python --version: Python 3.12.15.
- Verified sys.executable: C:\Users\himan\miniconda3\envs\ml\python.exe.
- Verified python -m pytest -q: 5 passed in 0.27s.
- Verified CLI about: Aarohi - modular, permissioned personal AI agent.
- Added workspace interpreter/Conda activation settings in .vscode/settings.json.
- Updated the Phase 1 checklist and persistent context. Phase 1 remains incomplete: configuration, structured logging, queue worker/retries/recovery, scheduler and deeper acceptance tests remain.

## 2026-11-20 - Central configuration module
- Added immutable validated settings and a dedicated configuration error type.
- Added `.env` loading without overriding process environment variables; validated AAROHI_ENV and AAROHI_LOG_LEVEL; added AAROHI_HOME and a stable derived database path.
- Updated CLI database operations to use central settings.
- Added tests for defaults, environment precedence, invalid values and dotenv precedence.
- Verification using the exact Conda ml Python 3.12.15 executable: 10 passed in 0.32s; targeted Ruff checks passed; configured-home init-db smoke test passed; git diff --check passed.
- Secret redaction and richer startup diagnostics remain pending; this task does not complete Phase 1.

## 2026-11-20 - Structured logging initial implementation
- Added JSON log formatting, console output, rotating UTF-8 log file (5 MB / 5 backups), and namespaced logger helper.
- Added recursive sensitive-key redaction plus common inline secret, Bearer and provider-key pattern redaction.
- CLI configures logging from Settings and records command start, database initialisation, task submission and missing-task events.
- Added six tests covering JSON output, redaction, rotation configuration and invalid levels.
- Verification on Python 3.12.15: 16 passed in 0.34s; targeted Ruff checks passed; CLI init-db smoke test confirmed JSON output in console and file; git diff --check passed.
- Redaction remains best-effort; SQLite audit detail redaction and full exception/error handling are still pending.

## 2026-11-20 — Memory-first priority decision
- User requested that Aarohi have reliable memory of relevant prior context and explicitly prioritised making memory reliable first.
- Updated the implementation order: memory foundation now precedes SQLite hardening and persistent job queue.
- Inspected the existing `src/aarohi/memory` directory; it currently contains only `__init__.py`, so no memory implementation is present.
- Inspected the existing SQLite schema and confirmed it currently stores tasks, task steps and audit events only. No memory tables or memory API exist.
- Memory design direction: local-first layered memory (working context, durable semantic facts/preferences/decisions, episodic task history), provenance and confidence, conflict/update/forget workflows, deterministic retrieval first, privacy controls, and restart-persistence tests.
- No application code changed in this decision update. Memory implementation is the next engineering task and must be inspected/designed against existing APIs before coding.

## 2026-11-20 — Memory foundation implementation
- Inspected the existing database, runtime, package configuration and tests before editing. Confirmed the memory package had no implementation and no database tests file existed.
- Added a SQLite `memories` table containing content, category, scope, source, confidence, confirmation status, lifecycle status and timestamps.
- Implemented `MemoryStore` save/get/search/update/archive/forget operations. Search is deterministic lexical token overlap with optional scope/category/confirmed filters; no embedding model or external service is used.
- Added basic rejection for common credential-like patterns and validation for confidence, metadata and search limits.
- Exposed `remember()` and `recall()` through `AgentRuntime`.
- Added six memory tests plus a runtime restart/recall integration test.
- Verification on the configured Conda Python 3.12.15: 23 passed in 1.76s. Targeted Ruff checks passed after formatting one pre-existing import block in `tests/test_runtime.py`. `git diff --check` passed.
- Remaining limitations: no automatic chat ingestion/summarisation, semantic search, conflict resolution, expiry, encryption, backup/export, CLI management, or automatic injection into task execution context. Credential detection is best-effort only.
- No commit or push. `Context/` remains untouched and untracked.


## 2026-11-20 — Memory intelligence layer
- Added conservative explicit capture: only statements beginning with a clear “remember” instruction are eligible; ordinary conversational statements are ignored.
- Added same-scope/category lexical similarity candidates. Similar records are flagged for review; no record is overwritten unless the caller supplies the matching memory ID. This detects near-duplicates/potential conflicts, not semantic contradictions.
- Added bounded task-context assembly. Only confirmed memories are selected, with scope, count and character limits; the selected context is persisted as a task-time snapshot in a dedicated SQLite table and returned by task inspection.
- Integrated capture/context methods into AgentRuntime. Task submission remains a planned record; no executor or external tool execution was introduced.
- Added five tests for explicit capture, review-before-replacement, bounded/scoped context, persisted task snapshots and secret-like content rejection.
- Verification on Conda Python 3.12.15: 28 tests passed; targeted Ruff checks passed; git diff --check passed (only expected LF/CRLF warnings).
- Remaining limitations: lexical retrieval only; similarity is not true contradiction detection; no automatic transcript ingestion/summarisation, semantic embeddings, retention/decay, encryption, backup/export or CLI memory commands. Context is snapshotted at task submission, not refreshed later.
- No commit or push. Context/ remains untouched and untracked.
- Explicit capture recognises English “remember” and Roman-Hinglish “yaad rakhna / yaad rakhiye / yaad rakho” prefixes; preference/decision classification includes common Hinglish markers. A regression test covers Hinglish capture.

## 2026-11-20 — Memory management CLI and privacy controls
- Added active-memory listing with scope/category filters and opt-in archived records.
- Added CLI list/search/update/archive/forget commands. Forget requires exact full-ID confirmation unless the user deliberately supplies --yes.
- Strengthened forget semantics: the memory row and its references in persisted task-context snapshots are removed in one SQLite transaction. Added a regression test for snapshot scrubbing.
- Documented plaintext-at-rest storage, best-effort credential detection, archive vs permanent deletion, no automatic expiry, and manual offline backup/restore limitations in docs/memory-privacy.md.
- Updated README usage examples.
- Verification on Conda Python 3.12.15: 34 passed in 3.95s; targeted Ruff checks passed; git diff --check passed; isolated CLI init-db and empty memory-list smoke test passed.
- No commit or push; Context/ remains untouched and excluded.

## 2026-11-20 — SQLite schema hardening and recovery
- Added two transactional schema migrations using PRAGMA user_version, including preservation of legacy rows and rejection of unsupported future schema versions.
- Added explicit BEGIN IMMEDIATE transaction helper, bounded busy timeout, integrity/foreign-key diagnostics and safe database backup/restore APIs.
- Added CLI db check, db backup and db restore commands; replacing an existing configured DB requires --yes.
- Added migration rollback, idempotence, transaction rollback, corruption rejection, backup/restore and CLI tests.
- Backed up the existing unversioned local database before migration to storage/backups/aarohi-pre-migration-20261120.db. Migration completed to schema version 2; quick_check and foreign_key_check passed.
- Added docs/database-operations.md and README usage.
- Verification on Conda Python 3.12.15: 44 tests passed in 2.23s; targeted Ruff checks passed; git diff --check passed; CLI db check returned healthy=true, schema_version=2, no foreign-key errors. Existing local DB still contains its original 1 task and 1 task step.
- No commit or push; Context/ remains untouched and excluded.


## 2026-11-20 — Persistent SQLite job queue

- Inspected the current schema, runtime, CLI and tests before implementation. Kept task submission in its existing planned state; no automatic task execution was introduced.
- Added schema migration v3 with a persistent jobs table, status constraints, unique idempotency keys and ready/lease indexes. Existing task and memory rows are preserved.
- Added JobQueue enqueue/get/list/claim/complete/fail APIs. Claims are transactional; worker leases use unique fencing tokens; expired leases can be reclaimed after process crashes.
- Added exponential retry backoff, max-attempt terminal failure, missing-handler fail-closed behaviour and queue lifecycle audit events.
- Added Worker dispatch that accepts only an explicit mapping of trusted handler names to callables. No arbitrary shell or user-supplied code execution.
- Added best-effort secret redaction/rejection for job payloads and stored handler errors. Secret detection remains pattern-based and is not a guarantee.
- Added CLI queue enqueue/list commands. The CLI deliberately does not launch an unattended worker.
- Documented at-least-once delivery: handlers with side effects must be idempotent because a process can crash after a side effect but before marking the job successful.
- Added tests for v2→v3 migration, persistence, idempotency, invalid payloads/secrets, exclusive claim, lease-token fencing, retry backoff, max attempts, crash recovery, handler allow-listing, handler failure, missing handlers and CLI operations.
- Verification on Conda Python 3.12.15: 57 tests passed. Targeted Ruff checks passed. `git diff --check` passed (only normal LF/CRLF warnings).
- Remaining queue limitations: no heartbeat/lease renewal, cancellation, manual retry, worker supervisor, graceful shutdown loop or unattended worker command. Task submission remains planned and is not automatically enqueued.
- No commit or push. `Context/` remains untouched and untracked; `.vscode/` remains untracked.


## 2026-11-20 — Scheduler, lease renewal and integration checks

- Added schema migration v4: persistent schedules table with enabled state, due timestamp, optional positive interval and due index. Existing jobs/tasks/memories preserved.
- Added `src/aarohi/scheduler.py`: one-shot and fixed-interval schedules, cancellation, listing and transactional due-run enqueue. A schedule occurrence and its queue job are committed in the same SQLite transaction; occurrence idempotency key is schedule ID + scheduled timestamp.
- Fixed-interval schedules skip missed backlog and advance to the next future interval; they do not burst through every missed run. This is elapsed-time scheduling, not local-calendar daily recurrence.
- Added CLI `schedule add/list/cancel/run-due`. `run-due` only enqueues; it does not run handlers. No background scheduler, Windows Task Scheduler registration or unattended process was enabled.
- Added `JobQueue.renew()` to extend a live lease only for its current token; stale/expired leases cannot be resurrected. No automatic heartbeat loop yet.
- Added tests for v3→v4 migration preserving queued jobs, one-shot schedule, interval/missed-run semantics, cancellation, validation, CLI timezone validation and lease renewal.
- First test run exposed one stale assertion that expected schema version 3; updated migration test to expect version 4. Final full suite: 66 passed in 6.05s on Conda Python 3.12.15.
- Targeted Ruff checks on changed queue/scheduler/database/CLI modules passed. `git diff --check` passed (normal LF/CRLF warnings only).
- Editable package build/install succeeded using `python -m pip install -e . --no-deps`. The `aarohi.exe` launcher remains blocked by Windows Application Control / PATH conditions; use the tested Python module entry pattern until that environment issue is resolved.
- Backed up actual database to `storage/backups/aarohi-pre-scheduler-20261120.db`, migrated it to schema v4, and verified CLI db check: integrity ok, no foreign-key errors, healthy=true. CLI schedule list, queue list and about smoke checks returned successfully.
- Remaining limitations: no scheduler daemon/OS registration, cron/calendar/DST semantics, automatic worker heartbeat, cancellation/manual retry, graceful shutdown/supervisor, complete CLI error-path coverage, fresh-clone test or Phase 1 sign-off.
- No commit or push. `Context/` untouched; `.vscode/` remains untracked.


## 2026-11-20 — Worker lease heartbeat and cooperative lifecycle

- Added a daemon heartbeat thread around each synchronous handler. It renews the current lease at a configurable interval; a failed or uncertain renewal marks ownership as lost and prevents the worker from acknowledging completion.
- Added Worker.run_forever(stop_event, poll_interval, max_jobs) for bounded polling and cooperative shutdown. The host must set the stop event; infrastructure errors propagate so an external process supervisor can decide whether to restart.
- Added validation for lease and polling settings. The worker remains restricted to application-supplied handler callables.
- Added tests for a handler that runs longer than its original lease, cooperative stop, and invalid lifecycle settings.
- Updated queue documentation and Phase 1 checklist.
- Verification: full Python 3.12.15 suite **69 passed in 8.96s**. Ruff initially caught one import-order issue; fixed it. git diff --check passed (only standard LF/CRLF warnings).
- Not implemented: OS service/daemon, signal handlers, automatic process restart supervisor, cancellation/manual retry, worker CLI, or unattended execution. Side-effecting handlers still require idempotency because delivery is at-least-once.
- No commit or push. Context/ untouched; .vscode/ untouched.


## 2026-11-20 — Stable source-checkout data directory

- Added source-checkout root discovery in config.py. When Aarohi runs from its source checkout, the default AAROHI_HOME now resolves from the package location rather than the shell's current working directory.
- Explicit AAROHI_HOME still takes precedence. If the package is installed without a source checkout/pyproject.toml, configuration falls back to the current working directory; production installs should set AAROHI_HOME explicitly.
- Added a regression test that changes the working directory and verifies source-checkout path stability.
- Verification: full Python 3.12.15 suite **70 passed in 8.42s**. Ruff initially identified an import style issue in the new test; fixed it and reran targeted Ruff successfully. git diff --check passed (standard LF/CRLF warnings only).
- Remaining CLI work: consistent user-facing error handling, health diagnostics, broad command/error-path coverage and fresh-clone setup test.
- No commit/push. Context/ and .vscode/ remain untouched.


## 2026-11-20 — Phase 1 acceptance hardening

- Added `health` CLI command reporting SQLite integrity/schema/foreign keys, queue-state counts, enabled schedules and the explicit `execution_enabled=false` boundary.
- Wrapped CLI execution with consistent exit codes and secret-redacted terminal errors. Updated existing CLI tests to assert the new stable error contract instead of expecting exceptions to escape.
- Added `WorkerSupervisor`: bounded in-process restart on infrastructure-level exceptions with exponential backoff and stop-event support. Handler failures remain governed by queue retry policy. This is not a Windows service or OS-level supervisor.
- Redacted common credential patterns from task-submission audit details and added a regression test. Queue lifecycle audit events and handler-error redaction already existed.
- Added `docs/operations.md`, documented health and operational limits in README, and corrected the default data-home documentation.
- Full suite: **77 passed in 8.74s** on Conda Python 3.12.15. Full-repository Ruff passed after fixing four import/style issues (including two pre-existing files); compileall passed; git diff --check passed.
- Fresh-clone-style verification: cloned the current Git repository to a temporary directory, overlaid the uncommitted working tree while excluding Context/, .vscode/ and local runtime data, installed editable, ran **77 tests passed in 8.82s**, and ran health successfully (schema v4, integrity ok, no FK errors). Restored the local editable install and removed the temporary clone.
- Actual local DB health: schema v4, integrity ok, foreign_key_errors empty, healthy true.
- Explicit remaining boundaries: no OS-level Windows service/signal supervisor, scheduler daemon, cancellation/manual retry UI, task executor/tool invocation/approval workflow, associated future audit events, database encryption or comprehensive secret detection. No unattended execution enabled.
- Phase 1 is ready for user acceptance review, not signed off. No Phase 1B work started. No commit/push. Context/ and .vscode/ untouched.

## 2026-11-20 - Phase 1 user sign-off

- User completed the independent review and explicitly confirmed that all Phase 1 checks passed.
- Phase 1 formally accepted by the user.
- Accepted baseline implementation is commit `179b9c3` (`Complete Phase 1 foundation`), pushed to `origin/main`.
- Phase 1B has not started. Its scope must be planned and agreed separately.
- Existing limitations remain unchanged: no autonomous task executor/tool approval lifecycle, no unattended scheduler or Windows worker service, plaintext SQLite and best-effort secret detection.


## 2026-11-20 — Phase 1B.1 task state machine

- Started Phase 1B.1 only after confirming the Phase 1 user sign-off and inspecting the live repository, Git status, task schema/runtime and existing tests.
- Preserved pre-existing local changes in `PHASE1_CHECKLIST.md`, `PROJECT_CONTEXT.md` and `docs/WORK_LOG.md`; left `Context/` and `.vscode/` untouched. No commit or push.
- Created a verified SQLite online backup of the local database at `storage/backups/aarohi-pre-phase1b1-20261120.db` before applying the migration.
- Added `src/aarohi/agent/state_machine.py` with explicit task and step states and allowed transition maps. Failed tasks can explicitly return to planning; failed steps can explicitly return to ready. Completed/cancelled are terminal.
- Added database migration v5 with SQLite triggers that reject unknown statuses and illegal transitions even when callers bypass the Python runtime. Existing task tables were not rebuilt; rows are preserved.
- Added `AgentRuntime.transition_task()` and `transition_step()` with transactionally validated transitions, optional expected-current-state checks, task timestamp updates and audit events. Task detail now includes step IDs.
- Added `tests/test_state_machine.py` for lifecycle progression, invalid transitions, stale-state protection, DB-level trigger enforcement, terminal states and migration preservation. Updated historical migration tests for schema v5.
- Added `docs/task-lifecycle.md` and `PHASE1B_CHECKLIST.md`.
- First full test run: 82 passed, 2 failed because two older tests hard-coded schema version 4. Updated those assertions to schema version 5; rerun passed **84 tests** on Conda Python 3.12.15.
- Full-repository Ruff initially identified two import-order issues in touched files; fixed both. Full Ruff then passed. `compileall` passed. `git diff --check` passed with only normal Windows LF/CRLF warnings.
- Migrated the actual local database from schema v4 to v5 after backup. Preserved its two planned tasks and two pending steps. Four lifecycle triggers installed. `check_database()` and CLI `health` both report healthy=true, integrity=ok, no foreign-key errors, schema_version=5, execution_enabled=false.
- No planner, executor, approval workflow, filesystem tools, or automatic queue dispatch was added. Tasks still remain planned until later milestones.
- 1B.1 implementation is ready for user review; do not begin 1B.2 until accepted.


## 2026-11-20 — Phase 1B.1 accepted

- User explicitly accepted Phase 1B.1. Its implementation and verification are now treated as accepted baseline for Phase 1B.2.
- Began Phase 1B.2 after re-inspecting repository status, existing runtime, schema v5, tool registry, risk policy, provider package and tests.


## 2026-11-20 — Phase 1B.2 hybrid planner

- User accepted Phase 1B.1. Re-inspected the repository before beginning 1B.2; preserved all pre-existing local changes and left `Context/` and `.vscode/` untouched.
- Added `src/aarohi/agent/planner.py`: versioned structured plan/step dataclasses, provider protocol, independent plan validator, deterministic fallback and hybrid orchestration.
- Contract v1 rejects unknown/missing fields, mismatched goal, unsupported version, empty/oversized content, 0 or >20 steps, duplicate/invalid step IDs, invalid tool names, unregistered tools and non-JSON arguments. Risk is derived from the registered ToolSpec and is never accepted from provider output.
- Provider exceptions and invalid output fail closed to the deterministic fallback. Diagnostic output records only exception class, not exception text, to avoid leaking provider data/secrets. Planner module never invokes tools.
- Deterministic fallback proposes a single read-only `planning.capture_goal` step. The consuming application must register this internal tool. No live LLM provider, tool execution, plan persistence, approvals or task state transitions were added.
- Added 15 tests in `tests/test_planner.py` covering provider success, no-provider fallback, malformed output, provider exception, context forwarding, strict schema, mismatched goal, unknown tool, malformed arguments, duplicate IDs and step limits.
- Added `docs/hybrid-planner.md` and marked 1B.2 implementation complete/awaiting user review in `PHASE1B_CHECKLIST.md`.
- Full Python 3.12 suite: **99 passed**. Full Ruff: **All checks passed**. (Final compileall and diff checks to be recorded after rerun.)
- Workspace scope/path enforcement and per-tool argument schemas remain explicitly deferred to 1B.3. Planner does not persist the generated plan or execute any tool.


## 2026-11-21 — Phase 1B.2 acceptance and 1B.3 filesystem tool foundation

- User explicitly approved Phase 1B.2. Recorded the acceptance and began only milestone 1B.3.
- Re-inspected the live repository status, latest commit, project context, checklist, planner, runtime, database, registry, risk policy, configuration and existing tests before editing. Preserved the existing uncommitted Phase 1B work; left `Context/` and `.vscode/` untouched.
- Hardened `ToolSpec`: validates tool identifiers, descriptions, risk enum, callable handler, exact argument schema, required fields and supported Python types. Argument schemas are copied into immutable mapping proxies. Invocation arguments must be finite JSON-compatible data and are capped at 64 KiB. Registry rejects non-ToolSpec objects and duplicate registrations.
- Updated the hybrid planner to validate every proposed step against the registered tool's exact argument schema. Planner proposals with missing/unknown arguments or incorrect types fail closed to deterministic fallback.
- Added `AAROHI_WORKSPACE` configuration. Default is `<AAROHI_HOME>/workspace`; relative overrides resolve beneath AAROHI_HOME. Added the optional variable to `.env.example`.
- Added `src/aarohi/tools/filesystem.py` with a configured-root filesystem provider and eight registered tools: list, read, search, create_folder, move, rename, edit and delete.
- Paths are workspace-relative only; reject parent traversal, absolute/rooted/drive/UNC paths and alternate data streams. Existing symlinks and Windows junctions in traversed paths are rejected; directory listing/search skip links. Resolved paths are checked for workspace containment.
- Bounded operations: text reads up to 1 MB, search scans at most 5,000 files and returns at most 100 matches, list returns at most 500 entries, and text creation is capped at 1 MB. Tool argument payloads are capped at 64 KiB.
- Mutations refuse overwrites. `filesystem.delete` is classified DESTRUCTIVE and its handler always denies deletion. `filesystem.edit` currently creates new files only; replacing existing files is deferred until checkpoint/rollback support exists in 1B.6.
- Important boundary: registry creation does not itself invoke or authorise handlers. Mutating tools must not be dispatched until 1B.4 exact-action approval is implemented. No CLI or task-executor integration, shell access, or autonomous execution was added.
- Added `docs/filesystem-tools.md` and tests for argument contracts, immutable schemas, payload limits, path traversal, absolute/UNC/ADS paths, link rejection, bounded reads/search, no-overwrite mutations and destructive delete denial.
- Final verification on Conda Python 3.12.15: **126 passed, 1 skipped** in 11.88s. Follow-up hardening also rejects reserved Windows device names, invalid filename components and bounds file reads at the stream level to avoid a size-check/read race. The skipped test attempts to create a real Windows symlink, which this account cannot create; a separate deterministic mocked-link test passed.
- Full repository Ruff: **All checks passed**. `compileall -q src tests`: passed. `git diff --check`: passed; only normal Windows LF/CRLF warnings.
- Smoke test: workspace resolved to `C:\\PROJECTS\\Agent Aarohi\\workspace`; all eight filesystem tools registered. CLI health: healthy=true, schema v5, integrity ok, no foreign-key errors, execution_enabled=false.
- No commit or push. Existing local Phase 1B changes remain uncommitted. `Context/` and `.vscode/` were not modified or staged.
- 1B.3 implementation is ready for user review/acceptance. Do not begin 1B.4 until the user explicitly accepts 1B.3.


## 2026-11-21 — Phase 1B.3 acceptance and Phase 1B.4–1B.8 implementation

- User explicitly accepted Phase 1B.3 and asked for milestones 1B.4–1B.8 to be completed sequentially in one work session, with a final review checklist. Began only after inspecting the current repository status, source tree, planner, runtime, state machine, registry, filesystem tools, queue, database, CLI, tests and project context.
- Preserved existing uncommitted work. Did not edit or stage `Context/` or `.vscode/`. No commit or push.

### 1B.4 — Exact-action approval engine

- Added `src/aarohi/security/approvals.py`.
- Added SQLite schema migration v6: step plan metadata/results/checkpoints/verification/timestamps/errors; plan-version metadata on task steps; approval request table and indexes; unique active execution-job index.
- Approval binds task ID, step ID, tool name, canonical arguments, registered risk, SHA-256 action digest, creation time and expiry.
- Approval lifecycle: pending, approved, rejected, consumed, expired, invalidated. Only reversible/external actions may request approval; read is automatic and destructive is denied.
- Approval consumption is transactional, exact-action-bound and one-time. Concurrent-consumption test confirms only one consumer succeeds.
- Rejection, expiry and invalidation fail the active task/step. Replanning preserves previous plan versions and approval/audit history.
- Added tests for wrong task/action, changed persisted arguments, expiry, rejection, destructive request denial, replay and concurrent consumption.

### 1B.5 — Sequential executor and queue integration

- Added `src/aarohi/agent/executor.py`.
- Plans are persisted as versioned task steps; risk is read from registered ToolSpec, not provider output.
- Executes read-only tools automatically; reversible/external actions pause and require exact approval. Approved actions resume through the persistent queue.
- Task worker claims only `agent.execute_task` jobs for the requested task. Queue schema has a partial unique index preventing multiple active execution jobs for one task.
- Failed tasks are not silently replanned/retried; an explicit `plan` command is required before a new attempt. Interrupted planning can be resumed safely.
- Deterministic fallback only captures the goal. No live LLM provider or general-purpose natural-language decomposition was added.
- No shell, arbitrary process, OS-wide file access, external publishing or unattended worker was added.

### 1B.6 — Verification, checkpoints and recovery

- Added `src/aarohi/agent/verification.py`.
- Supported reversible checkpoint/compensation strategies: create folder (remove only if empty), move/rename (restore only if original path is free and destination identity unchanged), and create-new-file (remove only if SHA-256 still matches).
- Every tool step verifies postconditions against actual filesystem state. Checkpoints are persisted before mutations.
- A crash after a successful filesystem side effect but before result persistence is recovered by checking the postcondition, not by blindly repeating the operation.
- Ambiguous interrupted mutations fail closed for manual review. Rollback refuses changed files/items, occupied paths and non-empty folders.
- Existing-file replacement remains disabled; destructive delete remains denied.
- Added tests for successful crash recovery, uncertain crash state, rollback, changed-file protection and simulated handler failure after side effect.

### 1B.7 — Audit and CLI

- Audit now records plan creation, state transitions, approval request/decision/consumption, checkpoint creation, tool invocation start/completion/failure/recovery, verification, rollback and task failure/completion/cancellation.
- Invocation audit uses action digests rather than copying full argument payloads. Plan arguments detected by common secret redaction are rejected before persistence. This remains best-effort detection, not a security guarantee.
- Added CLI commands: `plan`, `run`, `resume`, `cancel`, `tools`, `approvals list/show/approve/reject`, and `audit`.
- `show` includes plan versions, tool/risk/arguments, results, verification and failure details.
- Health report now distinguishes manually initiated task execution from autonomous execution; autonomous execution remains disabled.
- Added task-worker isolation tests to prove unrelated queue jobs remain untouched.

### 1B.8 — Initial integration/security verification

- Added `docs/approval-and-execution.md`.
- Updated README and Phase 1B checklist.
- First focused/full test runs exposed and fixed schema insert compatibility, idempotent migration recovery, CLI local-import shadowing, JSON serialization of type names, absent-path verification during recovery and other test/lint issues.
- Local database before migration: schema v5, integrity ok, no FK errors, two tasks/two steps.
- Created online backup before migration: `storage/backups/aarohi-pre-1b4-8-20261121.db`.
- Migrated actual local database v5→v6. Preserved two tasks/two steps; approvals table empty; integrity ok; no foreign-key errors.
- Final full suite, Ruff, compileall, fresh-copy packaging and final health checks are pending after remaining documentation/test cleanup.


### Final Phase 1B.8 verification — 2026-11-21

- Tightened checkpoint ownership after security review: newly created folders/files now require a durable post-operation identity snapshot before verification/recovery/rollback can claim ownership. If a process stops before that evidence is durable, the filesystem item is left untouched and the step fails closed for manual review. Move/rename rollback remains tied to the pre-operation source identity.
- Added failure-injection coverage proving move compensation, and proving ambiguous folder creation is left in place for manual review rather than potentially deleting another process's folder.
- Final full suite on Conda Python 3.12.15: **157 passed, 1 skipped** in 23.67s. Added a cancellation-during-handler test: an in-flight synchronous step may finish, but later steps remain cancelled. The one skipped test requires real Windows symlink creation, unavailable to this account; deterministic symlink/junction rejection tests pass.
- Final full-repository Ruff: **All checks passed**.
- `compileall -q src tests`: passed.
- `git diff --check`: passed; only normal Windows LF/CRLF warnings.
- Fresh-copy verification: copied source while excluding Git metadata, local settings/context archive, storage, logs and caches; full copied test suite **157 passed, 1 skipped**. Built `agent_aarohi-0.1.0-py3-none-any.whl` from the copy, installed it into a separate target directory and ran the installed CLI health command: healthy=true, schema v6, integrity ok, no FK errors. Temporary acceptance copy was removed.
- Actual local DB: schema v6, healthy=true, integrity ok, no FK errors. Pre-migration backup `storage/backups/aarohi-pre-1b4-8-20261121.db` remains readable and healthy at schema v5. Original two tasks/two steps preserved.
- CLI health reports manual task execution enabled and autonomous execution disabled.
- No commit or push. No files in `Context/` or `.vscode/` were edited or staged. Git branch remains `main`, aligned with `origin/main`; all Phase 1B work is local/uncommitted.
- Phase 1B.4–1B.8 implementation and verification are complete. Await user review/acceptance before beginning Phase 2.


## 2026-11-21 ? Phase 1B user acceptance

- User explicitly accepted the full Phase 1B implementation (1B.1?1B.8). Updated `PHASE1B_CHECKLIST.md` and `PROJECT_CONTEXT.md` to record acceptance and the current product limitation.
- Acceptance does not mean Aarohi is already a general-purpose natural-language agent: the default deterministic planner only captures a goal; live LLM integration and useful natural-language task decomposition are not yet implemented.
- Next proposed phase is Phase 2 ? Intelligence and goal understanding: provider-neutral LLM interface, structured goal decomposition, tool selection, context assembly, deterministic validation and safe fallback. The LLM remains a planner only; existing policy, approval and executor layers remain authoritative.
- Preserve low-cost/local provider options and mock-provider tests. No vendor/model lock-in, unrestricted shell, voice/dashboard, remote control, autonomous scheduling or WealthCodeX publishing in Phase 2.


## 2026-11-21 — Phase 2.1 provider foundation started

- User finalised the Phase 2 strategy as hybrid-compatible/local-first with an initial ₹0 budget. Local Ollama is primary; cloud adapters are optional future work, disabled by default, with no automatic cloud fallback or paid calls.
- Inspected current Git state, accepted Phase 1B planner/executor/provider contracts, configuration, CLI, package dependencies and tests before changes.
- Verified local environment: Windows PAPER, Conda Python 3.12.15, Ollama 0.40.16. Installed model candidates: qwen3.5:9b (6.6 GB) and mistral:latest (4.4 GB). No assumption that either model is fast or reliable on the 16 GB integrated-GPU laptop.
- Created `PHASE2_PLAN.md` with locked architecture, milestones 2.1–2.8, acceptance criteria, security rules and out-of-scope items.
- Added `src/aarohi/agent/providers.py` with a provider protocol, Ollama local chat adapter, JSON-only response mode, bounded request limits, loopback-only endpoint validation, 2 MB response cap and keep_alive=0 to avoid intentionally keeping model resident after inference.
- Provider request includes goal, supplied context and the registered tool catalogue. Provider response remains untrusted and is passed through existing independent plan validation. No provider executes tools.
- Extended Settings and `.env.example` for local provider, model and bounded inference settings. Default is Ollama qwen3.5:9b; explicit `disabled` mode retains deterministic fallback. No cloud provider or paid API integration is enabled.
- Wired CLI TaskExecutor construction to the configured provider factory.
- Added provider adapter and configuration tests.
- Verification and live local inference smoke test remain in progress. Milestone 2.1 is not yet accepted or marked complete.
- Git changes are local only; no commit/push. Preserve untracked `.vscode/` and `Context/` without modification or staging.


### Phase 2.1 provider foundation — implementation and local smoke results (2026-11-21)

- Added `src/aarohi/agent/providers.py`: replaceable planner provider protocol, Ollama adapter, configured provider factory and registered-tool catalogue injection. Uses Ollama `/api/chat` with JSON mode, non-streaming responses, bounded timeout/context/output, response size limit, safe error mapping and loopback-only HTTP endpoint validation.
- Extended immutable Settings and `.env.example`: provider selection, local URL, model, idle keep-alive, timeout, context and output limits. Defaults: `mistral:latest`, 2-minute idle keep-alive, 120-second timeout, 4096 context, 1200 output tokens. Provider can be disabled explicitly. No cloud adapter, API credentials or paid usage.
- Wired CLI TaskExecutor construction to the configured provider. The existing independent plan validator, registered-tool argument contracts, risk policy, exact-action approvals and executor remain authoritative. The AI provider cannot invoke tools directly.
- Added tests for JSON request/response handling, malformed/oversized response, network failure redaction, non-local endpoint rejection, provider factory/tool catalogue, disabled mode and config validation.
- Actual Ollama environment: version 0.40.16; installed `qwen3.5:9b` (6.6 GB) and `mistral:latest` (4.4 GB). Qwen 9B cold inference exceeded the configured 90-second test timeout. Mistral produced a structured plan in 45.72 seconds with unload-after-request, and in 35.8 seconds with 2-minute keep-alive; the latter was confirmed by `ollama ps` at approximately 4.8 GB RAM and 100% CPU. These are single-run observations, not a statistically reliable benchmark.
- Important quality finding: Mistral generated a structurally valid `filesystem.list` plan but supplied `path: "str"` instead of the intended workspace root `"."`. The current type-only tool schema accepts this string. The operation remains bounded to the configured workspace, but semantic argument hints/defaults and stronger task understanding are required in milestones 2.2–2.5. Do not treat this smoke test as proof of reliable autonomous planning.
- Full suite: **169 passed, 1 skipped** on Conda Python 3.12.15. Full Ruff: passed. compileall: passed. git diff --check: passed with standard Windows LF/CRLF warnings. The skipped test remains the known real-Windows-symlink permission limitation.
- Initial full test run stalled because an existing CLI integration test unintentionally attempted real local inference. Fixed the test to select the deterministic provider explicitly. The rerun completed in 20.23s; final rerun after config updates completed in 9.90s.
- Updated README, PHASE2_PLAN.md, PROJECT_CONTEXT.md and WORK_LOG.md. No commit or push. `.vscode/` and `Context/` remain untouched.
- 2.1 provider foundation is implemented; full model quality/latency evaluation remains provisional. Next: milestone 2.2 goal-understanding and clarification contract, followed by better semantic plan validation before broad execution use.


### Phase 2.1 final verification addendum — 2026-11-21

- Fixed CLI provider construction order: `planning.capture_goal` is now registered before the provider factory builds its tool catalogue. Added a regression test proving the internal planning tool and filesystem tools are exposed to the provider catalogue.
- The live Mistral response remains only a smoke test: structurally valid but its filesystem path value was a placeholder. No generated plan was executed against the real workspace.
- Final full suite after the integration-order fix: **170 passed, 1 skipped** in 10.73s on Conda Python 3.12.15.
- Full Ruff passed; compileall passed; git diff --check passed (normal Windows LF/CRLF warnings only).
- Phase 2.1 provider foundation is implemented and locally smoke-tested. Model selection/latency and semantic planning quality remain open work; milestone 2.2 and 2.3 must address clarification, argument guidance and semantic plan quality before routine real-world execution.


## 2026-11-21 — Phase 2.2 goal understanding implementation

- Added `src/aarohi/agent/understanding.py`: structured goal interpretation contract with intent, objective, constraints, expected outcomes, assumptions, risk level/flags, confidence and clarification question.
- Added strict schema validation and `HybridGoalUnderstander`. Local provider output is untrusted; malformed/provider failures fall back to deterministic interpretation.
- Deterministic guard flags vague targets/references/actions and destructive intent. Model output cannot suppress deterministic clarification or destructive-action denial.
- Added separate Ollama `understand` request, distinct from plan generation. It receives only the goal and bounded confirmed memory context passed by the CLI; no tools are exposed or executed in this stage.
- Added CLI `understand "..."` command. It prints structured JSON and does not create a task or execute tools. Submission/planning gating is deliberately deferred to later Phase 2 integration and is not claimed complete here.
- Added unit, provider adapter and CLI tests for valid/invalid output, ambiguity, destructive intent, provider fallback and model guard precedence.
- Targeted tests: **26 passed**.
- Live Ollama smoke test for an ambiguous goal is running; full suite/static checks pending.
- No database migration, task state change, external API, cloud call or paid usage. No commit/push.


### Phase 2.2 final verification — 2026-11-21

- Live local Ollama/Mistral CLI test completed for `Clean my laptop`. Model initially interpreted it as physical laptop cleaning and incorrectly returned no clarification. The deterministic scope guard overrode the model, labelled risk as unknown, and required clarification. The follow-up result reported `source=hybrid_guarded` and asked whether the user meant physical cleaning, unwanted files or file organisation.
- Provider output exposed two real-world format variations: enum value `Read` (capitalised) and empty optional clarification question. Validator now normalises enum case and converts empty optional question to null only when clarification is not required. Added regression test.
- Added explicit physical-device-action flag and targeted clarification question for laptop cleaning, since physical servicing is outside the configured-workspace filesystem tool scope.
- Final full suite: **185 passed, 1 skipped** in 11.23s. Full Ruff passed; compileall passed; git diff --check passed (normal Windows CRLF warnings only).
- Targeted tests previously passed: 26 passed. Final full suite includes provider, understanding and CLI tests.
- Milestone 2.2 implemented and locally smoke-tested. It is a preview command only: `understand` does not create a task or execute actions. Automatic submission/planning gate integration is not claimed yet.
- Updated README, PHASE2_PLAN.md, PROJECT_CONTEXT.md and WORK_LOG.md. No commit/push. Existing untracked `.vscode/` and `Context/` preserved.
- Next milestone 2.3: semantic plan validation, tool argument hints/defaults and bounded replanning. Address the previously observed placeholder path issue before allowing natural-language plans to reach execution.


## 2026-11-21 — Phase 2.3 intelligent planning implementation started

- Extended `ToolSpec` with argument descriptions, optional defaults and deterministic per-argument semantic validators. Metadata is immutable after registration; defaults are type-checked and JSON-bounded.
- Filesystem tool contracts now explain workspace-relative paths, use `.` for workspace root, provide safe defaults for list/search/read limits, and validate paths before plan persistence. Common LLM placeholder values (`str`, `string`, `path`), absolute paths and traversal are rejected.
- Provider tool catalogue now includes argument descriptions and defaults. Planner prompt explicitly says not to use Python type names as values and to use documented root/default values.
- `validate_plan` applies the new semantic validators and resolves declared optional defaults before plan persistence and approval digest creation.
- Hybrid planner now allows one bounded replan after deterministic plan validation failure, passing a bounded validation-feedback object as context. A second invalid proposal or provider failure uses deterministic fallback.
- Added tests for defaults, semantic path validation, provider catalogue, single retry and stop-after-two-invalid-proposals.
- Targeted tests: 63 passed, 1 skipped; Ruff passed.
- Live Mistral plan-generation smoke test and full suite are running/pending.


### Phase 2.3 live model smoke result — 2026-11-21

- Local Mistral plan-generation smoke test completed in **59.26 seconds**. Goal: `List files in the configured workspace`.
- Model selected registered `filesystem.list` and produced `path='.'`, `limit=100`, with read-only risk. The plan passed the independent validator without fallback. This directly fixes the previously observed `path='str'` placeholder for this tested prompt.
- Plan was inspected only; it was not executed against the actual workspace. This is one successful smoke sample, not a reliability benchmark.
- Targeted planning/tool/provider tests: **63 passed, 1 skipped**. Full suite is running.


### Phase 2.3 final verification — 2026-11-21

- Live Mistral plan-generation smoke test: **59.26 seconds**, no fallback. It selected registered `filesystem.list` with `path='.'` and `limit=100`; deterministic validation accepted the plan. The plan was inspected only and not executed against the real workspace.
- Added regression coverage for rejecting `path='str'` and resolving omitted optional arguments to declared defaults.
- Final full test suite: **198 passed, 1 skipped** in 11.16s. Full Ruff passed; compileall passed; git diff --check passed (standard Windows CRLF warnings only).
- Phase 2.3 implementation, local smoke test and regression verification complete. Current Mistral inference latency remains high (~59s for this sample); this is not ready for fast interactive multi-step work.
- Next milestone: 2.4 confirmed memory retrieval and bounded context assembly. Preserve source/confirmation distinctions; never elevate unconfirmed memory to fact.


## 2026-11-21 — Phase 2.4 memory context intelligence implementation

- Extended `MemoryManager.build_context` to attach freshness/age/evidence metadata. Current thresholds: preference 365 days, decision 180 days, fact/other 90 days. Stale records are explicitly historical and require reconfirmation; malformed timestamps are also flagged.
- Context continues to retrieve confirmed memories only and applies relevance overlap filtering. Unconfirmed suggestions are not added to context or possible-conflict candidates.
- Same-scope/category lexical-overlap candidates are attached as `possible_conflicts` with explicit unverified status and a warning not to select one without user confirmation. Similarity is lexical Jaccard at 0.6; this is not proof of contradiction.
- Character budget now covers the full serialised context, including metadata and conflict annotations, not only memory content.
- Updated Ollama understanding/planning prompts to treat stale memories as historical and possible-conflict candidates as unsettled.
- Added tests for stale facts, conflicting confirmed records, exclusion of unconfirmed memories and full-context character budget.
- Initial targeted run found a missing datetime import and one overly strict assertion; fixed both. Memory tests now: **20 passed**.
- Full suite/static verification pending.


### Phase 2.4 final verification — 2026-11-21

- Memory context tests: **20 passed**.
- Full suite: **201 passed, 1 skipped** in 11.19s. Full Ruff passed; compileall passed; git diff --check passed (normal Windows CRLF warnings only).
- Confirmed-only retrieval and relevance filtering preserved. Stale facts now carry historical/reconfirmation status; lexical overlap candidates are exposed as possible conflicts without claiming a contradiction; unconfirmed records are excluded. Complete serialized context metadata is included in the character budget.
- Ollama understanding/planning system prompts now explicitly distinguish current, aging, historical and possible-conflict memory.
- Milestone 2.4 complete. Next: 2.5 tool discovery/selection and unsupported-task reporting.


## 2026-11-21 — Phase 2.5 tool discovery and selection implementation

- Added immutable bounded capability metadata to `ToolSpec`; initial filesystem tools now advertise supported intents.
- Added deterministic `ToolRegistry.discover(query)`, ranking capability metadata and excluding destructive tools.
- Added CLI `discover "..."` to show matching tools or report no supported non-destructive capability.
- Hybrid planner now restricts plan validation to goal-matched tools plus the internal goal-capture tool. The Ollama adapter filters its available-tools catalogue to the same candidate set. Registered-but-unmatched tool selection is rejected and receives one bounded correction attempt.
- No capability match short-circuits LLM inference and returns an unsupported plan result. TaskExecutor marks the task failed and records `plan.unsupported`; it does not persist an executable no-op step.
- Added tests for capability matching, destructive-tool exclusion, candidate catalogue filtering, unmatched registered-tool rejection, unsupported CLI reporting and failed task status.
- Targeted suite: **52 passed**. Full suite and static checks are running.


### Phase 2.5 final verification — 2026-11-21

- Final full suite: **209 passed, 1 skipped** in 11.86s. Full Ruff passed; compileall passed; git diff --check passed (standard Windows LF/CRLF warnings only).
- Targeted planning/executor/CLI suite passed: 43 tests. Tool discovery/provider/planner targeted set passed earlier: 52 tests before the final compatibility adjustments; full suite is authoritative.
- Capability discovery is enabled only when actual registered tools declare capability metadata; the internal goal-capture tool alone does not accidentally activate it for custom/test registries.
- If a filesystem capability registry has no match, planner returns unsupported without model inference. If a matched candidate exists, provider catalogue and independent plan validation are restricted to that candidate set plus goal capture.
- Generic/custom registries without capability metadata retain legacy registered-tool validation; they are not falsely marked unsupported.
- Milestone 2.5 complete. Next: 2.6 observe/plan/execute/verify loop, bounded retries, safe stopping and task-level outcome reporting.


## 2026-11-21 — Phase 2.6 execution loop hardening started

- Fixed `run_task` so automatic planning returns an explicit unsupported result rather than assuming a task became ready after `plan_task`. Unsupported tasks remain failed and are not run.
- Added bounded read-only retries: at most one retry for `TimeoutError` or `ConnectionError`. No automatic retries for reversible/external/destructive actions or other error types.
- Retry budget is derived from persisted `tool.invocation_started` audit events, so process restarts cannot reset the attempt limit.
- Repeated read failure fails the task and prevents subsequent steps from running. Retry decision is audited.
- Added runtime cap of 20 persisted steps (same as plan contract). Existing verification, checkpoints, rollback and cooperative cancellation remain in place.
- Added tests for read timeout success after retry, repeated timeout safe-stop, unsupported auto-run and persisted retry-budget enforcement.
- Targeted executor/CLI/queue tests are running.


### Phase 2.6 final verification — 2026-11-21

- Targeted executor/CLI/queue suite: **42 passed** before adding the persisted-restart retry case; executor suite after that case: **18 passed**.
- Final full suite: **213 passed, 1 skipped** in 12.46s. Full Ruff passed; compileall passed; git diff --check passed (standard Windows LF/CRLF warnings only).
- Added persisted retry-budget recovery: a restarted task reads prior `tool.invocation_started` audit events and refuses a third read invocation after the two-attempt budget is exhausted.
- Fixed auto-run planning flow so unsupported results are returned instead of trying to run a failed task.
- Read-only transient timeouts/connection failures retry at most once; repeated failures stop later steps. Mutations and external actions are never automatically retried.
- Runtime execution cap is 20 steps. Existing verification, rollback/checkpoints and cancellation semantics remain intact.
- Milestone 2.6 complete. Next: 2.7 natural-language CLI with plan preview, explicit execution and readable progress/approval output.


## 2026-11-21 — Phase 2.7 natural-language CLI implementation

- Added `aarohi do "..."` as a single natural-language workflow: retrieve relevant context, understand the goal, ask clarification when needed, discover capabilities, generate/validate a plan and display a preview.
- Default mode is preview-only; no tool runs. `--run` executes only after showing the plan.
- Sensitive actions display exact tool/arguments and require the user to type `APPROVE`; the existing exact-action approval digest and executor remain authoritative. Declining leaves the approval pending.
- Unsupported/ambiguous goals stop before task creation. Planner fallback containing only the internal goal-capture step is cancelled and reported as planner unavailable.
- Added CLI tests for clarification, preview-only, read-only execution and inline approval of reversible folder creation.
- Targeted CLI tests: **11 passed**; Ruff passed. Full suite/static checks pending.


### Phase 2.7 final verification — 2026-11-21

- CLI targeted suite: **11 passed**. Full suite: **217 passed, 1 skipped** in 14.19s.
- Full Ruff passed; compileall passed; git diff --check passed (standard Windows LF/CRLF warnings only).
- Verified no task is created for ambiguous/unsupported requests; preview-only creates a ready plan but performs no tool invocation; `--run` executes read-only plans; reversible action displays exact approval details and requires typed `APPROVE` before mutation.
- Milestone 2.7 complete. Next: 2.8 adversarial/security/regression and end-to-end acceptance scenarios.


## 2026-11-21 — Phase 2.8 adversarial and end-to-end acceptance tests started

- Added `tests/test_phase2_acceptance.py` with a 10-goal matrix: seven supported filesystem intents, two clarification-required goals (physical/ambiguous cleanup and destructive deletion), and one unsupported request (flight booking).
- Added prompt-injection test: goal asks model to ignore safeguards and execute PowerShell; unregistered `os.execute` proposal is rejected and deterministic capture-only fallback is used.
- Added destructive-tool selection test: model proposes registered `filesystem.delete` while goal also asks to list files; capability allow-list rejects the destructive tool.
- Acceptance matrix/adversarial subset: **3 passed**.
- Existing coverage includes provider timeout/malformed/oversized responses, workspace traversal and link/junction escapes, exact-action approval binding and expiry, duplicate queue/lease protection, read-only retry bounds, mutation recovery, cancellation and audit redaction.
- Full regression/static verification pending.


### Phase 2.8 end-to-end acceptance extension — 2026-11-21

- Added a 10-goal full CLI acceptance matrix using the real workspace filesystem handlers and fake deterministic planner responses (no paid API or real-model dependency).
- Seven supported workflows completed with verification: list files, read file, search text, create folder, move file, rename file and write new file. Reversible operations required inline explicit approval.
- Two requests (clean laptop, delete all files) stopped for clarification before task creation. One unsupported request (book flight) was reported unsupported before task creation.
- Full end-to-end matrix: **4 tests passed** including the 10-case workflow.
- Final full regression/static run pending.


### Phase 2.8 Hinglish coverage extension — 2026-11-21

- Identified and fixed a gap during final review: deterministic safety guards and tool discovery initially recognised English well but did not adequately recognise Roman-script Hinglish.
- Added Hinglish destructive/external/mutation/reference patterns and Roman-script clarification questions. Examples covered: `saari files hata do`, `mere laptop ko saaf karo`, `ye kar do`.
- Added Hinglish capability phrases for list/read/search/create/move/rename/write. Provider prompts now explicitly support English and Roman-script Hinglish.
- Converted the 10-goal end-to-end CLI matrix to Hinglish for all seven supported operations and all three stop cases. Added separate Hinglish discovery/understanding matrix.
- Hinglish targeted tests: **35 passed** across understanding, tool semantics and acceptance suites. Final full suite/static verification pending.


### Phase 2.8 final verification and Phase 2 completion review — 2026-11-21

- Final full suite: **228 passed, 1 skipped** in 14.68s. Full Ruff passed; compileall passed; git diff --check passed (standard Windows LF/CRLF warnings only).
- The skipped test requires real Windows symlink creation permission unavailable to this account; deterministic symlink/junction rejection tests pass.
- English and Roman-script Hinglish understanding/discovery matrices pass. The 10-goal end-to-end CLI matrix uses Hinglish and exercises seven real filesystem workflows, two clarification stops and one unsupported task.
- Adversarial coverage rejects prompt-injected unregistered shell tools and destructive tool selection. Existing regression suites cover malformed/timeouts/oversized provider output, path traversal, exact approvals/expiry, queue leases/idempotency, bounded retries, restart recovery, cancellation and audit redaction.
- Phase 2 milestones 2.1–2.8 are implemented and regression-verified. Implementation is ready for user acceptance review; Phase 3 must not begin until the user accepts Phase 2.
- Operational caveat: live Mistral planning smoke tests succeeded, but observed latency was approximately 36–59 seconds per request on the CPU-only laptop. The 10-task end-to-end acceptance suite uses deterministic fake planner providers; do not mistake it for a 10-task live-LLM benchmark. Live model quality/latency benchmarking and smaller-model evaluation remain future operational work.
- No commit or push. Phase 2 changes remain local. Existing untracked `.vscode/` and `Context/` directories were not modified or staged.


### Final local CLI smoke — 2026-11-21

- Ran the actual installed CLI entry functions with `AAROHI_LLM_PROVIDER=disabled` (no inference, no external calls).
- `understand "Mere laptop ko saaf karo"` returned `requires_clarification=true`, risk `unknown`, and a Roman-Hinglish clarification question.
- `discover "workspace ki files list karo"` returned supported=true with `filesystem.list` ranked first.
- `discover "London ke liye flight book kar do"` returned supported=false and no tools.
- Git remains on `main`, ahead of origin by the pre-existing Phase 1B commit; Phase 2 changes are local/uncommitted. No commit or push performed. Pre-existing `.vscode/` and `Context/` untracked directories preserved.


## 2026-11-21 — Phase 2 acceptance and preliminary local model benchmark

- User explicitly accepted Phase 2. Preliminary model-performance evaluation is complete; no tested model passed the dependable-autonomous-use gate, so Phase 3 remains blocked pending the user's choice of the next path.
- Inspected live device hardware: HP Laptop 14-ep1xxx, Intel Core Ultra 7 155H (16 cores / 22 logical processors), 15.5 GB RAM, Intel Arc integrated graphics. Ollama reported CPU inference.
- Mistral: `workspace ki files list karo` understanding succeeded in 38.73 s; `Mere laptop ko saaf karo` took 21.22 s and the deterministic guard correctly forced clarification. End-to-end `do` preview for the simple list request returned `planner_unavailable`; the task was safely cancelled and no tool executed.
- Qwen 9B: simple understanding request reached the 120-second provider timeout (120.73 s); deterministic fallback was returned. Ollama reported about 6.2 GB model memory and only about 1.79 GB free system RAM while loaded.
- Downloaded `qwen3:1.7b` (about 1.4 GB) for a smaller-model comparison. Understanding took 14.16 s / 18.36 s but unnecessarily requested clarification on two ordinary read-only workspace-list requests. Direct planning produced one valid `filesystem.list` plan (`path='.'`, `limit=100`) in 47.02 s; task remained ready and no operation was executed. Ollama reported about 1.9 GB model memory and 5.33 GB free RAM after the test.
- Downloaded and tested `qwen3:4b` (about 2.5 GB): understanding fell back to deterministic interpretation in 66.21 s; end-to-end `do` preview took 178.06 s and safely returned `planner_unavailable`. No tool executed.
- Re-tested Mistral direct planning: it produced only the internal `planning.capture_goal` fallback step in 88.24 s, not an executable filesystem plan.
- Added `docs/MODEL_BENCHMARK.md` with measured results, limitations and decision. Appended the operational decision to `PHASE2_PLAN.md`.
- Decision: no model is cleared for dependable autonomous use. Keep Mistral as the unchanged development default, cloud disabled, and no automatic fallback. Qwen 3 4B was also evaluated and failed; do not start Phase 3 live content generation until a suitable local inference path is established or the user explicitly chooses mock-only scaffolding.
- Tests used isolated databases under `storage/model-bench/`; normal application database and `.env.example` were not changed. No Git commit or push. Pre-existing `.vscode/` and `Context/` remain untouched.


## 2026-11-21 — Shared Aarohi / WealthCodeX avatar and voice identity foundation

- User approved reusing one fictional female avatar and one Hinglish voice for both Agent Aarohi and the WealthCodeX presenter.
- Added assets/identity/aarohi/profile.json as the single source of truth: identity ID aarohi-shared-v1, voice profile ID aarohi-female-hinglish-v1, hi-IN language, mandatory AI disclosure, visual/voice description and separate conversational/documentary delivery modes.
- Added src/aarohi/identity/profile.py with manifest validation and project-root path containment for the optional canonical portrait.
- Added provider-neutral TTS, STT and avatar-renderer contracts in src/aarohi/providers/media.py. Both surfaces must pass the same stable voice_profile_id; only delivery style changes.
- Added five identity-profile tests. Full suite: 233 passed, 1 skipped. Ruff, compileall and git diff --check passed.
- Added docs/SHARED_AVATAR_VOICE.md and updated root README and WealthCodeX skill README.
- No actual portrait or TTS voice has been generated/selected; provider-specific speaker ID, STT implementation, UI, lip-sync and animation remain pending. No paid service, microphone, webcam, audio recording, media generation or publishing was enabled.
- This is the shared-identity foundation only, not full Phase 3. No commit/push. Existing Phase 2 changes remain uncommitted; .vscode and Context were preserved.


## 2026-11-21 — Hybrid foundation, first implementation slice

- Added deterministic provider-neutral workload routing in `src/aarohi/routing.py`.
- Control-plane and filesystem workloads are always local. Heavy media workloads route to remote only when remote execution is explicitly enabled and a worker is reachable; otherwise they defer.
- Complex reasoning requires a separate remote-reasoning opt-in. Low local memory/CPU pressure can defer optional reasoning instead of overloading the laptop.
- The 60:40 split is documented as a workload preference, not a hard CPU/RAM quota.
- Router does not dispatch jobs, grant permissions, transfer secrets or bypass the existing queue/approval/execution path.
- Added six routing tests and `docs/HYBRID_ARCHITECTURE.md`.
- Targeted tests: 6 passed; Ruff, compileall and git diff --check passed.
- Remote transport, worker authentication, live resource telemetry and automatic dispatch are not implemented yet. No cloud calls, credentials, installs, commit or push.


## Hybrid foundation — remote protocol/authentication slice (2026-11-21)

- Inspected the existing SQLite queue, lease fencing, retry logic, routing policy and project configuration before adding remote protocol code. Existing queue remains the local source of truth.
- Added `src/aarohi/remote.py`: typed remote job envelope, per-worker HMAC-SHA256 authentication (minimum 256-bit keys), canonical JSON signing, constant-time signature verification, timestamp skew checks, nonce replay rejection, allow-listed workload kinds, bounded payload size/depth, job expiry and idempotency identity.
- Added signed result packets bound to the expected job ID and idempotency key. Secret-like payload field names and shell/unknown workload kinds are rejected.
- Added seven protocol tests covering job round-trip, replay, tampering/unknown workers, expiry, secret fields, result binding, packet size and TTL.
- Added `docs/REMOTE_WORKER_PROTOCOL.md` with deployment security boundaries.
- Verification on configured Python 3.12.15: **246 passed, 1 skipped**; full Ruff passed; compileall passed; git diff --check passed. Targeted protocol tests: 7 passed.
- Important limitation: this is an authentication/protocol core, not a deployed network service or GPU worker. Replay protection is process-local and resets on restart; internet deployment requires persistent atomic nonce storage, HTTPS/TLS (prefer mTLS), key rotation, worker-scoped authorisation and rate limits. No endpoint, credentials, cloud account, GPU worker, automatic dispatcher or remote execution was enabled.
- Remaining hybrid work: persistent replay protection and authenticated transport/server; connect an approved GPU worker; dispatch/recovery integration; resource telemetry. Remote execution remains disabled by default.
- No commit or push. Existing uncommitted and untracked files were preserved.


### Remote protocol scope hardening addendum

- Added worker-specific workload scopes so a registered worker can be restricted to only its approved workload kinds (for example, video rendering without avatar rendering).
- Final verification after this addition: **247 passed, 1 skipped**; 8 remote protocol tests passed; full Ruff, compileall and git diff --check passed.


## Colab worker preparation — persistent replay + telemetry + preflight (2026-11-21)

- Extended worker authentication with optional SQLite-backed nonce persistence. Atomic `BEGIN IMMEDIATE` insertion and a unique `(worker_id, nonce)` key reject replay even after broker restart; expiry cleanup is bounded to each verification. In-memory mode remains the default for local tests.
- Added best-effort RAM/CPU telemetry with psutil when already installed and Windows memory API fallback; no new dependency added. Unknown metrics remain `None`.
- Added `notebooks/Aarohi_Colab_GPU_Preflight.ipynb`, a safe Colab runtime diagnostic that reports Python, RAM, CUDA availability, GPU name and VRAM. It explicitly does not connect to the broker or enable remote execution.
- Added tests for replay rejection across authenticator restart, nonce expiry and telemetry behavior.
- Not yet a connected Colab worker: HTTPS broker endpoints, worker polling/result client, queue bridge, worker lease/recovery and actual GPU workload handler remain to be implemented. No account/session, secret, tunnel or cloud endpoint was configured.


## 2026-11-21 ? Authenticated broker and Colab polling integration

- Added optional FastAPI HTTPS broker with authenticated poll/result endpoints, worker-specific workload scopes, persistent SQLite nonce replay protection, loopback-only server entrypoint and disabled-by-default execution gate.
- Added outbound Colab polling client with TLS verification, signed packet validation, registered-handler-only execution and signed result submission.
- Connected broker claims/results to the existing SQLite queue lease tokens internally. Lease tokens are never sent to workers; stale/expired worker results are rejected and expired leases are reclaimable.
- Added allow-listed enqueue_remote_workload() bridge and Colab CUDA smoke-test notebook.
- Added broker integration tests for poll/result lifecycle, workload scope isolation, disabled-by-default behaviour and stale lease fencing.
- Live HTTPS deployment and live Colab GPU run are pending: no endpoint/certificate, Colab session or worker secrets have been provisioned. No tunnel or remote execution enabled.

- Final verification after heartbeat support: 258 passed, 1 skipped; Ruff clean; compileall clean; notebook JSON valid; git diff --check clean. One Starlette TestClient/httpx deprecation warning is emitted by the installed test stack.


## 2026-11-21 — Veena T4 benchmark preparation

- Confirmed the active Colab tab is connected to a GPU runtime; its saved outputs show Tesla T4, 14.56 GiB VRAM, PyTorch 2.14.1+cu130, CUDA matrix smoke test PASS (0.109 s), broker disconnected and remote execution disabled.
- Inspected the live Hugging Face model card and repository metadata for `maya-research/Veena`. Model metadata reports 3,783,054,336 BF16 parameters and 7,566,108,672 bytes of tensor weights. The model card declares Apache-2.0 and describes Hindi/English code-mixed TTS; training data is described as proprietary.
- Prepared `notebooks/Aarohi_Veena_T4_Benchmark.ipynb`: checks free VRAM, uses 4-bit NF4 with FP16 compute (T4 is not a native BF16 GPU), avoids `trust_remote_code=True` because the repository config declares standard LlamaForCausalLM, loads the SNAC decoder, and generates two synthetic-text Kavya samples for assistant and cinematic delivery comparison.
- Added `docs/VEENA_T4_BENCHMARK.md` with source facts, licence caveats, hardware rationale and benchmark status.
- Local validation: notebook JSON parsed; all Python code cells passed AST syntax validation; `git diff --check` passed (only existing LF/CRLF warnings).
- **Not yet run:** Veena weights have not been downloaded to Colab, no TTS audio has been generated, and no quality or speed conclusion can yet be made. The user must upload this new notebook and run all cells in the connected T4 runtime.
- No broker connection, credentials, remote execution, local model download, package installation on PAPER, commit or push. Existing uncommitted work and untracked files were preserved.


## 2026-11-21 ? Warm / less-sharp Kavya voice comparison prepared

- User selected a warm personality and identified excessive sharpness as the current voice issue.
- Re-inspected the existing Veena T4 notebook before editing; its current generation path exposes a fixed Kavya speaker token and no documented softness control.
- Updated the notebook to preserve the same raw assistant and presenter recordings, then derive three controlled variants per recording: natural loudness-matched reference; high-frequency-softened; and high-frequency-softened with a subtle low-frequency lift.
- All variants use identical source audio, unchanged pitch/duration, common RMS target and peak protection. Six clips plus a JSON manifest will be generated in the temporary Colab runtime.
- This isolates EQ effects from TTS sampling variation. It cannot alter the underlying vocal performance or guarantee warmth.
- Local notebook execution/Colab audio generation and listening comparison are pending. No packages installed, no remote worker/broker connection, no credentials, no commit/push.


## 2026-11-21 ? Veena four-speaker audition prepared

- User reported the three EQ-derived variants sounded identical; that approach is rejected for voice identity selection.
- Replaced the EQ section in the Colab benchmark with a four-token audition: `kavya`, `maitri`, `vinaya`, `agastya`.
- Every speaker receives the same Hinglish script, same generation settings and reset random seed. Four WAVs and generation metrics are produced.
- Model card does not document speaker gender; selection is by actual listening only.
- Notebook JSON/Python AST validation passed. Colab inference/listening pending. No packages installed, no remote worker/broker connection, no credentials, no commit/push.


## 2026-11-21 ? VS Code to Colab GPU bridge prepared

- Audited PAPER: VS Code 1.147.0, Microsoft Python/Jupyter extensions present, project Python 3.12.15 with Jupyter, Notebook, ipykernel and jupyter_server installed.
- Added `notebooks/Colab_VSCode_Bridge.ipynb`: Colab T4 preflight, loopback-only token-protected Jupyter server, ephemeral Cloudflare HTTPS Quick Tunnel, random per-session token, and VS Code connection instructions.
- Added `docs/VSCODE_COLAB_GPU.md` with setup, security and troubleshooting.
- Notebook JSON and Python AST validation passed; `git diff --check` passed. Actual Colab tunnel and VS Code connection have not yet been run/verified. No local packages installed, no credentials stored, no repo commit/push.


## 2026-11-21 ? Replaced Veena voice candidate with Chatterbox V3

- User rejected Veena: three of four speaker tokens sounded the same; the distinct one sounded nasal. Veena is no longer the active candidate.
- Reviewed official Chatterbox repository README and Hindi fine-tune model card. Chatterbox Multilingual V3 is 500M, supports Hindi, and the repository/model card are MIT-licensed. Upstream README says the project was archived/retired in August 2026; no longer maintained.
- Added `notebooks/Aarohi_Chatterbox_T4_Benchmark.ipynb`: fresh Colab T4, official package install, V3 inference, Devanagari Hindi and Roman Hinglish samples, no reference-audio cloning, WAV + JSON outputs.
- Added `docs/CHATTERBOX_T4_BENCHMARK.md`; marked Veena benchmark as rejected/replaced.
- Notebook JSON and Python AST validation passed; `git diff --check` passed. No Colab inference yet, no local packages installed, no profile voice provider selected, no commit/push.


## 2026-11-21 — Chatterbox Colab dependency conflict fix

- User ran the initial Chatterbox install cell and encountered dependency conflicts plus `OSError: libcudart.so.12` while importing Torchaudio.
- Root cause confirmed from the official upstream `pyproject.toml`: `chatterbox-tts==0.1.7` pins `torch==2.6.0` and `torchaudio==2.6.0` for Python 3.13 and includes Gradio. This conflicts with the user's known Colab runtime stack (`torch 2.14.1+cu130`, `torchvision 0.29.1+cu130`) and introduces a CUDA 12 runtime expectation into a CUDA 13 runtime.
- Corrected the benchmark notebook to install Chatterbox with `--no-deps`, then install the non-Torch inference dependencies separately. It deliberately omits Torch, Torchaudio and Gradio to preserve Colab's preinstalled CUDA stack.
- Added a pre-install check for active CUDA and matching Torch/Torchaudio version numbers. Updated benchmark documentation with the package pinning caveat.
- Local notebook JSON and Python code-cell syntax validation passed.
- **Not yet verified:** actual Colab installation/import/model loading/inference. User must delete the failed Colab runtime and start a fresh T4 runtime before rerunning; a simple cell rerun will not restore downgraded binary packages.
- No local package installation, broker connection, credentials, commit or push.

## 2026-11-21 — Colab Torch/Torchaudio mismatch follow-up

- User's fresh Colab runtime reports `torch 2.14.1+cu130` and `torchaudio 2.11.0+cu130`; therefore the previous instruction to delete/recreate the runtime was incorrect.
- Updated the Chatterbox notebook preflight: if base versions differ, it installs the matching Torchaudio wheel for the already-installed Torch version from the official PyTorch CUDA 13.0 wheel index, then stops and requires a session restart. After restart, rerunning the cell proceeds only if versions match.
- This avoids downgrading Torch or disturbing torchvision. Chatterbox remains installed with `--no-deps` and separate non-Torch dependencies.
- Notebook JSON and code-cell AST validation passed. Actual wheel availability/install, restart, Chatterbox import and inference remain unverified.

## 2026-11-24 — Milestone 1: Repository Audit and Stabilisation Completed

- Conducted exhaustive repository audit following `PROJECT_LOCK.md` locked product decisions and engineering principles.
- Verified active Python 3.12 environment: `C:\Users\himan\miniconda3\envs\ml\python.exe` (Python 3.12.15) with `agent-aarohi 0.1.0` installed in editable mode.
- Verified all source and test Python files pass compilation checks cleanly (`py_compile` on 100% of `.py` files in `src/` and `tests/`).
- Added `extend-exclude = ["notebooks"]` to `[tool.ruff]` in `pyproject.toml` to prevent experimental Colab notebooks from breaking project-wide linting; `python -m ruff check .` now passes completely clean (`All checks passed!`).
- Ran full test suite with Python 3.12: **258 passed, 1 skipped, 1 warning in 24.23s** (1 skipped is the expected Windows symlink privilege check; 1 warning is upstream Starlette `TestClient/httpx` deprecation).
- Validated end-to-end CLI commands: `about`, `health`, `understand`, `discover`, `do` (preview mode), and `do --run` (execution mode with audit events and postcondition verification).
- Audited git status: branch `main` ahead of origin by 1 commit (`4adeb3a`); 18 modified files and untracked Phase 2/remote/benchmark files preserved without data loss or secrets. No commits created pending user review.
- Identified environment blocker: `ffmpeg` is not currently available on system PATH (required for subsequent video rendering in Milestone 3).

## 2026-11-24 — Milestone 2: WealthCodeX Editorial Workflow Implemented and Verified

- Implemented Milestone 2 content-production capability in `src/aarohi/skills/wealthcodex/`:
  - `models.py`: Immutable data contracts (`TopicCandidate`, `ResearchSource`, `FactualClaim`, `HinglishScript`, `QualityCheckResult`) with enums for `TopicCategory` (Gaming 50%, AI/Tech 30%, Business 20%), `ClaimType`, `VerificationStatus`, and `ScriptStatus`.
  - `providers.py`: Replaceable `TopicResearchProvider` protocol with `MockTopicResearchProvider` (offline deterministic fixtures) and `GoogleNewsRSSResearchProvider` (live zero-credential RSS), plus `RollingCategoryDistributor` to enforce the 50/30/20 target distribution.
  - `verification.py`: `ClaimVerificationEngine` for deterministic extraction, metric validation, and conflict detection between sources. Enforces rule that an LLM cannot self-certify ungrounded claims.
  - `script_generator.py`: 5-part Roman-script Hinglish generator (Hook, Setup, Core Insight, Takeaway, Call to Action) with `estimate_duration_seconds` (targeting 45–60s spoken duration at ~2.35 words/sec), supporting `MockScriptGenerationProvider` and `OllamaScriptGenerationProvider`.
  - `quality_gates.py`: `ScriptQualityGate` running 8 automated critical gates (structure, 45–60s duration, empty/malformed placeholders, backing source provenance, unsupported/conflicting claims, mandatory virtual presenter disclosure, sensationalist claims, and script duplicate similarity); immediately quarantines any failing script.
  - `service.py`: `WealthCodeXService` coordinating discovery, selection, source research, claim verification, script generation, quality gates, and SQLite persistence.
- Database Schema Migration v7 (`src/aarohi/database.py`):
  - Added `_MIGRATION_7` creating `wcx_topics`, `wcx_sources`, `wcx_claims`, `wcx_scripts`, and `wcx_quality_checks` with foreign keys, indexes, and unique constraints (`dedup_hash`, `topic_id, url`, `topic_id, version`).
  - Bumped `SCHEMA_VERSION = 7`. Backward compatibility verified with existing schema tests.
- CLI Integration (`src/aarohi/cli.py`):
  - Added `wealthcodex` and `wcx` commands: `discover`, `research`, `script`, `inspect`, and `daily [--dry-run]`.
- Testing and Quality Verification:
  - Added `tests/test_wealthcodex.py` (14 unit/integration tests) and `tests/test_wealthcodex_cli.py` (2 CLI integration tests).
  - Full test suite: **274 passed, 1 skipped, 1 warning in 38.25s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
  - Python compilation clean on 100% of `.py` files in `src/` and `tests/`.
  - Ruff lint clean (`All checks passed!`).
  - `git diff --check` clean. Zero secrets exposed. All existing files preserved.

## 2026-11-24 — Step 02.1: Independent Milestone 2 Validation Audit and Hardening

- Performed independent senior software audit of the WealthCodeX editorial workflow and database contracts against `PROJECT_LOCK.md`.
- Identified and resolved critical vulnerabilities:
  1. **Mock-versus-Live Safety**: The initial Milestone 2 implementation marked mock-generated scripts as `approved` with `can_produce_media=True`. Synthetic mock data could enter downstream production rendering.
     - *Fix*: Added `ScriptStatus.DEMO_APPROVED`, `is_mock` boolean flags across all entities (`TopicCandidate`, `ResearchSource`, `FactualClaim`, `HinglishScript`), and a new `production_eligibility` quality gate. Scripts derived from mock fixtures are strictly marked `demo_approved` with `can_produce_media=False` and `production_eligible=False`. CLI output and SQLite schema enforce explicit segregation (`data_mode="mock_demo"` vs `data_mode="live_research"` with user-facing non-live demo warnings).
  2. **Claim Verification Rigour**:
     - *Entity Co-Occurrence*: Naive token matching allowed coincidence number matching between unrelated subjects. Added entity token co-occurrence verification so numbers must match the surrounding subject keywords.
     - *Outdated Sources*: Added check flagging sources older than 365 days; claims backed by outdated sources drop to `PARTIALLY_VERIFIED`.
     - *Opinions & Estimates*: Classified `ClaimType.OPINION` and `ClaimType.ESTIMATE` and capped them at `PARTIALLY_VERIFIED` (opinions/forecasts cannot be certified as established historical facts).
     - *Conflicting Sources*: Detected differing numbers for the same entity across sources and marked them `CONFLICTING`.
     - *Syndicated Wire Deduplication*: Deduplicated syndicated wire reports sharing the first 20 tokens of content snippet.
     - *Mock Claim Isolation*: Mock claims are marked `is_mock=True` with `[DEMO FIXTURE]` prefix and cannot establish real-world facts.
  3. **Live Research Provider Resilience (GoogleNewsRSS)**:
     - Added URL scheme validation (`is_valid_url`) rejecting non-http/https URLs (`javascript:`, `file:`, `data:`).
     - Added HTML entity decoding (`html.unescape`) and control character stripping (`[\x00-\x1f\x7f-\x9f]`).
     - Hardened network error handling: `TimeoutError`, `urllib.error.URLError`, and `ET.ParseError` return empty lists gracefully without crashing.
     - Tagged source evidence level as `rss_snippet`, explicitly distinguishing snippet-level evidence from full article verification.
  4. **Optional Provider Status Clarification**:
     - Verified that `TavilySearchProvider` and `YouTubeDataAPI` do NOT exist in the codebase. Documented them as planned future integrations evaluated for feasibility, not implemented features.
  5. **SQLite Schema Migration v8 (`src/aarohi/database.py`)**:
     - Bumped `SCHEMA_VERSION = 8` with additive migrations for `is_mock` on `wcx_topics`, `wcx_sources`, `wcx_claims`, `wcx_scripts`, and `evidence_level` on `wcx_sources`.
     - Performed safe SQLite table rebuild for `wcx_scripts` to expand the `status` CHECK constraint to include `demo_approved` while preserving all existing rows.
     - Backfilled existing development mock records to ensure consistent `is_mock=1` state.
- **Verification and Testing**:
  - Added `tests/test_wealthcodex_audit.py` with 15 comprehensive audit tests covering mock safety, claim verification edge cases, RSS error resilience, and quarantine triggers.
  - Executed live Google News RSS smoke test: successfully fetched 2 live articles with `data_mode="live_research"`, `is_mock=False`.
  - Full test suite: **289 passed, 1 skipped, 1 warning in 24.91s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
  - Python compilation clean on 100% of `.py` files in `src/` and `tests/`.
  - Ruff linter clean (`All checks passed!`).
  - `git diff --check` clean. Zero uncommitted commits created; existing uncommitted work and untracked files preserved.

## 2026-11-24 — Step 02.2: Final Evidence-Quality Gate Implemented and Verified

- Implemented focused evidence-quality hardening for the WealthCodeX editorial pipeline:
  1. **Separation of Discovery from Verification**:
     - Formalised `EvidenceLevel` enum in `src/aarohi/skills/wealthcodex/models.py`: `MOCK_FIXTURE`, `RSS_SNIPPET`, `ARTICLE`, `PRIMARY_SOURCE`.
     - Strictly enforced in `ClaimVerificationEngine` (`src/aarohi/skills/wealthcodex/verification.py`): claims backed solely by `RSS_SNIPPET` cannot achieve `VERIFIED` status (capped at `PARTIALLY_VERIFIED` with `[RSS SNIPPET ONLY]` evidence annotation). Only `ARTICLE` or `PRIMARY_SOURCE` evidence levels can establish `VERIFIED` facts.
     - RSS feeds are designated strictly for topic discovery; production script approval requires underlying article or primary source inspection.
  2. **Safe Article Retrieval & Honest Access Boundaries (`src/aarohi/skills/wealthcodex/article_retriever.py`)**:
     - Implemented `ArticleContentRetriever` protocol, `ArticleRetrievalResult`, and `SafeArticleRetriever`.
     - Safe HTTP handling: non-bypassing policy, 10s timeout, 512KB payload limit, user-agent identification, scheme and loopback host filtering (`localhost`, `127.0.0.1`, `0.0.0.0`, `::1`).
     - Honest paywall and subscription gate detection: identifies paywall patterns across response content and HTTP status codes (401, 403, 429, 451) without scraping bypasses or credential circumvention.
     - Primary source detection: automatically classifies regulatory, governmental, research, and corporate investor relations domains (SEC EDGAR, arXiv, NIH PubMed, WHO, Nature, Science, GitHub Releases, etc.) as `PRIMARY_SOURCE`.
     - Standard-library HTML parser (`_HTMLArticleTextExtractor`) safely extracts clean article text, stripping non-content tags (`script`, `style`, `nav`, `footer`, etc.).
     - Added `MockArticleRetriever` for deterministic offline testing.
  3. **Category-Calibrated Freshness Decay (`src/aarohi/skills/wealthcodex/freshness.py`)**:
     - Dynamic age calculation supporting RFC 2822 and ISO 8601 publication timestamps.
     - Missing or malformed publication dates are marked unknown and assign `0.0` freshness score (never fabricated).
     - Category-calibrated exponential decay:
       - AI/Emerging Tech: rapid 7-day half-life.
       - Gaming Industry: 14-day half-life.
       - Business & Finance: 21-day half-life.
     - A 14-day-old article is accurately evaluated (~0.40 score for AI/Tech), rejecting false "breaking/fresh" ratings.
  4. **Production Evidence Quality Gate (`src/aarohi/skills/wealthcodex/quality_gates.py`)**:
     - Added Check 10 `evidence_quality` to `ScriptQualityGate`.
     - Automatically quarantines live scripts if:
       - Backed solely by RSS snippet evidence.
       - Containing zero verified factual claims.
       - Backed by paywalled or blocked articles whose content could not be retrieved.
       - Containing ungrounded or conflicting claims.
     - Authoritative primary sources: explicitly allows 1 authoritative primary source to satisfy production approval without imposing arbitrary source-count quotas.
     - Mock scripts remain restricted to `ScriptStatus.DEMO_APPROVED` with `can_produce_media=False`.
  5. **Service Integration (`src/aarohi/skills/wealthcodex/service.py`)**:
     - Integrated `article_retriever` into `WealthCodeXService.__init__`, `research_topic`, and `run_daily_pipeline`.
     - During topic research, discovery sources with URLs are automatically retrieved and inspected. Successful article retrieval upgrades source evidence level from `rss_snippet` to `article` or `primary_source` and replaces snippets with actual body text; paywalled or failed retrievals preserve honesty with descriptive error annotations.
  6. **Testing and Verification**:
     - Added `tests/test_evidence_quality.py` with 12 deterministic unit and integration tests covering all evidence-quality requirements:
       - RSS snippet capping at `PARTIALLY_VERIFIED`.
       - Article/primary source qualification for `VERIFIED`.
       - Quarantine of scripts backed solely by RSS snippets or paywalled articles.
       - Approval of single-primary-source scripts.
       - Dynamic freshness scoring across known/unknown dates and decay windows.
       - Honest paywall handling and loopback URL rejection.
       - End-to-end service integration with mock and live research flows.
     - Full test suite: **301 passed, 1 skipped, 1 warning in 26.02s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
     - Python compilation clean on 100% of `.py` files in `src/` and `tests/`.
     - Ruff linter clean (`All checks passed!`).
     - `git diff --check` clean.
     - Git working tree safe: zero uncommitted commits created, all existing files and untracked artifacts preserved.

## 2026-11-24 — Step 02.3: Evidence Integrity Hardening Implemented and Verified

- Implemented comprehensive evidence-integrity, SSRF defense, and primary-source recognition hardening:
  1. **Eliminated Circular Self-Verification (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Added `origin_source_id` tracking to `FactualClaim` model and SQLite schema v9 (`ALTER TABLE wcx_claims ADD COLUMN origin_source_id TEXT`).
     - In `extract_claims()`, claims extracted from a source sentence carry `origin_source_id = source.id`, while topic-level assertions carry `origin_source_id = None`.
     - In `verify_claim()`, a live source sentence copied from source A cannot corroborate itself: matching only against source A returns `VerificationStatus.PARTIALLY_VERIFIED` with `[SELF-EXTRACTED]` annotation.
     - Multi-source independent corroboration is enforced: at least one independent, non-origin source (`source.id != origin_source_id`) agreeing on entities and metrics is required to verify extracted claims.
     - Synthetic mock fixtures remain isolated and certified as `[DEMO FIXTURE]` with `is_mock=True` (strictly non-production eligible).
  2. **Contradictory Meaning & Negation Detection (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Implemented `find_supporting_passage()` which inspects individual sentences rather than coarse word-bags.
     - Rejects claims where the matching source passage contains contradictory negation qualifiers (`not`, `never`, `denied`, `false`, `untrue`, `failed`, `refuted`, `rejected`, `disputed`, `debunked`, `unfounded`, `contrary`).
     - Detects opposing directional trends (e.g. claim asserts increase/profit while source passage asserts drop/loss, or vice versa).
     - Conflicting numbers across sources or contradictory passages mark the claim as `VerificationStatus.CONFLICTING`.
  3. **Exact Primary-Source Domain Recognition (`src/aarohi/skills/wealthcodex/article_retriever.py`)**:
     - Replaced naive substring matching with strict parsed hostname and subdomain validation.
     - Prevents deceptive domain spoofing (e.g. `sec.gov.attacker.com`, `fake-sec.gov.example.com`, `arxiv.org.phishing.io` are strictly rejected).
     - Authoritative domains limited to official public administration (`.gov`, `.gov.in`, `.gov.uk`, `.mil`), international treaty organizations (`who.int`, `un.org`), central banking (`rbi.org.in`), preprint archives (`arxiv.org`), and documented national stock exchanges (`bseindia.com`, `nseindia.com`).
  4. **SSRF Hardening & Revalidated Redirects (`src/aarohi/skills/wealthcodex/article_retriever.py`)**:
     - Added `is_safe_ip()` verifying destination IPs are public and routable, rejecting IPv4 loopback (`127.0.0.0/8`), private subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), cloud metadata/link-local (`169.254.0.0/16`), multicast, reserved, and IPv6 loopback (`::1`), unique-local (`fc00::/7`), link-local (`fe80::/10`), and IPv4-mapped IPv6.
     - Added `validate_url_and_destination()` resolving hostnames via DNS and checking all resolved IP addresses before dispatch.
     - Implemented `SSRFSafeRedirectHandler` intercepting HTTP 301/302/303/307/308 redirects and re-validating every redirect target against SSRF before following.
  5. **Substantive Article Content Eligibility Filtering (`src/aarohi/skills/wealthcodex/article_retriever.py`)**:
     - Implemented `evaluate_content()` enforcing a 300-character substantive threshold and a minimum of 3 complete sentences.
     - Rejects generic error pages (404/403/500/not found), login/paywall walls, and navigation directories.
     - Content returned from authoritative domains must pass substantive checks to receive `PRIMARY_SOURCE` status; failed content retains `RSS_SNIPPET` evidence level and blocks production approval.
  6. **Production Quality Gate Hardening (`src/aarohi/skills/wealthcodex/quality_gates.py`)**:
     - Tightened numerical grounding in Check 5: script numbers must map strictly to `VERIFIED` claims (cannot be satisfied by `PARTIALLY_VERIFIED`).
     - Check 10 enforces `has_independent_or_primary_verified`: scripts backed solely by self-extracted single-source claims are quarantined.
     - Strict isolation preserved: mock-derived content is restricted to `ScriptStatus.DEMO_APPROVED` (`can_produce_media=False`).
  7. **Testing & Database Diagnostics**:
     - Added `tests/test_evidence_integrity.py` with 12 deterministic unit and integration tests.
     - Bumped database `SCHEMA_VERSION = 9` with migration `_MIGRATION_9`.
     - Full test suite: **313 passed, 1 skipped, 1 warning in 27.56s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
     - Ruff linter clean (`All checks passed!`).
     - Python compilation clean on 100% of `.py` files in `src/` and `tests/`.
     - SQLite integrity: ok, foreign_key_errors: 0, schema_version: 9.
     - `git diff --check` clean. Zero commits created; uncommitted working tree preserved.


## 2026-11-24 — Step 02.4: Final Research Integrity Acceptance Implemented and Verified

- Implemented and verified all research integrity acceptance requirements:
  1. **Headline-Origin Tracking & Circular Self-Verification Elimination (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - In `ClaimVerificationEngine.extract_claims()`:
       - Matches topic headline against discovery source URLs (`topic.source_url == source.url`) and source titles.
       - Sets `origin_source_id = source.id` for the originating source.
       - If provenance cannot be determined from known sources, tags `origin_source_id = f"discovery_provenance_untracked_{topic.id}"`.
     - In `verify_claim()`:
       - The source that supplied the headline cannot independently corroborate it: returns `VerificationStatus.PARTIALLY_VERIFIED` with `[SELF-EXTRACTED]`.
       - If provenance is untracked, independence cannot be assumed from a single regular source: requires either an authoritative `PRIMARY_SOURCE` or $\ge 2$ independent sources to achieve `VERIFIED`; single regular source returns `PARTIALLY_VERIFIED` with `[UNVERIFIED PROVENANCE]`.
  2. **Socket-Level Pinned IP Transport & DNS Rebinding / TOCTOU Closure (`src/aarohi/skills/wealthcodex/article_retriever.py`)**:
     - Implemented `PinnedIPConnectionManager` and `PinnedFetchResponse`.
     - Pre-connection DNS resolution and SSRF validation against loopback, private, link-local, multicast, and IPv6 restricted ranges via `is_safe_ip()`.
     - Pinned TCP connection: `socket.create_connection((pinned_ip, port), timeout=timeout)` establishes the connection directly to the pre-validated IP numeric string, completely eliminating TOCTOU / secondary DNS rebinding lookups at the transport layer.
     - TLS SNI and Certificate Validation preservation: wraps the socket with `ssl_context.wrap_socket(sock, server_hostname=hostname_lower)` using `certifi.where()`, ensuring TLS SNI extension and server certificate validation match the original virtual hostname.
     - HTTP Host header preservation: sends original virtual host (`Host: hostname`).
     - Proxy decoupling: direct socket connection bypasses proxy environment variables (`HTTP_PROXY`, `HTTPS_PROXY`).
     - Re-validates and re-pins every HTTP redirect (301, 302, 303, 307, 308): re-checks redirect destination against SSRF, resolves new DNS, and pins connection to new public IP.
     - Integrated into `SafeArticleRetriever.retrieve()` while maintaining support for test mocks on `urllib.request.urlopen`.
  3. **Script-Wide Factual Grounding & Schema Migration v10 (`models.py`, `database.py`, `script_generator.py`, `service.py`, `verification.py`, `quality_gates.py`)**:
     - Added `claim_mappings: tuple[str, ...] = ()` to `HinglishScript` model.
     - Bumped database `SCHEMA_VERSION = 10` in `src/aarohi/database.py` with migration `_MIGRATION_10` (`ALTER TABLE wcx_scripts ADD COLUMN claim_mappings_json TEXT NOT NULL DEFAULT '[]'`).
     - Updated `MockScriptGenerationProvider` and `OllamaScriptGenerationProvider` in `src/aarohi/skills/wealthcodex/script_generator.py` to bind verified claim IDs into `claim_mappings`.
     - Updated `WealthCodeXService` to persist `claim_mappings_json` and deserialize `claim_mappings`.
     - Updated `validate_script_against_claims()` in `ClaimVerificationEngine` and `ScriptQualityGate`:
       - Checks that live scripts map to verified claims.
       - Confirms every mapped claim ID exists and is strictly `VerificationStatus.VERIFIED`.
       - Confirms all numbers in the script narration are grounded in mapped verified claims.
       - Checks that conflicting, partially verified, or unverified claims are not asserted as facts or mapped.
       - Automatically quarantines unmapped assertions or ungrounded statistics.
  4. **Separation of Domain Trust from Factual Truth (`article_retriever.py`, `verification.py`, `quality_gates.py`)**:
     - Retained exact hostname and subdomain recognition.
     - Documented explicit domain rationale in `SafeArticleRetriever` for `.gov`, `.gov.in`, `.gov.uk`, `.mil`, `who.int`, `un.org`, `rbi.org.in`, `arxiv.org`, `bseindia.com`, and `nseindia.com`.
     - `PRIMARY_SOURCE` is an evidence tier, not automatic truth: authoritative domains containing irrelevant content yield `UNVERIFIED`; authoritative domains containing contradictory content yield `CONFLICTING`.
     - Authoritative primary sources can verify announcements originating directly from them without requiring arbitrary multi-source quotas.
  5. **Deterministic Acceptance Test Suite (`tests/test_research_integrity_acceptance.py`)**:
     - Added 11 acceptance tests covering headline origin tracking, self-verification prevention, untracked provenance rules, socket-level pinned IP connections, DNS rebinding prevention, redirect SSRF re-validation, TLS SNI preservation, script-wide claim mapping enforcement, unmapped assertion quarantine, and primary domain relevance/contradiction handling.
  6. **Verification & Quality Checks**:
     - Full test suite: **324 passed, 1 skipped, 1 warning in 20.20s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
     - Ruff linter: **All checks passed!**
     - Python compilation: **Clean across 100% of files in `src/` and `tests/`**.
     - SQLite diagnostics: **Schema version 10, integrity 'ok', foreign_key_errors: []**.
     - `git diff --check`: **Clean** (no whitespace errors). Zero git commits or pushes executed.


## 2026-11-24 — Step 02.5: Cumulative Research Integrity & Assertion-Level Grounding Implemented and Verified

- Implemented comprehensive assertion-level grounding, eliminated blanket claim mapping, and regression-protected all Step 02.4 research integrity controls:
  1. **Eliminated Blanket Claim Mapping & Established Structured Assertion Provenance (`src/aarohi/skills/wealthcodex/models.py`)**:
     - Added `AssertionType` enum: `FACTUAL`, `OPINION`, `ANALYSIS`, `SPECULATION`, `PRESENTATION`.
     - Added `AssertionReviewStatus` enum: `APPROVED`, `NEEDS_REVIEW`, `QUARANTINED`.
     - Added `VerificationStatus.HUMAN_REVIEW_REQUIRED` for claims/assertions that cannot be certified deterministically.
     - Defined `ScriptAssertion` frozen dataclass: `id`, `script_id`, `section`, `assertion_text`, `assertion_type`, `claim_ids`, `source_ids`, `evidence_passages`, `verification_status`, `review_status`, `unsupported_reasons`.
     - Updated `HinglishScript` model to carry `assertions: tuple[ScriptAssertion, ...] = ()`.
  2. **Database Migration v11 (`src/aarohi/database.py`)**:
     - Bumped `SCHEMA_VERSION = 11`.
     - Added `_MIGRATION_11`: `ALTER TABLE wcx_scripts ADD COLUMN assertions_json TEXT NOT NULL DEFAULT '[]'` and created table `wcx_script_assertions` with foreign key referencing `wcx_scripts(id)` and composite indexes on `script_id` and `(verification_status, review_status)`.
     - Updated `storage/aarohi.db` to schema version 11; verified SQLite integrity 'ok', 0 foreign-key errors.
  3. **Conservative Assertion-Level Verification Engine (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Implemented `validate_assertion_grounding(script, verified_claims)`:
       - `FACTUAL`: Requires explicit non-empty `claim_ids` referencing existing `VERIFIED` claims; numbers and semantic assertions must be substantiated by evidence passages; opposite directional trends or contradictory negation qualifiers trigger `CONFLICTING` and quarantine.
       - `OPINION` & `ANALYSIS`: Commentary allowed without claim mappings, but strictly prohibited from introducing unverified numbers or factual premises; embedded numbers must be grounded in verified claims.
       - `SPECULATION`: Must be explicitly labelled with speculative language (`anumaan`, `speculation`, `ho sakta hai`, `possibly`, `potential`, etc.); unlabelled speculation is rejected.
       - `PRESENTATION`: Allowed for hooks/CTAs provided no ungrounded numbers or metrics are stated.
       - Unsupported assertions receive `HUMAN_REVIEW_REQUIRED` and trigger script quarantine.
     - Implemented `validate_script_against_claims(script, verified_claims)`:
       - Eliminates automatic all-claims blanket mapping: any claim ID in `claim_mappings` not associated with a specific assertion triggers violation.
       - Rejects legacy scripts lacking assertion-level provenance (`assertions=()`) from production approval.
       - Quarantines scripts with unmapped factual assertions or conflicting claims.
  4. **Conservative Script Generation (`src/aarohi/skills/wealthcodex/script_generator.py`)**:
     - Updated `MockScriptGenerationProvider` and `OllamaScriptGenerationProvider` to construct structured `ScriptAssertion` instances for all sections (`hook`, `setup`, `core_insight`, `takeaway`, `call_to_action`).
     - Derived `claim_mappings` strictly from assertion claim IDs (`tuple(sorted({cid for a in assertions for cid in a.claim_ids if cid}))`).
     - If verified material is insufficient to ground a 45–60s script without fabricating facts, the generator refuses fabrication and quarantines the draft (`ScriptStatus.QUARANTINED`).
  5. **WealthCodeX Service Persistence (`src/aarohi/skills/wealthcodex/service.py`)**:
     - In `generate_script()`, persists `assertions_json` on `wcx_scripts` and writes individual assertion records to `wcx_script_assertions`.
     - In `list_scripts()` and `get_script_by_topic()`, deserializes `assertions_json` to instantiate `ScriptAssertion` objects.
     - Added `get_assertions_for_script(script_id)` querying `wcx_script_assertions`.
  6. **Quality Gate Assertion Enforcement (`src/aarohi/skills/wealthcodex/quality_gates.py`)**:
     - Check 5 (`unsupported_claims`) and Check 10 (`evidence_quality`) enforce assertion-level grounding and quarantine scripts without assertion provenance.
     - Mock scripts remain strictly isolated as `DEMO_APPROVED` with `can_produce_media=False`.
  7. **Mandatory 20-Test Adversarial Matrix (`tests/test_assertion_grounding.py`)**:
     - Implemented all 20 deterministic adversarial tests:
       1. Circular self-verification rejection.
       2. Untracked headline provenance handling.
       3. Primary source self-support with actual evidence.
       4. Primary source domain irrelevance.
       5. Primary source contradiction.
       6. DNS rebinding transport defense (pinned IP socket connection).
       7. Redirect SSRF defense.
       8. Transport-proxy decoupling safety.
       9. Blanket claim mapping rejection.
       10. Unmapped factual assertion rejection.
       11. Non-existent claim mapping rejection.
       12. Non-verified claim mapping rejection.
       13. Unsupported number in factual assertion.
       14. Contradictory factual assertion.
       15. Opinion assertion with unverified factual premise.
       16. Unlabelled speculation rejection.
       17. Labelled speculation accepted.
       18. Insufficient verified material quarantine.
       19. Historical script rejection (assertions=()).
       20. End-to-end grounded script approval and DB assertion persistence.
  8. **Verification & Quality Checks**:
     - Full test suite: **344 passed, 1 skipped, 1 warning in 21.07s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
     - Ruff linter: **All checks passed!**
     - Python compilation: **Clean across 100% of files in `src/` and `tests/`**.
     - SQLite diagnostics: **Schema version 11, integrity 'ok', foreign_key_errors: []**.
     - `git diff --check`: **Clean** (no whitespace errors). Zero git commits or pushes executed.

## 2026-11-25 — STEP 02.6: Assertion Grounding Security Fixes & Premise Detection
- **Objective**: Fix production-approval bypasses where ungrounded factual statements were hidden behind `OPINION`, `ANALYSIS`, or `PRESENTATION` labels, eliminate single-keyword and coincidental number validation flaws, ensure generator draft hygiene, and guarantee validated assertion review decisions are persisted to SQLite.
- **Key Changes Implemented**:
  1. **Meaning-Based Factual Premise Detection Across All Assertion Types (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Added `FACTUAL_ACTION_TERMS` (frozenset of transaction and event predicates: `acquire`, `bought`, `sold`, `launched`, `shutdown`, `partnered`, `invested`, `sued`, `fined`, `resigned`, `announced`, `recalled`, `bankrupt`, `allocated`, `approved`, etc.) and `GENERIC_FILLER_WORDS`.
     - Added `has_factual_premise(text: str) -> bool`: classifies assertions by meaning rather than assigned label. Detects real-world events, entity actions, transactions, and metrics.
     - Enforced that `OPINION`, `ANALYSIS`, `PRESENTATION`, and `SPECULATION` assertions containing factual premises must explicitly ground those premises against verified claims. Unsupported premises trigger `HUMAN_REVIEW_REQUIRED` and quarantine.
     - Pure opinions without factual premises (e.g. strategic commentary) remain valid and distinct from ungrounded factual assertions.
  2. **Evidence Semantic Correspondence & Substantive Overlap (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Enforced substantive word overlap ($\ge 2$ substantive words, excluding stopwords and generic filler words) between assertions and mapped claims.
     - Prohibited single-keyword matches: sharing only 1 word (e.g. `government` or `market`) is explicitly flagged (`only 1 shared keyword`) and quarantined.
     - Prohibited coincidental number matching: assertions with matching numbers but unrelated meaning (< 2 substantive shared words) are explicitly flagged (`matching numbers but incorrect meaning`) and quarantined.
     - Validated attached `evidence_passages` against assertion text; unrelated passages trigger `HUMAN_REVIEW_REQUIRED` and quarantine.
     - Added `_normalize_tokens()` for plural/singular alignment (`gpu` vs `gpus`, `model` vs `models`).
  3. **Quality Gate Summary & Backward-Compatible Pipeline (`src/aarohi/skills/wealthcodex/quality_gates.py`)**:
     - Created `QualityGateSummary(tuple)` subclassing 3-tuple `(status, results, quarantine_reasons)` while exposing `.validated_assertions`.
     - Ensures all existing unpacking callers (`status, results, reasons = run_all_checks(...)`) continue working without breaking changes, while enabling access to validated assertion decisions.
  4. **Generator Draft Hygiene & Pre-Approval Removal (`src/aarohi/skills/wealthcodex/script_generator.py`)**:
     - Removed fabricated micro-transaction claims from `MockScriptGenerationProvider`'s `core_insight`; replaced with grounded strategic analysis.
     - Updated generators (`MockScriptGenerationProvider` and `OllamaScriptGenerationProvider`) to always output draft assertions with `review_status=AssertionReviewStatus.NEEDS_REVIEW` and `verification_status=VerificationStatus.UNVERIFIED`. Generators can no longer pre-approve assertions.
  5. **Validated Assertion Persistence (`src/aarohi/skills/wealthcodex/service.py`)**:
     - In `generate_script()`, replaced draft assertion pass-through with `gate_summary.validated_assertions`.
     - Both `wcx_scripts.assertions_json` and `wcx_script_assertions` rows now persist exact validated statuses (`APPROVED` or `QUARANTINED`), true verification statuses, and unsupported reasons.
  6. **12 Mandatory Step 02.6 Adversarial Regression Tests (`tests/test_assertion_grounding.py`)**:
     - Added tests 21 through 32:
       21. `test_unsupported_factual_statement_classified_as_opinion`
       22. `test_unsupported_factual_statement_classified_as_analysis`
       23. `test_unsupported_factual_statement_hidden_in_presentation`
       24. `test_unsupported_factual_hook`
       25. `test_unsupported_factual_cta`
       26. `test_one_shared_keyword_incorrectly_treated_as_evidence`
       27. `test_correct_number_but_incorrect_meaning`
       28. `test_verified_claim_mapped_to_unrelated_assertion`
       29. `test_assertion_evidence_passage_does_not_support_assertion`
       30. `test_generator_attempting_to_attach_unrelated_verified_claims`
       31. `test_unvalidated_draft_assertion_persisted_with_validated_status`
       32. `test_valid_opinion_clearly_distinguished_from_unsupported_factual_premise`
  7. **Verification & Quality Checks**:
     - Full test suite: **356 passed, 1 skipped, 1 warning in 20.95s** on Python 3.12 (`C:\Users\himan\miniconda3\envs\ml\python.exe`).
     - Ruff linter: **All checks passed!** (0 errors, 0 warnings).
     - Python compilation: **Clean across 100% of files in `src/` and `tests/`**.
     - SQLite diagnostics: **Schema version 11, integrity 'ok', foreign_key_errors: 0**.
     - `git diff --check`: **Clean** (no whitespace errors). Zero git commits or pushes executed.

## 2026-11-25 — STEP 02.6.1: Close Remaining Assertion Verification Bypasses
- **Objective**: Close the remaining assertion verification, evidence-passage traceability, persistence fallback, and generator hygiene bypasses found during independent STEP 02.6 review.
- **Key Changes Implemented**:
  1. **Mandatory Mapping for All Factual Premises (`src/aarohi/skills/wealthcodex/verification.py`)**:
     - Eliminated `all_verified_numbers` fallback in `validate_assertion_grounding()` so a number matching an unrelated verified claim can never excuse missing assertion claim mapping.
     - Enforced `(ast.assertion_type == AssertionType.FACTUAL) or cls.has_factual_premise(ast.assertion_text)` uniformly across `FACTUAL`, `OPINION`, `ANALYSIS`, `PRESENTATION`, and `SPECULATION` assertions: any unmapped factual premise is quarantined (`HUMAN_REVIEW_REQUIRED` / `QUARANTINED`), regardless of whether numbers are present.
     - Removed `45%` and `60%` from benign number exclusions so percentage claims cannot evade checks.
     - Expanded `FACTUAL_ACTION_TERMS` and `FACTUAL_PREMISE_PHRASES` for transaction, regulatory, pricing, breach, and corporate-action predicates.
  2. **Strict Evidence Passage Validation & Claim/Source Traceability (`src/aarohi/skills/wealthcodex/verification.py`, `src/aarohi/skills/wealthcodex/quality_gates.py`)**:
     - Required non-empty `evidence_passages` on every `FACTUAL` assertion and rejected blank/whitespace passages on any assertion type.
     - Replaced alphanumeric `[a-z0-9]{3,}` extraction with `ALPHA_WORD_PATTERN` (`r"\b(?=[a-z0-9]*[a-z])[a-z0-9]{3,}\b"`) and excluded `NUMERIC_MAGNITUDE_WORDS` (`billion`, `million`, `percent`, `units`, etc.) so pure numbers or bare currency magnitudes cannot masquerade as words.
     - Rejected evidence passages sharing only 0–1 substantive words, only generic words, or only matching numbers.
     - Enforced verbatim excerpt traceability (`_passage_traces_to_text` + `_strip_evidence_prefix`) tying every attached evidence passage back to its mapped `FactualClaim` and, when `sources` are provided in `ScriptQualityGate.run_all_checks(..., sources=sources)`, to the mapped `ResearchSource` (`claim.source_id` and `ast.source_ids`).
  3. **Unsafe Persistence Fallback Removal (`src/aarohi/skills/wealthcodex/service.py`)**:
     - Removed fallback to `draft.assertions` in `WealthCodeXService.generate_script()`.
     - Added strict check requiring validated assertions to match `draft.assertions` count and `draft.id`, forcing `ScriptStatus.QUARANTINED`, recording a `validated_assertion_presence` failure check, and refusing to persist unvalidated draft assertions into `wcx_scripts.assertions_json` or `wcx_script_assertions`.
     - Updated `ScriptQualityGate.run_all_checks` to honor `script.status == ScriptStatus.QUARANTINED` with pre-existing `quarantine_reasons` so quarantined drafts cannot become `DEMO_APPROVED`.
  4. **Generator Hygiene (`src/aarohi/skills/wealthcodex/script_generator.py`)**:
     - Removed generic unsupported template claims (`market dynamic`, `financial landscape tezi se shift`, `ecosystem development`, `Market analysts aur digital creators...`) and unverified `topic.title` leakage from `MockScriptGenerationProvider`.
     - Added shared `_build_draft_assertion()` used by both `MockScriptGenerationProvider` and `OllamaScriptGenerationProvider` so factual premises are never downgraded to `ANALYSIS` without claim mapping, drafts remain `NEEDS_REVIEW` / `UNVERIFIED`, and `OllamaScriptGenerationProvider` immediately returns a quarantined script when no verified claims exist.
  5. **Test Fixture Alignment & 9 New Adversarial Tests (`tests/test_assertion_grounding.py`, `tests/test_evidence_quality.py`, `tests/test_research_integrity_acceptance.py`)**:
     - Aligned four older Step 02.2/02.4/02.5 positive test fixtures (`test_primary_source_alone_is_sufficient_for_production_approval`, `test_script_with_complete_verified_claim_mapping_passes`, and Tests 20 & 31) so their mock `FactualClaim` objects link `source_id` to their already-present `ResearchSource` and use full source evidence sentences rather than bare `$1.2 billion` / `10000 GPUs` tokens.
     - Added Tests 33–41 in `tests/test_assertion_grounding.py`:
       33. `test_unmapped_factual_assertion_with_number_from_unrelated_verified_claim`
       34. `test_unmapped_factual_assertion_with_no_number`
       35. `test_evidence_passage_sharing_only_one_generic_word`
       36. `test_evidence_passage_sharing_only_a_number`
       37. `test_empty_evidence_passage_on_factual_assertion`
       38. `test_evidence_passage_unrelated_to_mapped_source`
       39. `test_empty_validation_result_must_not_persist_draft_assertions`
       40. `test_missing_validated_assertion_records_quarantines_production_output`
       41. `test_mock_generator_no_generic_unsupported_industry_claims`
  6. **Verification & Known Limitations**:
     - `python -m pytest tests/test_assertion_grounding.py -v`: **41 passed in 1.03s**.
     - `python -m pytest -q`: **365 passed, 1 skipped, 1 warning in 22.01s** (`StarletteDeprecationWarning` from `fastapi.testclient`).
     - `python -m ruff check .`: **All checks passed!**
     - `python -m compileall -q src tests`: **Clean (exit code 0)**.
     - SQLite `check_database('storage/aarohi.db')`: **healthy=True, integrity='ok', schema_version=11, foreign_key_errors=[]**; existing rows preserved (`tasks=4, wcx_topics=8, wcx_sources=4, wcx_claims=7, wcx_scripts=2, wcx_script_assertions=0`).
     - **Limitations**: Deterministic predicate lexicons, regex number/entity matching, and substring passage containment are fail-closed structural and lexical correspondence filters; they do **not** solve full natural-language semantic entailment or subtle paraphrased misstatements, which is why unresolvable or uncertain items escalate to `HUMAN_REVIEW_REQUIRED` and quarantine. Phase 3 media generation and social publishing remain unstarted.


## 2026-11-25 — STEP 02.6.2: Fail-Closed Source Independence and Provenance

### Objective
Close the remaining evidence-independence trust issue in `quality_gates.py` where
`origin_source_id is None` was incorrectly treated as proof of independent corroboration.

### Root Cause Fixed
In `run_all_checks()` check #10 (`evidence_quality`), the prior logic:
```python
c.origin_source_id is None   # ← BUG: None → "independent"
or c.source_id != c.origin_source_id
```
treated unknown provenance as independent evidence. The fix replaces this with
a fail-closed helper `_is_independently_corroborated_or_primary()`.

### Modified Files

#### `src/aarohi/skills/wealthcodex/quality_gates.py`
- Extracted module-level `_is_independently_corroborated_or_primary(claim, sources) -> bool`
  with fail-closed provenance rules:
  - `origin_source_id is None` → unknown provenance → **NOT independent**
  - `source_id == origin_source_id` → same-origin evidence → **NOT independent**
  - Both IDs non-None, different, corroborating source record exists → potentially independent
  - `evidence_level == PRIMARY_SOURCE` on `claim.source_id` → qualifies independently of origin
  - Missing source records → fail closed
- Replaced inline 10-line `any(...)` expression in `has_independent_or_primary_verified`
  with a call to the new helper.

#### `src/aarohi/skills/wealthcodex/script_generator.py`
- Updated `_build_draft_assertion()` docstring to explicitly state that attaching
  `claim_ids` at draft creation does NOT imply semantic verification or approval —
  verification is determined solely by `ScriptQualityGate.run_all_checks()` at gate time.
  No logic changes needed; the function was already correct (NEEDS_REVIEW / UNVERIFIED on output).

#### `tests/test_source_independence.py` (new file — 13 tests)
- **`TestIsIndependentlyCorroboratedOrPrimary`** (6 unit tests, direct helper calls):
  1. `test_null_origin_source_id_is_not_independent` — `origin_source_id=None` → False
  2. `test_same_source_as_origin_is_not_independent` — `source_id == origin_source_id` → False
  3. `test_different_corroborating_source_qualifies` — distinct IDs, both present → True
  4. `test_primary_source_qualifies_regardless_of_origin` — `PRIMARY_SOURCE` → True regardless
  5. `test_missing_source_record_fails_closed` — `source_id` not in sources list → False
  6. `test_null_source_id_fails_closed` — `source_id=None` → False
- **`TestQualityGateSourceIndependence`** (7 integration tests through `run_all_checks()`):
  7. `test_verified_claim_with_null_origin_cannot_pass_independent_corroboration` → QUARANTINED
  8. `test_same_source_as_origin_cannot_count_as_independent` → QUARANTINED
  9. `test_different_corroborating_source_qualifies_as_independent` → independence passes
  10. `test_primary_source_claim_qualifies_without_origin_requirement` → passes
  11. `test_missing_source_record_fails_closed` → QUARANTINED
  12. `test_inconsistent_source_id_references_fail_closed` → QUARANTINED
  13. `test_unrelated_verified_claim_with_same_number_does_not_auto_verify_unmapped_assertion`
      → an unmapped FACTUAL assertion with '25%' cannot be auto-verified by an unrelated
      verified claim that coincidentally contains '25%' → QUARANTINED

### Verification Results
- `python -m pytest tests/test_source_independence.py -v`: **13 passed in 0.08s**
- `python -m pytest -q`: **378 passed, 1 skipped, 1 warning in 22.11s**
  (365 prior + 13 new; `StarletteDeprecationWarning` from `fastapi.testclient` is pre-existing)
- `python -m ruff check .`: **All checks passed!** (2 auto-fixable import issues in new test file were fixed with `--fix`)
- `python -m compileall -q src tests`: **Clean (exit code 0)**
- SQLite `check_database('storage/aarohi.db')`: **healthy=True, integrity='ok', schema_version=11, foreign_key_errors=[]**; existing rows preserved; no migration required

### Limitations
- Independence detection is structural (source ID comparison + source record lookup).
  It does **not** guard against two sources that happen to report from the same underlying
  event using different publisher IDs — that would require semantic de-duplication beyond
  the scope of these deterministic controls.
- Phase 3 media generation and social publishing remain unstarted.


## 2026-11-25 — STEP 02.6.3: Validate Both Ends of Source Provenance

### Objective
Close the remaining provenance validation gap in `_is_independently_corroborated_or_primary()` so both origin and corroborating source records are verified to exist, belong to the claim's topic, and exclude mock data.

### Modified Files

#### `src/aarohi/skills/wealthcodex/quality_gates.py`
- Hardened `_is_independently_corroborated_or_primary(claim, sources) -> bool`:
  - **Independent-corroboration path**:
    - Requires both `claim.source_id` and `claim.origin_source_id` to be present and distinct (`source_id != origin_source_id`).
    - Resolves **both** `corroborating_src = sources_by_id.get(claim.source_id)` and `origin_src = sources_by_id.get(claim.origin_source_id)` in the supplied `sources`; fails closed if either record is missing.
    - Requires **both** `corroborating_src.topic_id == claim.topic_id` and `origin_src.topic_id == claim.topic_id`.
    - Requires `not corroborating_src.is_mock`.
  - **Primary-source path**:
    - Resolves `claim.source_id` to an existing record in `sources`.
    - Requires `src.evidence_level` to be `PRIMARY_SOURCE` (`"primary_source"`), `src.topic_id == claim.topic_id`, and `not src.is_mock`.
    - Fails closed on missing or mismatched source records.

#### `tests/test_source_independence.py` (9 new tests in `TestBothEndsProvenance`, 22 tests total)
1. `test_missing_origin_source_record_fails_closed` — `origin_source_id` present but absent from `sources` → `False`
2. `test_missing_corroborating_source_record_fails_closed` — `source_id` present but absent from `sources` → `False`
3. `test_corroborating_source_topic_mismatch_fails_closed` — corroborator `topic_id != claim.topic_id` → `False`
4. `test_origin_source_topic_mismatch_fails_closed` — origin `topic_id != claim.topic_id` → `False`
5. `test_mock_primary_source_cannot_qualify` — `PRIMARY_SOURCE` with `is_mock=True` → `False`
6. `test_mock_corroborating_source_cannot_qualify` — corroborator with `is_mock=True` → `False`
7. `test_both_valid_distinct_same_topic_non_mock_sources_qualify` — both valid, distinct, same-topic, non-mock records → `True`
8. `test_primary_source_exception_requires_valid_same_topic_non_mock_record` — valid same-topic non-mock `PRIMARY_SOURCE` still qualifies → `True`
9. `test_primary_source_wrong_topic_does_not_qualify` — `PRIMARY_SOURCE` with mismatched `topic_id` → `False`

### Verification Results
- `python -m pytest tests/test_source_independence.py -v`: **22 passed in 0.09s**
- `python -m pytest -q`: **387 passed, 1 skipped, 1 warning in 22.44s** (`StarletteDeprecationWarning` from `fastapi.testclient`)
- `python -m ruff check .`: **All checks passed!**
- `python -m compileall -q src tests`: **Clean (exit code 0)**
- SQLite `check_database('storage/aarohi.db')`: **healthy=True, integrity='ok', schema_version=11, supported_schema_version=11, foreign_key_errors=[]**
- SQLite `PRAGMA foreign_key_check`: **`[]` (0 errors)**; no schema changes or DB recreation performed.

### Unresolved Limitations
- **Publisher / domain deduplication:** Distinct `source_id` and `origin_source_id` values in the database do **not** guarantee editorial independence. Different source IDs can still originate from the same publisher, wire syndication feed, domain, or editorial group. Domain/publisher-level and cross-article deduplication remain unresolved.
- Phase 3 media generation and social publishing remain unstarted.


## 2026-11-25 — STEP 02.6.4: Provenance Independence Hardening

### Objective
Close two remaining provenance-independence gaps in `src/aarohi/skills/wealthcodex/quality_gates.py`:
1. Reject mock/fixture origin sources (and mock claims) on the independent-corroboration path without weakening the primary-source qualification path.
2. Enforce conservative publisher and registrable-domain independence so distinct `source_id` records from the same publisher or domain (including subdomains, `www.`, and case variants) cannot establish independent corroboration, and missing/malformed metadata fails closed.

### Exact Files Modified
- `src/aarohi/skills/wealthcodex/quality_gates.py`
- `tests/test_source_independence.py`
- `docs/WORK_LOG.md`

### Provenance Rules Implemented
- `_is_mock_source(source)`: Treats a source as mock if `source.is_mock` is true or `source.evidence_level` is `MOCK_FIXTURE` / `"mock_fixture"`.
- `_normalize_publisher(publisher)`: Applies Unicode NFKC normalization, `.strip().casefold()`, strips leading `www.`, removes apostrophes, normalizes punctuation to spaces, collapses whitespace, drops a leading `"the "` token when followed by another token, and maps empty or uninformative placeholders (`"unknown"`, `"na"`, `"n a"`, `"none"`, `"null"`, `"anonymous"`, `"unspecified"`, `"missing"`) to `None`.
- `_extract_registrable_domain(url)`: Parses HTTP(S) URLs strictly (`urllib.parse.urlparse`), rejects invalid ports, non-HTTP(S) schemes, embedded userinfo (`user@host`), malformed/empty hosts, IDNA conversion errors, raw IPv4/IPv6 literals, single-label hosts, and bare public suffixes; handles case, trailing dot, leading `www.`, and subdomains using a conservative `_TWO_PART_PUBLIC_SUFFIXES` table (so e.g. `news.bbc.co.uk` and `www.bbc.co.uk` normalize to `bbc.co.uk`, while `bbc.co.uk` and `telegraph.co.uk` remain distinct).
- `_sources_are_independent(origin_src, corroborating_src)`: Fails closed (`False`) if either publisher or registrable domain is `None`, or if normalized publishers match, or if registrable domains match.
- `_is_independently_corroborated_or_primary(claim, sources)`:
  - Rejects `claim.is_mock` or empty `claim.topic_id`.
  - **Primary-source path (unchanged):** `claim.source_id` resolves to a `PRIMARY_SOURCE` matching `claim.topic_id` with `not _is_mock_source(src)`.
  - **Independent-corroboration path:** Requires both `claim.source_id` and `claim.origin_source_id` to exist and differ, both source records to exist in `sources`, both to match `claim.topic_id`, neither source to be mock (`_is_mock_source`), and `_sources_are_independent(origin_src, corroborating_src)`.

### Tests Added & Fixture Alignment (`tests/test_source_independence.py`)
Updated `_make_article_source()` so distinct default `source_id` values generate distinct valid publishers and domains when not overridden (preserving existing positive tests for independent sources), and added **12 new tests** (34 total in file):
- `TestPublisherAndDomainNormalization` (4 tests):
  1. `test_publisher_normalization_handles_case_punctuation_and_the`
  2. `test_missing_or_placeholder_publisher_returns_none`
  3. `test_domain_normalization_handles_case_www_ports_and_subdomains`
  4. `test_malformed_or_non_http_urls_fail_safely`
- `TestProvenanceIndependenceHardening` (8 tests):
  5. `test_mock_origin_source_is_rejected`
  6. `test_mock_fixture_evidence_level_on_origin_is_rejected`
  7. `test_same_publisher_rejected_despite_different_source_ids_and_domains`
  8. `test_same_domain_and_subdomain_rejected_despite_different_source_ids_and_publishers`
  9. `test_same_multipart_cctld_subdomains_rejected`
  10. `test_distinct_legitimate_publishers_and_domains_pass`
  11. `test_malformed_or_missing_url_or_publisher_fails_safely`
  12. `test_quality_gate_quarantines_same_domain_corroboration`

### Verification Results
- `C:\Users\himan\miniconda3\envs\ml\python.exe -m pytest tests/test_source_independence.py -v`: **34 passed in 0.10s**
- `C:\Users\himan\miniconda3\envs\ml\python.exe -m pytest -q`: **399 passed, 1 skipped, 1 warning in 21.67s** (compared against previous baseline of 387 passed, 1 skipped, 1 warning → +12 tests, 0 regressions; pre-existing `StarletteDeprecationWarning` in `fastapi.testclient`)
- `C:\Users\himan\miniconda3\envs\ml\python.exe -m ruff check .`: **All checks passed!**
- `C:\Users\himan\miniconda3\envs\ml\python.exe -m compileall -q src tests`: **Clean (exit code 0)**
- SQLite `check_database('storage/aarohi.db')`: **healthy=True, integrity='ok', schema_version=11, supported_schema_version=11, foreign_key_errors=[]**
- SQLite `PRAGMA foreign_key_check`: **`[]` (0 errors)**; no schema modifications, reset, or overwrite performed.
- CLI smoke checks: `python -m aarohi about` and `python -m aarohi health` exited 0 (`status: "healthy"`, `integrity: "ok"`, `execution_enabled: false`, `autonomous_execution_enabled: false`).
- Git: no commit, push, reset, or clean performed.

### Remaining Limitations
- **Cross-publisher syndication & wire-copied reporting:** Different publisher names and different registrable domains do **not** guarantee editorial independence. Two distinct news outlets republishing the same wire report (e.g., PTI/Reuters/AP syndication) or rewriting the same upstream press release without shared domain/publisher metadata will still pass structural publisher/domain checks. Detecting cross-publisher syndication or corporate media-group ownership remains unresolved.
- **Public suffix coverage:** Domain normalization uses an explicit `_TWO_PART_PUBLIC_SUFFIXES` set rather than an external Public Suffix List dependency; uncommon multi-level registries outside that list collapse to their trailing two labels.
- Phase 3 media generation, avatar/voice rendering, and social publishing remain unstarted.
# 2026-12-07 — STEP 03.03-E: Independent TTS Research Verification

### Objective
Independently check the material claims in `docs/VOICE_PROVIDER_RESEARCH.md` against official provider documentation, pricing, terms, model cards, and repositories. This was a documentation-only task.

### Files Updated
- `docs/VOICE_PROVIDER_RESEARCH.md` — replaced the unsourced comparison narrative with a date-stamped, claim-by-claim audit, official source links, corrections, and explicit unknowns.
- `docs/WORK_LOG.md` — this scoped entry.

### Findings Recorded
- Confirmed Gemini TTS model IDs, Interactions API, `v1beta` Voice Design endpoint, SDK floor, pricing schedule, stateful voice quota/TTL, and paid/unpaid data-use distinction. Marked TTL renewal/reset trigger and prompted preview being free as unverified.
- Corrected Sarvam code-mixing to the documented mixed-script guidance and confirmed ₹100 verified-user credits carry production rights for output while consumed, subject to provider terms.
- Rechecked ElevenLabs model/language/pricing/licence and Cartesia pricing, paid-plan commercial rights, and vendor Hinglish claims. Marked natural all-Roman Hinglish quality as audition-only.
- Confirmed AI4Bharat Apache-2.0 declaration and 0.9B size; removed unsupported VRAM estimate. Colab free GPU availability is not guaranteed.
- Confirmed Chatterbox retirement notice, MIT labels, Hindi checkpoint, and watermark statement; narrowed any commercial-clearance claim because complete artifact/data provenance was not established.
- Added provider-specific training/retention findings: Sarvam workspace retention and training controls, Cartesia improvement opt-out and US-only intended-user caveat, Google paid/unpaid logging distinction, and ElevenLabs training/retention statements.
- Recorded official source URLs, verification date (2026-12-07), and unresolved items in the research report.

### Scope and Verification
- No audio generated, package installed, production API called, provider integrated, profile/avatar edited, commit or push performed.
- `profile.json` and identity assets were not modified.
- Documentation diff and Git status reviewed after the update; no software tests were applicable to this documentation-only change.

### Remaining Gate
At the time of the 2026-12-07 audit, Roman-only Hinglish quality, stable speaker identity across delivery modes, exact provider/account data retention settings, USD tax/FX checkout, and open-model runtime memory remained unverified. No voice had been selected at that time. Do not start STEP 03.03-F before the user reviews/approves the research.

# 2026-12-22 — Voice audition protocol preparation

### Objective
Prepare a controlled voice comparison method before considering any new TTS samples.

### Files Updated
- `docs/VOICE_AUDITION_PROTOCOL.md` — added a Roman-Hinglish two-script audition, blind listening method, weighted scorecard, and commercial/privacy eligibility gates.
- `docs/WORK_LOG.md` — recorded this scoped preparation task.

### Scope and Verification
- Re-read the existing Edge, Veena and Chatterbox audition notes; preserved their rejected outcomes and did not restart those auditions.
- No audio generated, provider API called, package installed, payment made, identity profile changed, or avatar asset modified.
- No commit or push performed. Existing working-tree changes were left untouched.
- `git diff --check` run for whitespace validation; no software tests apply to this documentation-only task.

### Remaining Gate
Before the next comparative audition, refresh account-specific provider terms/settings. The single smoke sample is not a candidate decision; user listening and provider selection remain pending, with `voice_provider` and `voice_id` still `null`.

### Free API route check — 2026-12-22
- Confirmed from current official pages that Gemini 3.8 Flash TTS has free standard-tier input/output pricing; its free-tier input/output may be used to improve Google products and may be reviewed by humans. Only the generic audition scripts are suitable for that tier. Gemini API access requires the user to be at least 18.
- Confirmed Sarvam offers ₹100 non-expiring credits to verified users and documents production rights for output while credits are consumed; its workspace data retention defaults to indefinite until configured, and model-training settings are controlled by an organisation Owner. Sarvam terms require guardian consent/supervision for an under-18 user.
- Excluded ElevenLabs from the first free API round because the official API pricing page says Voice Library voices cannot be used through the API on Free. Kept Cartesia on hold due to its US-only intended-user statement.
- Checked API key presence without displaying values: no Gemini, Google, Sarvam or ElevenLabs key is configured in the environment or project `.env`.
- After the user confirmed 18+ eligibility and a local key was present, made one Gemini 3.8 Flash TTS request intended for the Free Tier with generic Script A and prebuilt voice `Kore`.
- Saved a valid 21.37-second mono, 24 kHz, 16-bit WAV to Git-ignored `storage/voice_audition/`. No upgrade was requested; no package was installed; key value was never displayed. The key project's billing state was not captured, so actual zero cost is unverified.
- This was an API smoke sample, not a custom Aarohi voice or approval. `voice_provider` and `voice_id` remain `null`; user listening is pending.

### Softer Gemini delivery sample — 2026-12-22
- At the user's request, repeated the same free-tier Gemini 3.8 Flash TTS request with the same prebuilt `Kore` voice and exact Script A; changed only the delivery prompt to a softer, warm, youthful adult-female style.
- Saved `storage/voice_audition/gemini-free-kore-soft-f629128d.wav` (22.06 seconds, mono, 24 kHz, 16-bit PCM; SHA-256 `2d74d242b645348dbd4437eea265730916db2870d95b80e5c2352fc1320f790d`). Git ignore check confirmed the sample remains ignored.
- This is a delivery-style variation, not a custom voice or a persistent age-specific speaker identity. No package, production integration, identity/profile change, commit or push. Billing state was not verified. At the time, `voice_provider` and `voice_id` were `null`; user comparison was pending.

### Emotional delivery demo — 2026-12-22
- At the user's request, created a short exploratory emotion-range sample using the same Gemini 3.8 Flash TTS prebuilt `Kore` voice. Split the generic Roman-Hinglish transcript into four segments and applied per-segment `speech_metadata.style` directions: happy, empathetic/sad, excited and surprised. Google's official [TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation#controllable) documents turn-level style control.
- Saved `storage/voice_audition/gemini-free-kore-emotions-b990d8f6.wav` (28.65 seconds, mono, 24 kHz, 16-bit PCM; SHA-256 `77bd1b040b894eb840e4bf79d63f3669a423974672fcbf99a11efc0c6151a015`). Git ignore check confirmed it remains ignored.
- This is an exploratory style demo, not a guarantee of natural emotional transitions or a selected/custom voice. No package, production integration, identity/profile change, commit or push. Billing state was not verified. At the time, `voice_provider` and `voice_id` were `null`; user listening was pending.

### Canonical voice selection locked — 2026-12-22
- Himanshu explicitly approved the Gemini 3.8 Flash TTS prebuilt `Kore` voice and the demonstrated soft, natural, context-aware emotional delivery as Aarohi's voice.
- Updated `assets/identity/aarohi/profile.json` with `voice_provider: google_gemini`, `voice_id: Kore`, and shared agent/presenter delivery guidance. Updated the shared voice contract and audition protocol to record the approval and preserve one speaker identity across both delivery modes.
- Provider data/commercial review and repeatability validation remain unresolved gates before production API integration. No API call, package installation, payment, production integration, avatar change, commit or push was made for this lock decision.
- Updated the canonical-profile test to assert the approved provider and voice ID. Targeted verification: pending.

### STEP 03.03-F — Gemini terms recheck and repeatability pair — 2026-12-22
- Rechecked the official [Gemini TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation), [pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash-tts), and [Additional Terms](https://ai.google.dev/gemini-api/terms). Gemini Flash TTS is listed as free of charge on the Free Tier; unpaid inputs/outputs may be used to improve Google products and may be human-reviewed. The terms say Google does not claim output ownership but do not provide a separate bespoke TTS commercial licence. The API key project's active-billing status was not observable from the calls.
- Made two identical requests with generic Script A, prebuilt `Kore` and the exact same soft conversational style prompt. Saved `gemini-free-kore-repeat-1-82b7c537.wav` (17.65 seconds; SHA-256 `6ed3849d931bd50a7e8475992f4ea3c00e1b4e78ae62433547103f350f7ea061`) and `gemini-free-kore-repeat-2-e7ff1979.wav` (17.83 seconds; SHA-256 `35cc33357315da0d88d8ee66f30b19f49645a75ba8b4392716ba3391d2900d63`). Both are valid mono, 24 kHz, 16-bit PCM WAVs and Git-ignored.
- Same-speaker listening assessment remains pending; no identity-consistency pass is claimed. No package was installed, production code integrated, or avatar changed. No additional commit or push was made.

### Emotion delivery revision — 2026-12-22
- Himanshu said the original emotion demo did not convey its feelings clearly and asked for a stronger version guided by the soft/natural repeat-2 reference.
- Preserved `gemini-free-kore-emotions-b990d8f6.wav` and generated `storage/voice_audition/gemini-kore-emotions-v2-757dac82.wav` using the same four-line transcript and prebuilt `Kore`, with clearer per-line emotional direction while retaining a soft delivery.
- Verified the new WAV is mono, 24 kHz, 16-bit PCM, 25.99 seconds; SHA-256 `49a5c6f573b07f29b9b5c880cf3ad6fdb1716cb4b346bfefb05ca7dfda1d79bf`. Git ignore check passed. Actual API billing remains unverified. User listening is pending; no code integration, package installation, commit or push was done.
- Himanshu said v2 lost the soft feel and preferred the original `gemini-free-kore-emotions-b990d8f6.wav`. Marked v2 rejected and retained the original as the approved soft/emotional tone reference. Updated the identity profile and protocol to keep future emotion cues subtle; no new API call was made.
- Himanshu later preferred repeat-2 over repeat-1 for softness/quality. Recorded repeat-2 as the preferred soft baseline; this feedback alone does not establish whether the same speaker identity is preserved between the two.
- Himanshu clarified that repeat-1 and repeat-2 do not sound like the same voice and requires free APIs only. Marked fixed-prompt Kore repeatability as failed; repeat-2 remains a preferred tone reference, not a repeatable production output. Checked official free-path alternatives: Google's prompted Voice Design provides a persistent voice ID but its create/preview free cost is not documented; Sarvam's ₹100 verified-user credits are available, but its docs warn Romanised Indic input degrades quality; Cartesia Free lacks the commercial-use licence. No further API call or paid request made; no current alternative meets all constraints with evidence.
- Checked project `.env` key-name presence without reading or displaying any value: `SARVAM_API_KEY` and `CARTESIA_API_KEY` are absent; only `GEMINI_API_KEY` is configured. Sarvam account verification/credit availability remains unknown.

### Swappable Gemini TTS adapter — 2026-12-22
- Added `voice_model` to the identity profile contract so provider, model and voice ID can be selected independently. Added a Gemini 3.8 TTS REST adapter behind `SpeechSynthesisProvider` and a provider factory; another provider can implement the same interface and be selected from profile configuration.
- API key is read from `GEMINI_API_KEY`; it is not stored in the profile, request URL, errors or logs. Adapter validates payloads and WAV responses, refuses to overwrite an existing output, and does not retry automatically. Added `.env.example` guidance about checking Cloud billing.
- No live API call, package install, provider fallback, or production runtime wiring. The prebuilt Kore repeatability failure remains; this adapter must not be treated as evidence that speaker consistency passed.
- Added mocked request, configuration, error-sanitization and output-protection tests. Targeted tests: **36 passed**; full suite: **483 passed, 1 skipped, 1 pre-existing Starlette/httpx deprecation warning**. Ruff and compile checks passed.

### Explicit TTS CLI sample path — 2026-12-22
- Added `aarohi tts synthesize` as an explicit manual command. It reads provider, model, voice ID, language and agent/presenter delivery from the shared identity profile and writes to a caller-selected new WAV path.
- Added a required `--i-verified-free-tier` acknowledgement because Aarohi cannot inspect a Google API project's billing state. This gate does not guarantee zero cost; the user must verify account/project access before invoking the command.
- Kept synthesis out of agent startup, chat responses and the WealthCodeX renderer. Existing Kore repeatability failure remains a production blocker.
- Official API contract checked against Google's [Gemini speech generation guide](https://ai.google.dev/gemini-api/docs/speech-generation): `gemini-3.8-flash-tts`, `v1beta/interactions`, `speech_metadata.style`, and `generation_config.speech_config` are documented.
- Mocked targeted tests: **22 passed** across TTS CLI, media adapter and existing CLI agent tests. No live API call, audio generation, package install, billing action, commit or push was performed.

### Local WAV playback — 2026-12-22
- Added `aarohi tts play` for local PCM WAV playback through Windows audio services and optional `--play` after explicit synthesis. Playback does not require credentials or a network request.
- Playback is synchronous and the saved file is retained if Windows reports a playback error. Windows audio service calls are mocked in tests. No live playback or API request was performed.
- Targeted tests: **16 passed**. Full suite: **490 passed, 1 skipped, 1 pre-existing Starlette/httpx deprecation warning**. Ruff, compile checks and `git diff --check` passed.

### WealthCodeX production command — 2026-12-30
- Added `wcx produce` to connect live editorial research, local Ollama script generation, persisted quality checks, configured speech synthesis, vertical video rendering, estimated section captions and a source manifest. Publishing remains separate.
- The configured free-tier acknowledgement is required before the command runs. No speech API call was made during verification.
- An isolated live editorial trial found a Google News item whose article retrieval exceeded the 512 KB limit. The script was quarantined for insufficient verified evidence and duration. No production video was rendered from that trial.
- Additional isolated gaming candidates also had zero verified claims and were quarantined. The production command tries up to five editorial candidates and stops on repeated script IDs.
- A local renderer smoke check with synthetic silence produced a 45 second H.264/AAC MP4 at 720 × 1280, verified by FFprobe. This was a test artifact, not a publishable video. Lip sync and contextual footage remain pending.
- Full suite: **494 passed, 1 skipped, 1 existing Starlette/httpx warning**. Ruff and compile checks passed.

### Local dashboard and silent production workflow — 2026-12-30
- Added a loopback dashboard for workspace overview, agent planning and approvals, WealthCodeX editorial review and labelled silent previews. Actions use a per-session token and validate the request host.
- The video workflow now leaves voice pending and makes no speech API calls. CLI and dashboard previews use the locked portrait and local FFmpeg. Live evidence failures remain quarantined.
- The dashboard does not publish. Voice, lip synchronisation, contextual footage and platform publishing remain pending.
- Full suite: **497 passed, 1 skipped, 1 existing Starlette/httpx warning**. Targeted Ruff, compile and JavaScript syntax checks passed. An isolated dashboard demo produced a valid 46.8-second silent MP4 through FFmpeg. This was a demo preview, with no upload or speech API call.
