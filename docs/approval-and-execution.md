# Approval and sequential execution (Phase 1B.4–1B.7)

## Approval contract

Every approval is stored in SQLite and bound to:

- Task ID and task-step ID
- Registered tool name
- Canonical JSON arguments
- Risk classification derived from the registered ToolSpec
- SHA-256 digest of the complete action
- Creation and expiry timestamps

Only REVERSIBLE and EXTERNAL actions can request approval. READ is automatic. DESTRUCTIVE is denied even if someone attempts to approve it.

Approval states: pending, approved, rejected, consumed, expired and invalidated. An approval can be consumed exactly once. Consumption checks the task, step, tool, risk, arguments, digest, persisted step and expiry in one SQLite transaction. A changed action cannot reuse the previous approval.

Default approval lifetime is 15 minutes (configurable through the ApprovalManager API, bounded to 30 seconds–24 hours). Rejection, expiry or invalidation fails the active task/step; a new plan requires an explicit plan command.

The approval record is an integrity check within the application, not a cryptographic signature against an attacker who can modify the SQLite database. The local database and audit log are not tamper-proof or encrypted.

## Execution lifecycle

- `aarohi submit "goal"` stores a planned task.
- `aarohi plan TASK_ID` creates and persists a validated plan.
- `aarohi run TASK_ID` enqueues a task-specific persistent job and processes only that task's registered execution handler.
- Read-only tools execute automatically.
- A reversible/external tool pauses the task and returns an approval ID plus the exact tool, risk and arguments.
- Inspect with `aarohi approvals show APPROVAL_ID`; approve with `aarohi approvals approve APPROVAL_ID`.
- Continue with `aarohi resume TASK_ID`.
- Reject with `aarohi approvals reject APPROVAL_ID`.
- Inspect with `aarohi show TASK_ID`, `aarohi tasks`, `aarohi approvals list` and `aarohi audit TASK_ID`.
- Cancel with `aarohi cancel TASK_ID`.

The queue has a unique active-task index. The CLI worker is restricted to the exact `agent.execute_task` handler and task ID; unrelated queued application jobs are not claimed or failed by this worker.

## Checkpoints and recovery

Supported reversible mutations are intentionally narrow:

- Create folder: remember that the path did not exist, then persist post-operation identity; rollback removes it only if that identity still matches and it remains empty.
- Move/rename: record source/destination and a pre-operation identity snapshot; rollback moves the item back only if the original path is free and the destination identity is unchanged.
- Create new file: record expected content SHA-256 and post-operation identity; rollback removes it only if ownership identity and content still match.

Existing-file replacement is still disabled. Delete remains denied. Rollback is compensation, not a universal transaction: a changed item, non-empty directory, occupied source or uncertain state is left untouched and reported for manual review.

Before a mutation, the pre-checkpoint is persisted. After a new folder/file handler reports success, the executor captures and persists a post-operation identity before marking the step complete. Move/rename operations are checked against the source identity captured before the move. If a process stops after the side effect and after the required identity evidence is durable but before result persistence, a later run verifies the postcondition and records recovery rather than repeating the operation. If a process stops before ownership evidence is durable, or a checkpoint cannot establish what happened, execution fails closed for manual review.

Queue delivery remains at-least-once. The active-task uniqueness constraint and persisted step state reduce duplicates, but external side effects still require idempotency and independent verification.

Cancellation is cooperative. It prevents later steps and invalidates pending approvals; a currently executing synchronous handler cannot be forcibly interrupted and may finish its current step.

## Audit and privacy

Audit events cover plan creation, task/step state transitions, approval request/decision/consumption, checkpoint creation, tool invocation start/completion, verification, rollback and failures. Tool audit events use an action digest instead of copying full arguments. Stored plan arguments are rejected when common secret redaction detects sensitive material. This detection is best-effort, not a guarantee.

Use `aarohi audit TASK_ID` to inspect events. SQLite audit data is plaintext and not tamper-proof. Do not store credentials, tokens, personal secrets or regulated data in task goals, file contents, memory or tool arguments.

## Current planner limitation

No live LLM provider is configured. The built-in deterministic fallback only captures the goal for later planning. The execution engine accepts a replaceable provider through its Python API and validates its output independently, but this CLI build does not install or configure a live provider. Therefore a normal CLI task currently demonstrates safe intake and lifecycle, not general-purpose natural-language task decomposition.

No unattended worker, scheduler daemon, shell tool, Windows-wide access or WealthCodeX publishing is enabled.
