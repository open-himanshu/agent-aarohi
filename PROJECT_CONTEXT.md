# Agent Aarohi — Persistent Project Context

Last verified: 2026-11-20
Workspace: C:\\PROJECTS\\Agent Aarohi
Repository: https://github.com/open-himanshu/agent-aarohi
Branch: main

## Product identity
- Product/agent name: Agent Aarohi.
- Aarohi is a general-purpose, local-first AI agent; WealthCodeX is its first specialist skill, not the whole product.
- Build a modular monolith first; SQLite initially.
- Target: Windows + Python 3.12. Prefer free/open-source and low-cost components.
- No unrestricted shell execution. Destructive OS/security/credential/bulk-delete actions denied by default.
- External/account/publishing actions require explicit permission and approval.
- Keep credentials out of source, SQLite and logs.
- Build durable jobs, retries, audit history, duplicate protection and recovery before unattended operation.
- Never bypass factual, copyright or platform policy checks.

## WealthCodeX skill (locked direction)
- Existing WealthCodeX channel.
- Hinglish (Roman script), 45–60 seconds, cinematic documentary.
- Content mix: 50% gaming industry/economics, 30% AI/emerging technology, 20% business/innovation.
- One daily story/master video; separate platform metadata and publishing jobs.
- Target platforms: YouTube, Instagram, Facebook, X, TikTok, LinkedIn, subject to API access and policy.
- One consistent fictional female virtual presenter and female Hinglish voice; clearly disclose virtual/AI nature; do not imitate a real person without permission.
- Source provenance, factual verification, media licensing and hard quality gates required. Failed content is quarantined.
- Shadow mode before autonomous publishing.

## Local environment (verified)
- Windows device: PAPER.
- Python environment: Miniconda Conda ml at C:\Users\himan\miniconda3\envs\ml\python.exe, Python 3.12.15. VS Code workspace selects this interpreter and activates it in new terminals.
- pyproject.toml requires >=3.12,<3.13; the existing ml environment satisfies this. Verified in VS Code terminal.
- Git is installed.
- Laptop: 16 GB RAM, integrated GPU; do not assume an always-on local LLM.

## Repository state (verified)
- Local path: C:\\PROJECTS\\Agent Aarohi
- GitHub origin: https://github.com/open-himanshu/agent-aarohi.git
- Branch: main, tracking origin/main.
- Latest verified commit at context creation: 2fd664e (merge GitHub initial README history).
- Local status: main...origin/main, clean except untracked Context/ folder containing the supplied Chat 1.pdf. Do not silently add this PDF to Git.
- Earlier commits: 00d1cbd, ae2281e, c6b658e, 2fd664e.

## Implemented so far
- SQLite tables for tasks, task_steps and audit_events; database initialisation and connection helper.
- Basic task submission/list/show runtime. Submitted tasks remain planned; no actual execution.
- Deterministic risk policy: read allowed; reversible/external require approval; destructive denied.
- In-memory tool registry with duplicate-name protection.
- CLI commands: about, init-db, submit, tasks, show.
- README, AGENT_SPEC.md and architecture decision records.
- Tests pass under Python 3.12.15: 5 passed in 0.27s. CLI about smoke test prints: Aarohi - modular, permissioned personal AI agent.
- Manual CLI smoke checks previously passed for about, init-db, submit and tasks.
- GitHub remote configured and push verified.

## Phase 1 gaps — do not claim complete
- Configuration module and validated settings are not implemented.
- Structured logging is not implemented.
- SQLite exists but needs hardening, schema/version migration strategy and fuller integration tests.
- Persistent queue is only a planned-task record; no worker, claim/lease, retry/backoff or recovery.
- Scheduler is not implemented; no Windows Task Scheduler registration.
- CLI is a basic scaffold; no status/health/diagnostic command.
- Tool registry and permission policy are not yet connected to an executor.
- Audit table exists and task submission is recorded, but full audit lifecycle/events and tamper-resistance are not implemented.
- Python 3.12.15 test acceptance is now verified for the current five-test suite; broader integration/recovery acceptance remains outstanding.

## Working protocol for every future chat
1. Read PROJECT_CONTEXT.md and PHASE1_CHECKLIST.md before doing project work.
2. Inspect current Git status and latest commits before editing.
3. Work one small task at a time.
4. After each task, report: task name, completion percentage/status, files changed, tests/commands run and exact results, blockers, next task.
5. Update PHASE1_CHECKLIST.md, docs/WORK_LOG.md and this context file when durable project state changes.
6. Commit completed, tested changes; push and verify GitHub sync when appropriate.
7. Never claim a feature works unless it was run and verified.
8. Do not begin Phase 1B until Phase 1 acceptance criteria are met and the user agrees.

## Latest verification - 2026-11-20
- VS Code selected the existing Conda ml interpreter; the new terminal activated the ml environment automatically.
- `python --version`: Python 3.12.15.
- `sys.executable`: `C:\Users\himan\miniconda3\envs\ml\python.exe`.
- `python -m pytest -q`: 5 passed in 0.27s.
- CLI `about` smoke test passed.
- `.vscode/settings.json` configures the workspace interpreter and Conda terminal activation.

## Immediate next action
Finish Phase 1 acceptance checklist first. Do not start the execution engine (Phase 1B) until the user reviews and approves the checklist.

## Configuration module � first implementation complete
- Added `src/aarohi/config.py` with immutable `Settings`, `ConfigurationError`, `.env` loading, environment-variable precedence, validation and safe defaults.
- Supported settings: `AAROHI_ENV` (development/test/production), `AAROHI_LOG_LEVEL` (DEBUG/INFO/WARNING/ERROR/CRITICAL), `AAROHI_HOME`.
- Default data home is the resolved project/current working directory; database path is `<home>/storage/aarohi.db`.
- CLI database commands now use central settings through `load_settings()`.
- Added five configuration tests. Verified with Python 3.12.15: 10 total tests passed; targeted Ruff checks passed; CLI init-db smoke test created the database at configured AAROHI_HOME.
- Secret redaction is not implemented yet; `.env` loading is deliberately simple KEY=VALUE parsing and does not support shell expansion or multiline values.

## Structured logging module - initial implementation complete
- Added `src/aarohi/logging_config.py`: JSON formatter, console handler, rotating UTF-8 file handler, namespace logger helper, and recursive/common-pattern secret redaction.
- Logs are written to `<AAROHI_HOME>/logs/aarohi.log`; rotation defaults to 5 MB with 5 backups.
- CLI database/task commands configure logging from central Settings and record command/task events.
- Redaction covers sensitive structured keys (password, secret, token, API key, authorization, access key), inline assignments, Bearer values and common `sk-` provider keys.
- Added six logging tests. Python 3.12.15: 16 total tests passed; targeted Ruff checks passed; CLI init-db smoke test emitted structured JSON to console and file.
- Limitations: this is best-effort pattern-based redaction, not a guarantee against every proprietary credential format. SQLite audit detail redaction and broad exception handling remain outstanding.

