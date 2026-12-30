# Agent Aarohi

Aarohi is a modular, local-first personal AI agent. WealthCodeX is its first specialist skill, not the entire product.

## Runtime
- Windows; Python 3.12 target
- Modular monolith with SQLite persistence
- CLI-first; explicitly registered tools
- Deterministic permission policy outside any language model
- No unrestricted shell tool, automatic publishing or unattended scheduling

## Setup
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m aarohi init-db
python -m aarohi about
python -m pytest
```

Set AAROHI_HOME to choose the directory containing the storage folder. In a source checkout, the repository root is the default regardless of the shell's current directory; set AAROHI_HOME explicitly for installed deployments.

## Memory management
```powershell
python -c "from aarohi.cli import main; main(['memory', 'list'])"
python -c "from aarohi.cli import main; main(['memory', 'search', 'WealthCodeX'])"
python -c "from aarohi.cli import main; main(['memory', 'update', '<MEMORY_ID>', '--content', 'Corrected text'])"
python -c "from aarohi.cli import main; main(['memory', 'archive', '<MEMORY_ID>'])"
python -c "from aarohi.cli import main; main(['memory', 'forget', '<MEMORY_ID>'])"
```

See docs/memory-privacy.md before storing personal information. The database is not encrypted; credential detection is best-effort. Forget requires exact confirmation and also scrubs the memory ID from task-context snapshots in the live database.

## Database operations
```powershell
python -c "from aarohi.cli import main; main(['db', 'check'])"
python -c "from aarohi.cli import main; main(['db', 'backup', 'storage/backups/aarohi.db'])"
python -c "from aarohi.cli import main; main(['db', 'restore', 'storage/backups/aarohi.db', '--yes'])"
```

Read docs/database-operations.md before restoring. Stop Aarohi before restore; --yes confirms replacement of the configured database.

## Persistent job queue
```powershell
python -c "from aarohi.cli import main; main(['queue', 'enqueue', 'wealthcodex.research', '--idempotency-key', 'research-2026-11-20'])"
python -c "from aarohi.cli import main; main(['queue', 'list'])"
```

The SQLite queue supports atomic claims, expiring leases, crash recovery, exponential retry backoff, max attempts, idempotency keys and audit events. Workers execute only explicitly registered application handlers. Delivery is at-least-once: handlers with side effects must be idempotent. The CLI does not start an unattended worker. See docs/job-queue.md.

## Persistent scheduler
The SQLite scheduler supports one-shot and fixed-interval schedules, cancellation, duplicate-safe enqueueing and missed-interval skipping. Use timezone-aware timestamps. `run-due` only enqueues jobs; it does not execute them. No background service or Windows Task Scheduler registration is enabled. See docs/scheduler.md.

## Agent planning, approvals and workspace tools
Aarohi has a versioned hybrid-planner contract with deterministic fallback and independent validation against registered tool argument schemas. Its first filesystem tool registry is confined to a configured workspace (`AAROHI_WORKSPACE`, default `AAROHI_HOME/workspace`). It supports bounded list/read/search and guarded mutation handlers. Path traversal, absolute paths, alternate data streams, reserved Windows device names and existing links/junctions are rejected.

Phase 1B now includes exact-action approvals, a sequential executor, bounded checkpoints/rollback, postcondition verification, queue integration and audit/CLI controls. Reversible/external actions pause for explicit approval; destructive actions remain denied. Existing-file replacement and delete remain disabled. See docs/hybrid-planner.md, docs/filesystem-tools.md and docs/approval-and-execution.md.

## Current capability
Aarohi has a permissioned execution foundation with workspace-confined filesystem tools, exact-action approvals, sequential execution, checkpoints, verification, recovery and audit history. Phase 2 is in progress: the local-first Ollama provider adapter is integrated with the existing deterministic plan validator and has passed an initial live smoke test. The default local model candidate is configurable; no cloud provider or paid API fallback is enabled. The `understand` command interprets a goal, identifies constraints and risk, and asks for clarification when the request is ambiguous or destructive. The `do` command now combines understanding, capability discovery, validated planning and a no-execution-by-default plan preview; `do --run` starts execution and requests explicit approval for sensitive actions. No arbitrary shell execution, unrestricted Windows access, unattended worker or autonomous publishing is enabled.

See [PHASE2_PLAN.md](PHASE2_PLAN.md) for the current implementation roadmap and provider settings in .env.example for local configuration.

## CLI quick start
```powershell
python -m aarohi do "Clean my laptop"
python -m aarohi do "List files in the configured workspace"
python -m aarohi do "Create a folder in the workspace" --run
python -m aarohi discover "List files in the configured workspace"
python -m aarohi understand "List files in the configured workspace"
python -m aarohi submit "Inspect the workspace"
python -m aarohi plan TASK_ID
python -m aarohi run TASK_ID
python -m aarohi show TASK_ID
python -m aarohi approvals list
python -m aarohi approvals show APPROVAL_ID
python -m aarohi approvals approve APPROVAL_ID
python -m aarohi resume TASK_ID
python -m aarohi audit TASK_ID
```

The installed launcher may be blocked by Windows Application Control. The verified alternative is:
`python -c "from aarohi.cli import main; raise SystemExit(main(['about']))"`

## Shared identity
Aarohi and the WealthCodeX virtual presenter are designed to share one fictional female identity and one stable Hinglish voice profile. The validated identity manifest is assets/identity/aarohi/profile.json; provider-neutral TTS, STT and avatar-renderer contracts are in src/aarohi/providers/media.py. Actual portrait, voice provider, speaker ID and interactive UI are still pending. See docs/SHARED_AVATAR_VOICE.md.

## Next
Phase 1, Phase 1B and Phase 2 implementation are accepted. Model-performance testing found no local model cleared for dependable autonomous use. Shared identity scaffolding is in place; actual media generation remains disabled until the portrait and licensed voice provider are selected. External publishing remains disabled until its quality and policy gates pass.


## Operations and diagnostics
```powershell
python -c "from aarohi.cli import main; raise SystemExit(main(['health']))"
```

Health checks SQLite integrity/schema/foreign keys and reports queue and enabled-schedule counts. It does not claim an AI executor or background worker is running. CLI handled errors return non-zero exit codes. See docs/operations.md for worker supervision, error behaviour and audit/privacy boundaries.

## Local dashboard

Use the Python 3.12 `ml` environment from the repository root. Start the local workspace with

```powershell
conda activate ml
python -m aarohi ui --open
```

The dashboard binds to `127.0.0.1:8765`. Use `--port 8766` to choose another port. Press Ctrl+C to stop it. The Overview shows workspace counts, Studio runs editorial checks and creates labelled silent previews, and Agent tasks supports plan review, execution and exact-action approvals. Demo mode works without network access. Live research uses Google News and the configured local Ollama model. FFmpeg must be on PATH for video previews.

Voice is pending. The dashboard makes no speech API requests and cannot publish. Live research can be quarantined when source evidence is insufficient. Preview captions use estimated timing and require review.

To run the editorial and silent preview flow from the CLI, use

```powershell
python -m aarohi wcx produce --category gaming --output storage/production_drafts/daily-01
```

The output directory must be new. A successful preview includes `video.mp4`, `captions.srt` and `manifest.json`. A blocked run reports its reasons.
