# Agent Aarohi — Locked Product Decisions

**Status:** Locked baseline  
**Date:** 2026-11-24  
**Workspace:** `C:\PROJECTS\Agent Aarohi`  
**Repository:** `https://github.com/open-himanshu/agent-aarohi.git`

This document records the approved product direction. It does not claim that future milestones are already implemented.

## 1. Product definition

- **Agent Aarohi** is the product: a general-purpose, local-first AI agent.
- **WealthCodeX** is Aarohi's first specialist skill, not the whole product.
- The primary user experience must converge on: give Aarohi one goal, run one command, and let Aarohi plan, execute, verify, recover where safe, and report.
- The user should not have to manually prompt every internal development or production step.
- Aarohi may make ordinary reversible implementation decisions independently, but must respect its permission policy.

## 2. Working-first engineering rules

- Preserve and extend the existing repository. Do not rewrite working modules for architectural fashion.
- Keep a modular monolith; no microservices or multi-agent framework for the initial product.
- Keep SQLite as the initial database.
- Keep the CLI as the first interface. A graphical dashboard is later.
- Use Python 3.12 on Windows. Verify the active interpreter before running project commands.
- Prefer free/open-source and low-cost dependencies.
- Add a dependency only when a concrete feature requires it.
- Every milestone must deliver runnable functionality, automated tests, and an updated work log.
- No fake providers, placeholder success, fabricated analytics, or unverified claims.
- Do not register unattended schedules until the worker, retry/recovery path, monitoring and shutdown behaviour are tested.

## 3. One-command experience

### Current supported interaction

- Preview a goal: `python -m aarohi do "YOUR GOAL"`
- Execute a supported goal: `python -m aarohi do "YOUR GOAL" --run`

These commands use the currently implemented agent workflow and its registered tools. They do not yet create videos or publish social posts.

### Target WealthCodeX interaction

The intended production experience is one command:

```powershell
python -m aarohi run wealthcodex daily
```

This is a **target interface, not a claim of current functionality**. Implement it only after the complete WealthCodeX pipeline is built and acceptance-tested. It should resume safe interrupted work, avoid duplicate posts, and return a truthful report. Missing credentials, unsupported platform permissions, ambiguous facts, failed quality checks, or unavailable providers must stop/quarantine the affected job rather than pretend success.

## 4. Aarohi agent core — retain

Retain the existing tested foundation:
- Goal understanding and bounded planning.
- Registered tool discovery and argument validation.
- Deterministic risk and permission policy outside the LLM.
- Exact-action approvals for sensitive/reversible actions.
- Sequential execution, postcondition verification and bounded retries.
- SQLite task history, memory, audit events and checkpoints.
- Workspace-confined filesystem tools.
- Local-first, replaceable model-provider interface.

Do not add unrestricted shell access, unrestricted Windows filesystem access, or a multi-agent architecture. LLM output is untrusted input and cannot grant itself permissions.

## 5. WealthCodeX — locked content requirements

- Language: Hinglish (Roman script).
- Format: vertical short-form video, 45–60 seconds.
- Visual identity: cinematic documentary.
- Frequency target: one new video daily, only when all quality gates pass.
- Content mix: 50% gaming industry/economics, 30% AI/emerging technology, 20% business/innovation.
- One master video with separate platform metadata and publishing jobs.
- Target platforms: YouTube, Instagram, Facebook, X, TikTok and LinkedIn, subject to official API availability, account eligibility and permissions.
- One consistent fictional female virtual presenter and female Hinglish voice.
- Disclose that the presenter is virtual/AI-generated. Never imitate a real person's face or voice without permission.
- Preserve research sources, factual claim evidence, asset provenance and licensing evidence.
- A failed factual, technical, quality, copyright or platform-policy check means quarantine; never force publication to meet the daily target.

## 6. Growth Intelligence — required product capability

Growth Intelligence is a required part of WealthCodeX, not an optional future nice-to-have. Implement it after the first publishing adapter can retrieve real analytics.

### Data collection
- Store timestamped metric snapshots per platform post in SQLite.
- Collect at approximately 24 hours, 72 hours and 7 days after publication, subject to API access and rate limits.
- Store only metrics actually returned by authorised platform APIs.
- Represent unavailable/not-authorised metrics as unavailable/null, never as zero.
- Keep platform metrics separate; do not compare unlike metrics as if they were equivalent.