## Memory-first priority update - 2026-11-20
- User explicitly changed implementation priority: reliable Aarohi memory is the next engineering priority, before SQLite hardening and the persistent job queue.
- Memory must preserve useful prior context across conversations and tasks so the user does not need to repeatedly restate project state, decisions and preferences.
- Design memory as a layered, local-first subsystem: (1) working context for the active task, (2) durable semantic facts/preferences/project decisions, (3) episodic history of completed tasks and important events, and (4) provenance/source references with timestamps and confidence.
- Required behaviours: deliberate memory writes, retrieval by relevance, conflict detection and updates, stale-memory handling, explicit correction/forget workflows, privacy boundaries, and tests proving persistence across process restarts.
- Do not blindly store every conversation or treat inferred facts as confirmed. Preserve source, timestamp, confidence/status and scope; distinguish user-confirmed facts from assistant inferences.
- Memory storage will use the existing local-first SQLite direction, but schema design must support versioning and safe migrations. Avoid introducing a separate vector database or paid embedding service at this stage; begin with deterministic metadata/full-text retrieval and evaluate semantic retrieval only when justified.
- Memory implementation is not yet started. First inspect current memory-related modules and database/runtime APIs, then implement a small tested memory foundation. SQLite hardening and persistent queue follow memory acceptance.

## Memory subsystem — first implementation (2026-11-20)
- Added `memories` table to the existing SQLite schema with category, scope, source/provenance, confidence, confirmed flag, active/archived status, timestamps and last-access metadata.
- Added `src/aarohi/memory/store.py` and exported `MemoryStore`.
- Implemented save, get, deterministic token-overlap search with scope/category/confirmed filters, update, archive and permanent forget.
- Added basic credential-pattern rejection before saving/updating content/source. This is a safety filter, not a guarantee that all secrets are detected.
- Integrated `MemoryStore` into `AgentRuntime` through `remember()` and `recall()`.
- Added tests for persistence across runtime recreation, retrieval/filtering, update/archive/forget, validation and credential rejection.
- Verification on Conda Python 3.12.15: 23 tests passed; targeted Ruff checks passed after import formatting; `git diff --check` passed.
- Limitations: retrieval is lexical, not semantic; no automatic conversation summarisation/ingestion, memory conflict resolution, expiry/decay, encryption, export/backup, or CLI memory commands yet. Memory is not automatically injected into task execution because no task executor/context assembler exists.
- Memory foundation is partial, not complete. Next: add explicit memory policy and lifecycle tests, improve secret handling, integrate controlled recall into task context assembly, then harden SQLite migrations/backup before queue work.


## Memory intelligence layer — 2026-11-20
- Added src/aarohi/memory/policy.py with MemoryManager.
- capture_explicit() only captures statements with an explicit “remember” prefix. Ordinary statements are ignored; no blind conversation ingestion.
- MemoryStore.find_conflicts() finds same-scope/category records with lexical Jaccard similarity. These are review candidates, not proof of contradiction.
- MemoryStore.curate() refuses silent replacement. A caller must explicitly provide the matching replace_id to update a candidate.
- build_context() uses deterministic lexical retrieval, only confirmed memories, optional scope, maximum item count and maximum character budget.
- AgentRuntime.submit() attaches a bounded memory snapshot to each planned task in the new task_context table. get_task() returns memory_context with provenance and confirmation metadata. This is context assembly only; no executor exists yet.
- Added tests covering explicit capture, conflict review/replacement, scoped/bounded context, persisted snapshots and credential-like rejection.
- Verified with Conda Python 3.12.15: 28 tests passed; targeted Ruff checks passed; git diff --check passed.
- Limitations: lexical search only; similarity does not understand semantic contradiction; no automatic transcript ingestion/summarisation, embeddings, expiry/decay, encryption, export/backup or CLI memory commands. Context snapshots do not refresh after task creation.
- No commit/push. Context/ is still excluded from staging and untouched.

## Immediate next action
Continue memory acceptance with CLI memory inspection/correction commands and tests, then document privacy/backup behaviour. After memory acceptance, proceed to SQLite schema versioning/migrations and backup/restore, then the persistent queue. Do not start Phase 1B without explicit approval.
- Explicit capture recognises English remember-prefix commands and Roman-Hinglish yaad-rakhna variants. This is prefix-based deterministic capture, not natural-language understanding of arbitrary conversations.

## Memory CLI and privacy controls — implementation update (2026-11-20)
- Added MemoryStore.list_memories() with active-by-default listing, scope/category filters, bounded limits and opt-in archived records.
- Added CLI commands: memory list, memory search, memory update, memory archive, memory forget.
- Permanent forget displays the target record and requires typing the full memory ID; --yes is an explicit non-interactive confirmation switch.
- Forget now deletes the memory row and removes its ID from persisted task-context snapshots in the current database, within the same SQLite transaction.
- Added docs/memory-privacy.md documenting plaintext-at-rest storage, best-effort secret detection, archive-vs-forget, retention, manual offline backup/restore and backup limitations.
- Updated README with memory CLI examples and privacy documentation pointer.
- Added CLI and forget-snapshot regression tests. Verified with Conda Python 3.12.15: 34 tests passed in 3.95s; targeted Ruff checks passed; git diff --check passed; isolated CLI init-db and memory-list smoke test passed.
- Important limitations remain: no database encryption, automatic retention/expiry, automated backup/export, semantic search or scrubbing of copies in external backups and independent task/audit/log text.
- No commit/push. Do not stage Context/.

## SQLite hardening — implementation update (2026-11-20)
- Replaced unversioned schema bootstrap with PRAGMA user_version migrations. Version 1 creates any missing tables/indexes while preserving legacy rows; version 2 adds task-step and task-context indexes. Future schema versions are rejected.
- Added 10-second SQLite lock timeout, explicit BEGIN IMMEDIATE transaction helper, rollback on exceptions and database diagnostics using quick_check/foreign_key_check.
- Added validated SQLite online backup and restore APIs. Backup creation uses a temporary file and integrity verification; restoring an existing DB requires explicit overwrite consent and uses SQLite's backup API. Windows users must stop Aarohi processes before restore.
- Added CLI: db check, db backup DESTINATION, db restore SOURCE --yes.
- Added migration, rollback, integrity, backup, restore and CLI tests. Existing local storage/aarohi.db was version 0 with one task and one task step; backed it up to storage/backups/aarohi-pre-migration-20261120.db before migrating it to schema version 2. Integrity and foreign-key checks reported healthy. Record counts are being rechecked.
- Added docs/database-operations.md and README instructions. Verified on Conda Python 3.12.15: 44 tests passed; targeted Ruff checks passed; git diff --check passed; CLI db check passed. Actual database is schema v2 with one task and one task step preserved.
- No commit/push. Context/ remains untouched and untracked.


## Persistent job queue — implementation update (2026-11-20)

