# Phase 1B — Agent execution foundation

Architecture is locked: hybrid planner, step-by-step execution, configured-workspace-only tools and explicit approval for sensitive actions. Core principle: Aarohi may think flexibly, but must act predictably within deterministic security boundaries.

## Milestones

- [x] 1B.1 Task state machine and database migration — implemented, verified and explicitly accepted.
- [x] 1B.2 Structured planning contracts and hybrid planner — implemented, verified and explicitly accepted on 2026-11-21.
- [x] 1B.3 Tool contracts, registry hardening and configured-workspace filesystem tools — implemented, verified and explicitly accepted on 2026-11-21.
- [x] 1B.4 Exact-action approval engine — implemented and covered by binding, expiry, rejection, tamper and concurrent-consumption tests.
- [x] 1B.5 Sequential executor and persistent queue integration — implemented; one step at a time; restricted handler/task claims; no arbitrary shell.
- [x] 1B.6 Postcondition verification, checkpoints, compensation and crash recovery — implemented for supported reversible filesystem operations.
- [x] 1B.7 Audit lifecycle and CLI controls — implemented; task, approval, tool, verification, rollback and failure inspection available.
- [x] 1B.8 Final end-to-end, security, failure-injection, packaging and fresh-copy acceptance — verified on Python 3.12.15; 157 passed, 1 skipped; clean-copy tests and wheel install passed.

## 1B.4 — Exact-action approval

- [x] Persist approval requests and decisions in SQLite schema v6.
- [x] Bind each request to task ID, step ID, tool, canonical arguments, registered risk and SHA-256 action digest.
- [x] Bound expiry (30 seconds–24 hours; default 15 minutes).
- [x] Support pending, approved, rejected, consumed, expired and invalidated states.
- [x] Atomic one-time consumption with exact-action and current-step validation.
- [x] Reject destructive and read-only approval requests.
- [x] Fail task/step on rejection, expiry or invalidation.
- [x] Tests cover argument changes, wrong task, expiry, rejection, replay and concurrent consumption.

## 1B.5 — Sequential execution

- [x] Persist validated plan versions and structured task steps.
- [x] Keep prior plan versions and approval/audit history.
- [x] Derive risk from the registered ToolSpec, never from provider output.
- [x] Execute registered read tools automatically.
- [x] Pause reversible/external steps and resume only after exact approval.
- [x] Run task execution through the persistent queue.
- [x] Restrict CLI worker to the exact handler and task ID.
- [x] Prevent more than one active execution job per task.
- [x] Recover planning after interruption; failed tasks require explicit replanning.
- [x] No arbitrary shell, unrestricted OS access or unattended worker.

## 1B.6 — Verification and recovery

- [x] Persist pre-mutation checkpoints before supported filesystem mutations.
- [x] Verify actual filesystem postconditions after handlers.
- [x] Compensate create-folder, move/rename and new-file creation.
- [x] Refuse rollback if the item changed, destination/source is occupied, or a directory is non-empty.
- [x] Recover a mutation after side effect but before result persistence by verifying the postcondition.
- [x] Fail closed when checkpoint state is ambiguous; require manual review.
- [x] Existing-file replacement and deletion remain disabled.
- [x] Tests cover rollback, altered-file protection, successful crash recovery and uncertain interrupted mutations.

## 1B.7 — Audit and CLI

- [x] Audit plan creation, task/step transitions, approvals, tool invocations, checkpoints, verification, rollback and failures.
- [x] Redact audit details; persist action digests instead of copying complete tool arguments into invocation events.
- [x] Reject detected secret-bearing plan arguments before task-step persistence.
- [x] Add plan, run, resume, cancel, tools, approvals list/show/approve/reject and audit commands.
- [x] Expose persisted step arguments, risk, outcomes, verification and errors through task inspection.
- [x] Health distinguishes manual task execution from autonomous execution.

## 1B.8 — Final acceptance criteria

- [x] Task and step lifecycle transitions remain enforced in Python and SQLite.
- [x] Planner proposals independently validated against registered tool schemas.
- [x] Tool allow-list, workspace boundaries and argument contracts tested.
- [x] Exact-action approval tamper, expiry, rejection, replay and race tests pass.
- [x] Sequential execution and queue isolation tests pass.
- [x] Checkpoint, rollback and restart-recovery tests pass.
- [x] Audit redaction and CLI integration tests pass.
- [x] Full Python 3.12 suite: 157 passed, 1 skipped; full Ruff passed; compileall passed; git diff --check passed.
- [x] Fresh-copy suite: 157 passed, 1 skipped; wheel built and installed from the copy; installed CLI health passed.
- [x] Actual local database backed up before v5→v6 migration; live DB and backup both pass integrity/foreign-key health checks.
- [ ] User reviews and accepts Phase 1B.4–1B.8.

## Overall safety boundaries

- READ is automatic.
- REVERSIBLE and EXTERNAL require exact, expiring, one-time approval.
- DESTRUCTIVE is denied even if approval is requested.
- Tool registry is an allow-list of trusted handlers, not an arbitrary execution interface.
- Workspace confinement is application-level, not a Windows OS sandbox; TOCTOU races from other local processes remain a limitation.
- Queue delivery is at-least-once. Side-effecting handlers must be idempotent and independently verified.
- SQLite and its audit records are plaintext and not tamper-proof.
- Cancellation is cooperative; an in-flight synchronous handler may finish its current step.
- No live LLM provider is configured. The default deterministic planner captures a goal only; the CLI does not yet decompose arbitrary natural-language goals into useful tool plans.
- No voice, dashboard, remote control, multi-agent, shell access, unattended publishing or WealthCodeX automation is included in Phase 1B.