### Analysis
Analyse, where data is available:
- Reach, impressions and views.
- Click-through rate where the platform exposes it.
- Average view duration, retention and completion.
- Likes, comments, shares, saves and follows/subscribers gained.
- Traffic sources and audience response.
- Topic, hook, script structure, duration, pacing, subtitles, voice, presenter use, visual format and publishing time.

### Learning loop
1. Capture the video's content features and source metadata at production time.
2. Collect real platform analytics snapshots.
3. Compare performance against relevant videos on the same platform and comparable formats.
4. Produce an evidence-linked report: what worked, what underperformed, confidence and data limitations.
5. Recommend a small number of specific changes for future videos.
6. Apply low-risk, brand-consistent improvements to future drafts.
7. Track experiments and outcomes; retain historical data.

Do not declare a permanent strategy from one video. Account for sample size, audience size, distribution differences and platform-specific definitions. Distinguish correlation from causation. Change one major variable at a time where practical. Never optimise reach at the expense of factual accuracy, originality, audience trust or platform policy.

### Reporting
Provide per-video reports and channel/platform trend summaries. Competitor analysis is limited to publicly available information; never imply access to private competitor analytics.

## 7. Publishing and autonomy safety

- Use official platform APIs and authorised account scopes only.
- Keep platform adapters independent.
- Keep credentials in environment/OS secret storage, never source code, SQLite task payloads or logs.
- Enforce duplicate-upload protection and idempotency.
- Publishing is disabled until each adapter's permissions and quality/policy gates are verified.
- Shadow-mode testing precedes unattended publishing.
- High-impact account changes and purchases require explicit user approval.
- Failed or uncertain external actions must be reconciled before retrying.

## 8. Simplified implementation order

1. **Stabilise existing Aarohi core:** audit current changes, resolve environment consistency, preserve tests and establish a clean milestone baseline.
2. **WealthCodeX editorial workflow:** topic discovery, source-backed research, fact checks and original Hinglish scripts.
3. **Media production:** presenter identity, licensed voice, visuals, subtitles, FFmpeg rendering and local preview.
4. **Quality gate:** factual, duration, audio/video, subtitle, provenance, licensing and policy checks; quarantine failures.
5. **YouTube adapter:** upload, metadata, duplicate protection, status reconciliation and authorised analytics.
6. **Growth Intelligence v1:** timestamped analytics, reports and evidence-based recommendations.
7. **Other platform adapters:** Instagram/Facebook, then X/TikTok/LinkedIn according to API access.
8. **Daily autonomous operation:** persistent worker, scheduler, retries, monitoring, backup/recovery and one-command run.
9. **Dashboard:** only after the CLI workflow and data model are stable.

Do not build the dashboard, microservices, marketplace, advanced multi-agent system or always-on local inference before the production workflow needs them.

## 9. Provider and hardware constraints

- Local Ollama remains the initial optional inference route; it runs on demand, not as an assumed 24/7 service.
- Current benchmark notes do not establish a model as reliable for unattended production planning. Keep model selection provisional and retain deterministic validation.
- No automatic paid/cloud fallback. Any cloud provider requires explicit opt-in and budget approval.
- Heavy media/model workloads may use an authorised Colab or external GPU workflow, but the local orchestration remains Windows-compatible.
- Voice/avatar providers must be replaceable and their licences/usage rights recorded.

## 10. Definition of done for every milestone

A milestone is complete only when:
- The feature exists in code, not just documentation.
- Tests cover success, failure, permissions and recovery paths relevant to the feature.
- Tests run under the supported Python 3.12 environment.
- Ruff, compile checks and diff checks pass where applicable.
- A real smoke test is performed when external services or media are involved.
- Documentation and `docs/WORK_LOG.md` report exact results and limitations.
- No secret or user data is accidentally committed.
- The user receives the exact current run command and known blockers.

## 11. Current repository caution

At lock time, the local repository has substantial uncommitted modifications and untracked files. Preserve them. Do not reset, clean, overwrite, force-push, or create a commit until the complete diff has been reviewed and the user approves a safe checkpoint.

The Python 3.12.15 Conda environment at `C:\Users\himan\miniconda3\envs\ml\python.exe` was used for the latest full test run: **258 passed, 1 skipped, 1 warning**. The system-default `python` resolved to Python 3.13.16, which is outside the project's declared `>=3.12,<3.13` range. Use the verified Python 3.12 environment for project validation until environment selection is corrected.

---

**Change control:** Any change to product identity, core safety boundaries, content format, content mix, target platforms, presenter identity, growth-learning requirements, or the one-command operating goal requires explicit user approval. Implementation details may evolve if they preserve these locked outcomes and pass tests.