- Added SQLite schema migration v3. The `jobs` table stores handler name, JSON payload, state, attempt count/limit, next eligible time, lease owner/token/expiry, idempotency key, last error and timestamps. Ready and lease indexes added.
- Added `src/aarohi/queue.py` with `JobQueue` and `Worker`.
- Queue API: enqueue/get/list/claim/complete/fail. Enqueue is transactional; supplied idempotency keys return the existing job instead of creating duplicates.
- Claim uses `BEGIN IMMEDIATE`, increments attempts and issues a unique lease token. Expired jobs can be reclaimed after a worker crash. Expired attempts at the configured limit become terminal failures.
- Completion/failure requires the current unexpired lease token, fencing off stale workers.
- Retry delay is exponential and bounded by a configurable maximum; max attempts are enforced.
- Worker runs only handlers explicitly provided in its handler mapping. Missing handlers fail terminally; arbitrary shell execution is not supported.
- Queue audit events record queued, claimed, retry-scheduled, succeeded and failed transitions.
- Added CLI `queue enqueue` and `queue list`. No CLI worker loop or unattended worker process.
- Payloads that match existing secret-redaction patterns are rejected; handler errors are redacted before storage. Detection is best-effort.
- Delivery is at-least-once, not exactly-once. Side-effecting handlers must be idempotent and verify outcomes. A crash after a side effect but before success acknowledgement can cause a retry.
- Task submission remains planned and is not automatically enqueued or executed.
- Documentation: `docs/job-queue.md`; README updated.
- Verification: 58 tests passed on Conda Python 3.12.15; targeted Ruff checks passed; `git diff --check` passed.
- Remaining work: lease heartbeat/renewal, cancellation/manual retry, supervised worker lifecycle, scheduler and full Phase 1 integration acceptance.
- No commit/push. Do not touch or stage `Context/`; do not stage `.vscode/` without approval.

## Immediate next task

Implement the scheduler only after reviewing queue lifecycle constraints. Then complete Phase 1 integration acceptance, CLI/error-path coverage, packaging and fresh-clone checks. Do not begin Phase 1B until Phase 1 acceptance criteria pass and the user explicitly approves.


## Scheduler and worker lease update (2026-11-20)

- Schema is now version 4. Migration v4 adds persistent `schedules` and due index.
- `src/aarohi/scheduler.py`: one-shot and fixed-interval schedule creation/list/cancel/run_due.
- Due occurrence and corresponding job insertion happen in one SQLite transaction. Idempotency key is `schedule:<schedule_id>:<scheduled_timestamp>`.
- Interval schedules skip missed occurrences and calculate the next future run; no burst catch-up. Intervals are elapsed-time, not local-calendar recurrence. No cron/DST/calendar rules.
- CLI commands: `schedule add`, `schedule list`, `schedule cancel`, `schedule run-due`. ISO timestamps must include timezone. `run-due` enqueues only; it does not execute handlers.
- No scheduler daemon, Windows Task Scheduler registration or unattended process.
- Added `JobQueue.renew(job_id, lease_token, lease_seconds=...)`; only current unexpired lease owner can renew. No automatic worker heartbeat loop yet.
- Docs: `docs/scheduler.md`; README updated.
- Verification: full suite 66 passed on Conda Python 3.12.15; targeted Ruff passed; git diff --check passed; editable package build/install succeeded.
- Actual DB backed up to `storage/backups/aarohi-pre-scheduler-20261120.db`, migrated v3→v4 and CLI db check reported healthy=true, integrity ok, no foreign-key errors. CLI schedule list, queue list and about smoke checks passed.
- `aarohi.exe` launcher remains blocked by Windows Application Control/PATH; Python module entry pattern is the current verified invocation route.
- Remaining Phase 1 work: worker heartbeat loop/supervisor, cancellation/manual retry, graceful shutdown, broad CLI error-path coverage, reliable data path independent of current working directory, fresh-clone verification and final acceptance.
- No commit/push; `Context/` untouched; do not stage `.vscode/` without approval.


## Worker lifecycle update — 2026-11-20
- Worker now runs a daemon heartbeat thread while a synchronous handler is executing and renews its current lease at a configurable interval. Renewal errors or lease loss fail closed; the worker will not acknowledge success with uncertain ownership.
- Added run_forever(stop_event, poll_interval, max_jobs) for cooperative polling/shutdown. The host application must set the stop event. Infrastructure errors propagate to an external supervisor.
- Added tests for long-running handler renewal, cooperative stop and invalid lifecycle settings.
- Full suite: 69 passed on Conda Python 3.12.15. Targeted Ruff and git diff --check passed after import sorting.
- Not present: OS-level service/daemon, signal integration, automatic process restart policy, cancellation/manual retry, worker CLI or unattended operation. At-least-once side-effect duplication risk remains.
- No commit/push. Context/ and .vscode/ remain untouched.


## Stable data path update — 2026-11-20
- config.py now discovers the source-checkout root from the package location (pyproject.toml) and uses it as the default AAROHI_HOME, independent of the shell's current working directory.
- AAROHI_HOME continues to override the default. For a non-editable installed package where the source checkout is not present, discovery falls back to CWD; deployment should set AAROHI_HOME explicitly.
- Regression test changes the working directory and checks the resolved source-checkout home.
- Full suite: 70 passed on Python 3.12.15; targeted Ruff and git diff --check passed.
- Remaining: CLI diagnostics/error handling, full CLI error-path coverage, fresh-clone setup and final Phase 1 acceptance.


## Phase 1 acceptance hardening — 2026-11-20
- Added CLI `health`: checks SQLite integrity/schema/foreign keys and reports queue counts, enabled schedules and `execution_enabled=false`.
- CLI now returns stable handled-error exit codes (2 validation/operational, 130 interrupt, 1 unhealthy DB) and prints common-pattern-redacted errors. Existing CLI tests updated for this contract.
- Added `src/aarohi/worker_supervisor.py`: bounded in-process restart with exponential backoff for infrastructure errors; queue-managed handler failures do not restart the process. No Windows service, signal registration or unattended worker CLI.
- Task-submission audit details now redact common inline credentials; test added. Queue lifecycle audit events exist. Tool/result/approval audit events await the future executor/approval components.
- Added `docs/operations.md`, README health usage, and updated Phase 1 checklist/work log.
- Verification: 77 tests passed on Python 3.12.15; full-repo Ruff, compileall, git diff --check passed. Temporary Git clone + current worktree overlay editable install passed; 77 tests and health check passed. Local editable installation restored.
- Actual database health: schema v4, integrity ok, no FK errors, healthy true.
- Remaining limitations documented: no OS-level Windows service/signal supervisor, scheduler daemon, cancellation/manual retry UI, executor/tool/approval lifecycle, encrypted DB or comprehensive secret detection. Unattended execution remains disabled.
- Phase 1 is ready for final user acceptance review, not yet signed off. No Phase 1B, commit or push.

## Phase 1 user acceptance - 2026-11-20
- User independently reviewed Phase 1 and confirmed: all checks passed.
- Phase 1 is accepted. Baseline implementation commit: `179b9c3` (`Complete Phase 1 foundation`), pushed to `origin/main`.
- Phase 1B is not started; define and agree its scope before implementation.
- Acceptance does not imply autonomous execution. The executor, tool/approval lifecycle and unattended operation remain future work; documented privacy/security limitations remain in force.


## Latest project state — Phase 1B.1 (2026-11-20)

