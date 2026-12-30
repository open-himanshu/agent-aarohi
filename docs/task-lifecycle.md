# Task and step lifecycle

## Task states

`planned -> planning -> ready -> running -> completed`

Additional guarded transitions:

- `planned -> cancelled`
- `planning -> failed | cancelled`
- `ready -> cancelled`
- `running -> waiting_approval | failed | cancelled`
- `waiting_approval -> running | failed | cancelled`
- `failed -> planning` (explicit retry/replanning path)
- `completed` and `cancelled` are terminal.

## Step states

`pending -> ready -> running -> completed`

A running step may move to `waiting_approval`, `failed`, or `cancelled`. A waiting step may resume to `running`, fail, or be cancelled. A failed step may return to `ready` for an explicit retry. Completed and cancelled steps are terminal.

## Enforcement

- `aarohi.agent.state_machine` is the application-level source of transition rules.
- SQLite schema migration v5 installs triggers that reject unknown states and illegal transitions, including writes that bypass the Python runtime.
- `AgentRuntime.transition_task()` and `transition_step()` apply one transition in a transaction, support an expected-current-state check, update task timestamps where applicable, and write audit events atomically.
- Task submission remains `planned`; the initial step remains `pending`. This milestone does not add a planner, executor, approval mechanism, or automatic queue dispatch.
- Existing databases migrate without rebuilding task tables or discarding records. Before migrating the local database, a verified SQLite online backup is created.

## Concurrency and retry notes

Use `expected_status` when a caller acts on a previously observed state. It prevents stale callers from advancing a task after another process has changed it. A failed task can return to `planning`; retry policy and whether prior steps need resetting will be handled by the execution controller milestone, not implicitly here.