- Phase 1 remains accepted by the user; baseline implementation commit is `179b9c3` on `origin/main`.
- Phase 1B architecture decisions remain locked: hybrid planner, step-by-step execution, configured-workspace-only tools, sensitive-action approval. Live LLM integration is explicitly deferred; Phase 1B planner will use a deterministic planner and fake/test provider.
- Implemented milestone 1B.1 only. Added `src/aarohi/agent/state_machine.py` with task states (`planned`, `planning`, `ready`, `running`, `waiting_approval`, `completed`, `failed`, `cancelled`) and step states (`pending`, `ready`, `running`, `waiting_approval`, `completed`, `failed`, `cancelled`).
- Allowed transitions are validated in Python and enforced independently by four SQLite triggers introduced in schema migration v5. Completed/cancelled are terminal; failed tasks may explicitly return to planning and failed steps to ready.
- `AgentRuntime.transition_task()` / `transition_step()` apply transitions transactionally, support expected-current-state checks and write audit events. `get_task()` now includes step IDs.
- New docs: `docs/task-lifecycle.md`, `PHASE1B_CHECKLIST.md`. Tests: `tests/test_state_machine.py` plus migration assertions updated.
- Local DB backup created before migration: `storage/backups/aarohi-pre-phase1b1-20261120.db`. Actual DB migrated v4 -> v5; two planned tasks and two pending steps preserved; four triggers present; DB and CLI health pass.
- Verification: full suite **84 passed** on Conda Python 3.12.15; full-repository Ruff passed; compileall passed; git diff --check passed (normal LF/CRLF warnings only).
- 1B.1 is implemented and awaiting user review/acceptance. Do not begin 1B.2 until accepted.
- No planner/executor/tools/approval workflow or automatic queue dispatch exists yet. Task submission still creates a planned task only; `execution_enabled=false` remains in effect.
- Git changes are local only; no commit/push. Preserve the pre-existing local documentation changes. `Context/` and `.vscode/` remain untouched/untracked.


## Phase 1B.2 implementation state — 2026-11-20

- Phase 1B.1 explicitly accepted by user. Phase 1B.2 implementation is now present and awaiting user review.
- Added `src/aarohi/agent/planner.py` with version-1 structured plan contracts, `PlannerProvider` protocol, independent validator, deterministic fallback and hybrid planner.
- Plan validator enforces exact schema, requested-goal match, bounded non-empty text, 1–20 ordered steps, unique constrained step IDs, registered tool names and JSON-compatible arguments. Risk is derived from registered `ToolSpec`, never trusted from planner/provider input.
- Provider failures or malformed proposals fall back deterministically. Provider error diagnostics expose exception type only, not exception text. Planner never executes tools.
- Deterministic fallback proposes read-only `planning.capture_goal`; consumers must register this internal planning tool.
- Added `tests/test_planner.py` (15 tests) and `docs/hybrid-planner.md`. `PHASE1B_CHECKLIST.md` marks 1B.2 implementation complete but awaiting user acceptance.
- Last full test run: 99 passed on Python 3.12.15. Full Ruff passed. Compileall and git diff check pending final rerun.
- No live LLM, plan persistence, tool execution, approval flow, workspace path enforcement or task state transition integration. Per-tool argument schemas and configured-workspace filesystem tools belong to 1B.3.
- No commit/push. Existing local changes, `Context/` and `.vscode/` remain preserved.


## Latest verified state — 2026-11-21, Phase 1B.3

- User explicitly accepted Phase 1B.2 on 2026-11-21. The hybrid planner remains provider-agnostic; no live LLM integration has been added.
- Phase 1B.3 tool contract and filesystem foundation is implemented and awaiting user acceptance.
- `ToolSpec` validates identifier, description, risk, handler, exact argument allow-list, required arguments and Python types. Schemas are immutable snapshots; validated arguments must be finite JSON-compatible data no larger than 64 KiB.
- Planner now validates proposed arguments against the registered tool contract. Malformed provider plans still fail closed to deterministic fallback.
- `Settings.workspace` is configurable through `AAROHI_WORKSPACE`, defaulting to `<AAROHI_HOME>/workspace`. Relative overrides resolve beneath AAROHI_HOME.
- `src/aarohi/tools/filesystem.py` registers eight workspace-confined tools: filesystem.list/read/search/create_folder/move/rename/edit/delete.
- Workspace paths reject traversal, rooted/absolute/drive/UNC paths and alternate data streams. Existing symlink/junction components are rejected. Read/search/list operations have explicit limits. Mutations do not overwrite. Delete is always denied. Existing-file editing is deferred until checkpoints/rollback exist.
- Tool registry is a trusted handler allow-list, not an executor or approval system. Mutating tool handlers must not be invoked until 1B.4 exact-action approval exists. No CLI integration, task executor, shell execution or automatic task dispatch was enabled.
- Added `docs/filesystem-tools.md` and `tests/test_filesystem_tools.py`; updated planner/config tests and `.env.example`.
- Verification on Conda Python 3.12.15: **126 passed, 1 skipped** (real symlink creation unavailable on this Windows account; deterministic link-rejection test passed). Path validation also rejects reserved Windows device names and invalid filename components; file reads are bounded at the stream level. Full Ruff passed; compileall passed; git diff --check passed. Workspace registry smoke test registered all eight tools. CLI health healthy=true, schema v5, integrity ok, no FK errors, execution_enabled=false.
- No commit/push. Existing uncommitted Phase 1B files remain local. Do not touch or stage `Context/` or `.vscode/`.
- Immediate next action: wait for user review and explicit acceptance of 1B.3. Only then begin 1B.4 exact-action approval engine.


## Latest verified implementation state — 2026-11-21, Phase 1B.4–1B.7

- User explicitly accepted Phase 1B.3. User then requested implementation of 1B.4 through 1B.8 in one continuous work session and a final review checklist.
- 1B.4 approval engine implemented in `src/aarohi/security/approvals.py`. Approvals bind task, step, tool, canonical arguments, registered risk, SHA-256 digest and expiry. Status lifecycle: pending/approved/rejected/consumed/expired/invalidated. Consumption is atomic and one-time; destructive/read requests cannot request approval.
- Database schema is now v6. Migration adds task-step plan metadata, arguments, risk, result, checkpoint, verification, timestamps and errors; approvals table/indexes; unique active execution-job index. Plan versions live on task_steps so old plan and approval records are retained.
- Actual local DB was checked at v5 (healthy, two tasks/two steps), backed up to `storage/backups/aarohi-pre-1b4-8-20261121.db`, then migrated to v6. Two tasks/two steps preserved; approvals count zero; integrity healthy; no FK errors.
- 1B.5 sequential executor implemented in `src/aarohi/agent/executor.py`. It persists validated plan versions, runs registered read tools, pauses for reversible/external approval, resumes approved work through the persistent queue, and rejects destructive operations. Task worker is restricted to the exact handler and task ID. Unique partial index prevents duplicate active task jobs.
- 1B.6 verification/checkpoint/recovery implemented in `src/aarohi/agent/verification.py`. Supported compensation: create-folder, move/rename and create-new-file. Postconditions are verified against disk. Restart after side effect/before result persistence is recovered by verifying state; ambiguous checkpoint state fails closed for manual review. Existing-file replacement/delete remain disabled.
- 1B.7 audit/CLI implemented: plan, run, resume, cancel, tools, approvals list/show/approve/reject and audit. Task inspection exposes plan versions, arguments, risk, results, verification and errors. Audit records task/step/approval/tool/checkpoint/verification/rollback/failure lifecycle events; invocation events use action digests. Secret detection is best-effort.
- Added docs: `docs/approval-and-execution.md`; updated README, Phase 1B checklist and WORK_LOG.
- Tests added: `tests/test_approvals.py`, `tests/test_executor.py`, `tests/test_verification.py`, `tests/test_cli_agent.py`, plus queue/database tests.
- Focused test groups most recently passed: 23 passed (executor/approval/verification). Earlier full suite before the latest failure-injection additions: 147 passed, 1 skipped. Final full suite/Ruff/compileall/diff/fresh-copy tests still need final rerun.
- Default CLI planner is deterministic and only captures the goal. There is no live LLM provider; this is not yet a general-purpose natural-language agent. No shell, OS-wide control, unattended worker or WealthCodeX publishing.
- Important limitations: application-level workspace confinement is not an OS sandbox; TOCTOU races remain possible from other local processes. Queue is at-least-once. SQLite/audit is plaintext and not tamper-proof. A synchronous in-flight handler cannot be forcibly cancelled; cancellation prevents subsequent steps.
- No commit or push. Preserve local changes. Do not touch or stage `Context/` or `.vscode/`.
- Immediate next action: complete final Phase 1B.8 verification (full tests, Ruff, compileall, git diff check, clean-copy/package smoke test, actual DB health) and then present final checklist for user review. Do not start Phase 2 until user accepts 1B.4–1B.8.


## Final Phase 1B.4–1B.8 state — 2026-11-21

- All milestones 1B.4 through 1B.8 have been implemented in the local repository. Await user review/acceptance before starting Phase 2.
- Final ownership hardening: create-folder/new-file mutations persist post-operation identity evidence before verification. If process interruption happens before this evidence is durable, the executor does not guess or delete the item; it fails closed for manual review. Move/rename recovery uses pre-operation identity.
- Final tests: **157 passed, 1 skipped** on Python 3.12.15; full Ruff passed; compileall passed; git diff --check passed. The skip is the real Windows symlink-creation test, unavailable under the current account; deterministic link rejection tests pass.
- Fresh source copy (excluding Git metadata, .vscode, Context, storage, logs and caches) also: **157 passed, 1 skipped**. Wheel agent_aarohi-0.1.0-py3-none-any.whl built, installed to a separate target, and installed CLI health passed.
- Actual local DB is schema v6, healthy, integrity ok, no FK errors. Pre-migration v5 backup at storage/backups/aarohi-pre-1b4-8-20261121.db is also healthy. Two original tasks/two steps preserved.
- CLI health: manual task execution enabled; autonomous execution disabled.
- The deterministic CLI planner only captures a goal. No live LLM provider exists, so do not describe Aarohi as a general-purpose natural-language agent yet. No shell, unrestricted OS control, unattended execution, voice/dashboard, remote access or WealthCodeX publishing.
- Security limitations remain explicit: workspace confinement is not an OS sandbox and local TOCTOU races remain possible; queue is at-least-once; SQLite/audit are plaintext and not tamper-proof; synchronous in-flight handlers cannot be forcibly cancelled.
- No commit or push. All work remains local/uncommitted on main; origin/main has not been changed. Do not touch or stage Context/ or .vscode/.
- Final user action: review PHASE1B_CHECKLIST.md, then explicitly accept/reject Phase 1B.4–1B.8. No Phase 2 work until acceptance.


## 2026-11-21 ? Phase 1B accepted; next: Phase 2 intelligence layer

- User explicitly approved the complete Phase 1B implementation (milestones 1B.1?1B.8) on 2026-11-21. Acceptance is recorded; this is an implementation sign-off, not a claim that the product is already a capable general-purpose agent.
- Phase 1B provides persistent task/step states, structured hybrid-planning contracts, configured-workspace filesystem tools, exact-action approvals, sequential execution, a persistent queue, verification/checkpoints/recovery, audit history and CLI controls.
- Current important limitation: the default deterministic planner only captures a submitted goal. There is no live LLM provider or useful general-purpose natural-language task decomposition yet. Aarohi can execute supported registered steps, but it cannot yet reliably understand and independently break down arbitrary user goals.
- Safety boundaries remain: workspace-only filesystem access; no unrestricted shell or OS-wide control; destructive operations denied; reversible/external actions require exact approval; autonomous execution remains disabled.
- Next phase proposed: Phase 2 ? Intelligence and goal understanding. First define a provider-neutral LLM interface and a constrained structured planner; implement task clarification, goal decomposition, tool selection against the existing registry, context assembly, plan validation and safe fallback. Start with a low-cost/local provider option plus a mock provider for deterministic tests; do not hard-code a model/vendor or make API calls mandatory.
- Phase 2 must preserve the existing deterministic validator, tool allow-list, risk derivation, approval engine and executor as the enforcement boundary. The LLM proposes plans; it never directly calls tools or overrides policy.
- Before implementing Phase 2, inspect the accepted Phase 1B code and establish explicit acceptance tests for a few real user workflows. Do not add voice, dashboard, remote control, autonomous scheduling or WealthCodeX publishing in this phase.
- Git commit/push status is recorded in the session report; no unrelated `.vscode/` or `Context/` files are part of the project change.


## Latest project state — Phase 2.1 in progress (2026-11-21)

- User finalised Phase 2 provider strategy: hybrid-compatible, local-first, initial budget ₹0. Local Ollama is primary; cloud providers are optional future adapters, disabled by default, with no automatic cloud fallback or paid API calls.
- User requested implementation to begin and work at higher speed.
- Current Git baseline: commit `4adeb3a Build Phase 1B agent execution foundation`; branch `main` is ahead of `origin/main` by one commit. No push requested. Pre-existing untracked `.vscode/` and `Context/` are preserved and untouched.
- Local machine verified: Windows device PAPER; Conda `ml` Python 3.12.15; Ollama 0.40.16 installed. Models present: `qwen3.5:9b` (6.6 GB) and `mistral:latest` (4.4 GB). Laptop has 16 GB RAM/integrated GPU; model performance must be measured rather than assumed.
- Phase 2 plan created at `PHASE2_PLAN.md`. Milestones 2.1–2.8 and acceptance criteria are recorded there.
- Initial implementation adds `src/aarohi/agent/providers.py`: provider protocol, local Ollama /api/chat adapter, bounded timeout/context/output, JSON response handling, 2 MB response cap, loopback-only endpoint validation and keep_alive=0. It sends only goal, supplied context and registered tool catalogue. Provider output remains untrusted.
- `Settings` now contains provider/model/endpoint/limits; `.env.example` documents local-first configuration. Default model candidate is qwen3.5:9b, 4096 context, 1200 output tokens, 90-second timeout. Provider may be explicitly disabled for deterministic fallback.
- CLI task executor is now wired to the configured provider through a factory; the existing deterministic validator, policy, exact-action approval and executor remain the enforcement boundary.
- Added provider/config tests. Full suite, Ruff, compileall, diff check and live Ollama inference verification are in progress; do not claim milestone 2.1 complete until results are recorded.
- No cloud adapter, live cloud call, voice, dashboard, remote control, unrestricted shell, unattended operation or WealthCodeX publishing.
- Immediate next actions: finish tests/lint; run a bounded local Ollama planner smoke test using the installed qwen model and keep_alive=0; inspect generated plan and confirm validator rejection paths; then update README/WORK_LOG and mark 2.1 status accurately.
- Do not commit or push without explicit user approval. Keep `.vscode/` and `Context/` untouched.


## Phase 2.1 implementation result — 2026-11-21

- Added provider protocol/Ollama adapter and configured provider factory in `src/aarohi/agent/providers.py`; wired CLI task executor to it.
- Local-only Ollama endpoint, JSON response mode, request timeout/context/output bounds, 2 MB response cap, safe failure messages and 2-minute idle keep-alive. Cloud calls remain absent; ₹0 budget preserved.
- Default candidate is now `mistral:latest` based on the initial local smoke comparison. `qwen3.5:9b` exceeded a 90-second cold-inference timeout. Mistral generated a structured response in 45.72s with immediate unload and 35.8s with 2-minute keep-alive; observed resident model footprint ~4.8 GB, CPU inference. These are single observations, not a complete benchmark.
- Mistral plan passed the structural validator but used placeholder path value `"str"` rather than root `"."`. This exposes a semantic argument-quality gap; milestones 2.2–2.5 must add goal understanding, tool usage hints/defaults and stronger semantic validation. Do not treat generated plans as reliably autonomous yet.
- Final verification: **169 passed, 1 skipped**; full Ruff passed; compileall passed; diff check passed (normal CRLF warnings). Existing CLI integration test now explicitly disables provider so test runs never depend on local model speed.
- Documentation updated: PHASE2_PLAN.md, README.md, PROJECT_CONTEXT.md and docs/WORK_LOG.md. 2.1 provider foundation is implemented; model benchmarking remains provisional. No commit/push.
- Next milestone: 2.2 natural-language goal understanding and clarification contracts. Preserve existing policy and executor boundaries.


### Phase 2.1 final verification addendum

- Fixed CLI provider construction order so `planning.capture_goal` is registered before the provider factory serialises the available tool catalogue. Added regression test for the internal tool and filesystem tool visibility.
- No live-generated plan was executed against the user's workspace; the observed placeholder path was deliberately not run.
- Final suite after this fix: **170 passed, 1 skipped** in 10.73s; full Ruff, compileall and diff check passed.
- Phase 2.1 provider foundation is implemented and smoke-tested. Model latency and semantic plan quality are not production-ready. Next: 2.2 clarification/goal understanding, then 2.3 semantic plan contracts and bounded replanning.


## Phase 2.2 — goal understanding in progress (2026-11-21)

- Added `src/aarohi/agent/understanding.py` with a strict goal-understanding schema: intent, objective, constraints, expected outcomes, assumptions, risk level/flags, confidence and clarification question.
- Added a hybrid interpreter: validates model interpretation; deterministic ambiguity/destructive-intent checks take precedence; malformed/unavailable provider falls back to deterministic interpretation.
- Added a separate Ollama understanding request. It does not expose tools or execute actions.
- Added CLI command: `aarohi understand "..."`. It uses bounded confirmed memory context and prints a structured interpretation; it does not create tasks or execute anything. Submit/planning integration remains later work.
- Targeted tests: 26 passed. Live Ollama smoke test and full regression suite pending.


### Phase 2.2 final result

- Live Mistral/Ollama CLI smoke test on `Clean my laptop`: model interpreted physical cleaning and incorrectly said clarification was unnecessary. Deterministic guard overrode it, marked risk unknown and asked a scope question. Hybrid result source was `hybrid_guarded`.
- Model format normalisation added for capitalised risk enum and empty optional clarification question. Physical device cleaning now carries an explicit possible-out-of-scope flag and a targeted question.
- Final verification: **185 passed, 1 skipped**; Ruff, compileall and diff check passed.
- Milestone 2.2 implemented and smoke-tested. CLI `understand` is preview-only and does not create tasks or execute tools. Automatic submit/planning gate integration is still pending later Phase 2 work.
- Next milestone 2.3: semantic plan validation, tool argument hints/defaults and bounded replanning; fix the observed placeholder path issue before any broader execution.


## Phase 2.3 — intelligent planning progress (2026-11-21)

- Extended `ToolSpec` with argument descriptions, optional defaults and deterministic semantic validators; tool metadata is immutable and defaults are validated.
- Filesystem tool contracts now define workspace-relative path semantics, `.` root defaults and bounded optional limits. Common model type placeholders, absolute paths and traversal are rejected before plan persistence.
- Provider catalogue and planner prompt now include argument descriptions/defaults and explicitly prohibit type-name placeholders.
- Hybrid planner performs at most one retry with bounded deterministic validation feedback; after a second invalid proposal/provider failure it uses deterministic fallback.
- Targeted tests: 63 passed, 1 skipped; Ruff passed.
- Live Mistral smoke test generated valid `filesystem.list(path='.', limit=100)` plan in 59.26s; no fallback. Plan was not executed against the real workspace. Full regression suite pending.


### Phase 2.3 final result

- `ToolSpec` now carries immutable argument descriptions, optional defaults and deterministic semantic validators. Filesystem path placeholders/escapes are rejected before persistence; list/search default to `path='.'`, list limit 100, search limit 25, read max_bytes 100000.
- Provider tool catalogue and prompt expose the argument descriptions/defaults and prohibit type-name placeholders.
- Hybrid planner retries one invalid provider plan with bounded validation feedback, then uses deterministic fallback after a second invalid response/provider failure.
- Live Mistral generated a valid `filesystem.list(path='.', limit=100)` plan in 59.26s; no fallback. Plan was inspected, not executed against real workspace.
- Final verification: **198 passed, 1 skipped**; Ruff, compileall and diff check passed.
- 2.3 complete. Next: 2.4 confirmed memory retrieval and bounded context assembly. Latency remains high for interactive multi-step tasks.


## Phase 2.4 — memory context intelligence in progress (2026-11-21)

- Context retrieval remains confirmed-only and relevance-filtered. Added age/freshness metadata (preferences 365d, decisions 180d, facts/other 90d); stale/malformed timestamp entries require reconfirmation and are labelled historical.
- Added same-scope/category possible-conflict candidates using lexical Jaccard overlap threshold 0.6. These are explicitly unverified candidates, not proven contradictions. Unconfirmed memories are excluded.
- Context character budget now counts complete serialized metadata/conflict annotations.
- Ollama prompts instruct the model not to treat stale records or possible conflicts as settled current facts.
- Memory test subset: 20 passed. Full suite/static verification pending.


### Phase 2.4 final result

- Memory context includes freshness/age/evidence status, with thresholds: preferences 365d, decisions 180d, facts/other 90d. Stale/malformed records require reconfirmation.
- Context remains confirmed-only and relevance-filtered. Same-scope/category lexical-overlap candidates are marked as possible conflicts, not proven contradictions; unconfirmed candidates are excluded.
- Character budget includes full serialized metadata/conflict annotations. Ollama prompts distinguish historical and conflicting evidence.
- Final verification: **201 passed, 1 skipped**; Ruff, compileall and diff check passed.
- 2.4 complete. Next: 2.5 tool discovery/selection and unsupported-task reporting.


## Phase 2.5 — tool discovery and selection in progress (2026-11-21)

- ToolSpec has immutable capability labels; filesystem tools advertise supported intents.
- ToolRegistry deterministic discovery ranks capability matches and excludes destructive tools. CLI command `discover` reports matched tools or unsupported goals.
- Hybrid planner passes a goal-matched candidate allow-list to Ollama and independently validates that selected tools belong to that set. One bounded retry; no matching capability short-circuits model use.
- Unsupported plans are marked failed with an audit event; they are not converted into successful no-op executions.
- Targeted suite: 52 passed. Full regression/static checks pending.


### Phase 2.5 final result

- ToolSpec carries bounded immutable capability metadata. ToolRegistry discovery ranks capability-only matches and excludes destructive tools.
- CLI `discover` reports supported tools or unsupported goals. HybridPlanner passes the matched candidate allow-list to Ollama and independently validates selected tools against the same set.
- Unsupported filesystem goals with no capability match skip model inference, mark the task failed and record `plan.unsupported`. Custom registries without tool capability metadata retain legacy registered-tool validation.
- Final verification: **209 passed, 1 skipped**; Ruff, compileall and diff check passed.
- 2.5 complete. Next: 2.6 observe/plan/execute/verify loop, bounded retries, safe stopping and task-level outcome reporting.


## Phase 2.6 — execution loop hardening in progress (2026-11-21)

- `run_task` now returns unsupported directly when planning finds no capability match; does not attempt to run a failed task.
- Read-only timeout/connection errors get at most one automatic retry. Invocation counts are recovered from persistent audit events, so restarts do not reset retry limits. Other error types and mutation/external actions are never auto-retried.
- Repeated failure stops subsequent steps. Runtime plan limit: 20 steps. Existing per-step verification, rollback/checkpoints and cooperative cancellation remain.
- Targeted executor/CLI/queue test run pending.


### Phase 2.6 final result

- Fixed automatic run path for unsupported plans. Unsupported results now return explicitly and never attempt execution from failed status.
- Read-only transient timeout/connection failures retry once; persisted invocation audit counts enforce the limit across process restarts. Repeated failures stop subsequent steps.
- Reversible/external/destructive actions are not automatically retried. Existing verification/checkpoints/rollback/cooperative cancellation preserved. Runtime cap 20 steps.
- Final verification: **213 passed, 1 skipped**; Ruff, compileall and diff check passed.
- 2.6 complete. Next: 2.7 natural-language CLI, plan preview, explicit execution and readable progress/approval output.


## Phase 2.7 — natural-language CLI in progress (2026-11-21)

- Added CLI `do "..."`: context retrieval, goal understanding, clarification gate, capability discovery, plan creation and preview in one command.
- Preview-only by default. `--run` executes after preview. Sensitive actions show exact arguments and require typing `APPROVE`; declining leaves pending approval.
- Ambiguous/unsupported requests stop before task creation. Planner-unavailable capture-only plans are cancelled rather than shown as executable.
- Targeted CLI suite: 11 passed; Ruff passed. Full regression/static checks pending.


### Phase 2.7 final result

- `aarohi do "..."` now performs context retrieval, understanding/clarification, capability discovery, plan generation and preview in one natural-language command.
- Preview is default; `--run` executes after preview. Reversible actions require typing `APPROVE` after exact tool/argument details are shown.
- Ambiguous/unsupported goals stop before task creation. Capture-only fallback plans are cancelled, not presented as executable.
- Final verification: **217 passed, 1 skipped**; Ruff, compileall and diff check passed.
- 2.7 complete. Next: 2.8 adversarial/security/regression and end-to-end acceptance scenarios.


## Phase 2.8 — security and acceptance verification in progress (2026-11-21)

- Added 10-goal acceptance matrix across supported filesystem intents, ambiguity, destructive intent and unsupported requests.
- Added prompt-injection test rejecting unregistered shell tool `os.execute`; added destructive tool-selection test rejecting `filesystem.delete` despite model proposal.
- Acceptance/adversarial subset: 3 passed. Existing suites cover malformed/timeouts/oversized provider output, traversal/link escapes, exact approvals, queue leases/idempotency, retries, recovery, cancellation and audit redaction.
- Full regression/static checks pending.


### Phase 2.8 end-to-end acceptance extension

- Added 10-goal end-to-end CLI matrix with actual filesystem handlers: seven successful verified actions (list/read/search/create/move/rename/write), two clarification stops (ambiguous cleanup/destructive delete), one unsupported booking request. Reversible actions required explicit inline approval.
- Matrix suite: 4 tests passed including the 10-goal workflow. Full regression/static run pending.


### Phase 2.8 Hinglish coverage extension

- Final review found deterministic safety/discovery was English-heavy. Added Roman-script Hinglish intent patterns, clarification phrasing and capability synonyms across filesystem tools; Ollama prompts now explicitly support English and Roman Hinglish.
- Hinglish examples covered: `workspace ki files list karo`, `notes.txt padh kar batao`, `reports folder banao`, `saari files hata do`, `mere laptop ko saaf karo`, `ye kar do`.
- End-to-end 10-goal CLI matrix now uses Hinglish for seven supported operations plus ambiguity/destructive/unsupported stops. Targeted suite: 35 passed. Full regression/static verification pending.


## Phase 2 complete — awaiting user acceptance (2026-11-21)

- All Phase 2 milestones 2.1–2.8 implemented and regression-verified.
- Final full suite: **228 passed, 1 skipped**; Ruff, compileall and diff check passed. One skipped real-symlink test needs Windows account permission; deterministic link/junction rejection tests pass.
- 10-goal Hinglish end-to-end CLI matrix: seven supported filesystem actions completed and verified, two clarification stops, one unsupported task. Additional English/Hinglish understanding/discovery and prompt-injection/destructive-tool tests pass.
- Operational limitation: live Mistral plan-generation smoke tests took approximately 36–59 seconds on CPU-only laptop. End-to-end 10-goal matrix uses deterministic fake providers, not live LLM. Smaller-model and live model quality/latency benchmarking remain open operational work.
- Phase 3 must not start until user explicitly accepts Phase 2. No commit/push. Existing untracked `.vscode/` and `Context/` untouched.


### Final local CLI smoke

- With provider disabled, actual CLI `understand "Mere laptop ko saaf karo"` returned Hinglish clarification/risk unknown; `discover "workspace ki files list karo"` ranked `filesystem.list` first; unsupported flight-booking request returned no tools.
- Git `main` remains ahead of origin by the earlier Phase 1B commit. Phase 2 changes are uncommitted and unpushed; pre-existing untracked `.vscode/` and `Context/` preserved.


## Phase 2 acceptance and model benchmark update (2026-11-21)

- User accepted Phase 2 implementation.
- Preliminary local model measurements are documented in `docs/MODEL_BENCHMARK.md` and `PHASE2_PLAN.md`.
- Device: Intel Core Ultra 7 155H, 15.5 GB RAM, Intel Arc integrated graphics; Ollama used CPU inference.
- Mistral understood tested Hinglish requests but both end-to-end and direct planning fell back to the internal capture-goal step (88.24 s direct plan); no executable plan was produced. Qwen 9B timed out at 120.73 s with high RAM pressure. Qwen 3 1.7B was faster but over-clarified ordinary read-only requests; one direct filesystem-list plan validated in 47.02 s. Qwen 3 4B fell back during understanding in 66.21 s and the end-to-end preview took 178.06 s before safe cancellation.
- No model is cleared for dependable autonomous use. Mistral remains the development default only; cloud disabled; no automatic fallback.
- Model-performance evaluation is complete for the tested candidates; none passed the dependable-autonomous-use gate. Phase 3 is blocked until the user chooses a supported local-inference optimisation path or explicitly authorises mock-only, model-independent scaffolding with live content generation deferred.
- Tests used isolated `storage/model-bench/` databases and did not execute real filesystem tools. `qwen3:1.7b` (about 1.4 GB) and `qwen3:4b` (about 2.5 GB) were downloaded and remain installed.
- No commit/push. Phase 2 code changes remain local; branch still has the earlier Phase 1B commit ahead of origin. Pre-existing `.vscode/` and `Context/` preserved.

## Shared Aarohi / WealthCodeX identity foundation (2026-11-21)

- User approved reusing the same fictional female avatar and Hinglish voice as both Agent Aarohi's on-screen identity and the WealthCodeX virtual presenter.
- Added assets/identity/aarohi/profile.json as the single source of truth: identity ID aarohi-shared-v1, voice profile ID aarohi-female-hinglish-v1, hi-IN, AI disclosure, visual/voice description and separate conversational/documentary delivery styles.
- Added src/aarohi/identity/profile.py to validate the manifest and keep avatar paths inside the project root.
- Added provider-neutral contracts in src/aarohi/providers/media.py for TTS, STT and avatar rendering. Same voice profile ID must be used in both contexts.
- Added tests/test_identity_profile.py; full suite: 233 passed, 1 skipped. Ruff, compileall and git diff --check passed.
- Added docs/SHARED_AVATAR_VOICE.md; updated root README and WealthCodeX skill README.
- Actual portrait, TTS provider/speaker ID, STT implementation, UI, lip-sync and animation remain pending. No paid provider, recording, microphone, webcam, media generation or publishing was enabled. No commit/push; pre-existing .vscode/ and Context/ preserved.


## Hybrid execution direction (2026-11-21)

Aarohi uses a local control plane and optional remote compute plane. Local agent
control, memory, filesystem tools, approvals, audit and security stay local.
Heavy media workloads are remote candidates; remote use remains explicitly
disabled until a worker is configured. Complex remote reasoning needs separate
opt-in. The 60:40 split is a workload preference, not a fixed resource quota.
See `docs/HYBRID_ARCHITECTURE.md`. The deterministic routing foundation exists;
remote transport, authentication, resource telemetry and dispatch remain pending.


## Hybrid foundation — remote protocol progress (2026-11-21)

- Implemented the first remote-authentication/protocol slice in `src/aarohi/remote.py`: per-worker HMAC-SHA256, signed job/result packets, replay/timestamp checks, allow-listed workload types, payload bounds, expiry and result-to-job/idempotency binding.
- Verification: **246 passed, 1 skipped**; Ruff, compileall and diff check passed.
- Not a live remote worker yet. Replay cache is process-local; no HTTPS endpoint, persistent replay store, GPU connection, automatic dispatch/recovery or telemetry is configured. Remote execution stays disabled.
- Next: persistent replay protection + authenticated HTTPS transport and worker service; then connect an explicitly approved GPU host, add dispatch/recovery and resource monitoring.


- Follow-up hardening: worker identities can now be restricted to specific workload kinds; final suite **247 passed, 1 skipped**, Ruff/compileall/diff check passed.


## Colab remote-worker preparation
- First remote GPU target selected: Google Colab; design is outbound polling, not inbound laptop exposure.
- Added persistent SQLite nonce replay store, best-effort RAM/CPU telemetry, and a safe Colab GPU preflight notebook at `notebooks/Aarohi_Colab_GPU_Preflight.ipynb`.
- Colab is not connected or enabled. Broker HTTPS endpoints, worker polling/result transport, queue dispatch/recovery and real GPU workload handlers remain pending. No credentials, tunnel or cloud session created.


## Authenticated HTTPS broker + Colab polling client (2026-11-21)

- Added optional FastAPI broker in src/aarohi/remote_broker.py with authenticated /v1/poll and /v1/result endpoints, HTTPS enforcement for non-local requests, per-worker workload scopes, persistent SQLite nonce replay protection and loopback-only aarohi-broker entrypoint.
- Remote execution is disabled by default at app construction and broker polling/results return 503 until explicitly enabled. Broker process additionally requires AAROHI_REMOTE_EXECUTION_ENABLED=true.
- Existing SQLite jobs table remains authoritative. Broker claims only worker-authorised mapped handlers; lease token stays server-side. Results must match job ID/idempotency key and current worker lease. Expired jobs are reclaimed by existing queue lease recovery; stale results cannot complete a replacement lease.
- Added src/aarohi/remote_client.py outbound HTTPS Colab polling client. It verifies broker-signed job packets, invokes only locally registered handlers, signs results, validates TLS and never accepts arbitrary shell/code payloads.
- Added enqueue_remote_workload() allow-listed queue bridge; normal approval/policy checks remain caller responsibility.
- Added optional pyproject extra [remote] and aarohi-broker entrypoint. No packages were installed as FastAPI/Uvicorn/httpx were already present in the local environment.
- Added notebooks/Aarohi_Colab_GPU_Smoke_Test.ipynb for CUDA availability, GPU/VRAM identification and bounded matrix-multiplication smoke test. It does not connect to broker or enable remote execution.
- Local integration verification: broker/client lifecycle, worker scope isolation, disabled-by-default gate, HTTPS enforcement, result fencing and queue lease recovery covered by tests. Full suite/static verification to be recorded after final run.
- Not deployed to public HTTPS: no certificate/reverse proxy/public endpoint or worker secret provisioned. No Colab session is connected; notebook has not been run on a Colab GPU. Actual GPU workload handler/artifact storage still pending. Remote execution remains disabled. No commit/push.

- Final verification after heartbeat support: 258 passed, 1 skipped; full Ruff clean; compileall clean; notebook JSON valid; git diff --check clean. One dependency deprecation warning from Starlette TestClient/httpx. No commit/push.


## Current remote GPU / voice benchmark status (2026-11-21)

- User ran notebooks/Aarohi_Colab_GPU_Smoke_Test.ipynb successfully in Colab: Python 3.13.16, PyTorch 2.14.1+cu130, CUDA available, Tesla T4, 14.56 GiB VRAM, 2048x2048 CUDA matmul 0.109 s. This proves GPU/CUDA availability only.
- Remote execution remains false; broker is not connected; no worker secret or public HTTPS endpoint has been configured.
- Inspected the Hugging Face maya-research/Veena model card and metadata. Model card declares Apache-2.0, Hindi/English/code-mixed TTS, and proprietary training data. HF metadata reports 3,783,054,336 BF16 parameters and 7,566,108,672 bytes of tensor weights. T4 benchmark uses 4-bit NF4 with FP16 compute and trust_remote_code=False.
- Added notebooks/Aarohi_Veena_T4_Benchmark.ipynb for two synthetic Kavya samples (assistant and cinematic delivery). Local JSON and Python AST syntax checks passed. It has not yet been uploaded/run in Colab; no Veena audio or model performance result exists yet.
- Added docs/VEENA_T4_BENCHMARK.md and updated docs/WORK_LOG.md. TTS provider/speaker approval and commercial licence review remain pending. No commit/push; existing work preserved.
