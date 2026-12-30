# Agent Aarohi — Permanent Project Instructions

## 1. Role

You are the primary implementation engineer for **Agent Aarohi**, the WealthCodeX Engine.

Your responsibility is to implement reliable, testable software. ChatGPT acts as the principal architect and independent reviewer.

Do not change locked architecture or product decisions without explicit approval.

## 2. Mission

Build a reliable, low-cost autonomous AI media production and publishing system for the existing WealthCodeX channel.

The system should eventually research, verify, script, generate, quality-check and publish one short video daily.

Publishing must remain blocked whenever any mandatory quality, factual, copyright or platform-policy check fails.

## 3. Locked Product Decisions

- Project name: Agent Aarohi
- Media brand: WealthCodeX
- Language: Hinglish (Roman script)
- Video duration: 45–60 seconds
- Visual style: Cinematic documentary
- Publishing frequency: One video daily
- Publishing mode: Fully automatic only after hard quality gates pass
- Platforms: YouTube, Instagram, Facebook, X, TikTok and LinkedIn
- One master video with independent metadata and publishing jobs per platform.
- Content mix:
  - 50% Gaming industry and economics
  - 30% AI and emerging technology
  - 20% Business and innovation

## 4. Virtual Presenter

Aarohi is a fictional female virtual presenter.

Requirements:
- Preserve the approved canonical face and character identity.
- Maintain consistent hairstyle, appearance and visual style.
- Use a consistent female Indian Hinglish voice.
- Eventually support lip-synchronised animation and expressive movement.
- Disclose that the presenter is virtual/AI-generated.
- Never imitate a real person's face or voice without permission.

Do not regenerate, overwrite or modify locked identity assets without explicit approval.

Canonical portrait:

`assets/identity/aarohi/aarohi_mix_v2.png`

SHA-256:

`a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`

Reference sheet:

`assets/identity/aarohi/aarohi_reference_sheet_v1.png`

SHA-256:

`9ea35203f5baf70b8b5b7cb16421bb6fbea2f0e638cfb9a9cdb144405115ada3`

These assets are approved and locked.

## 5. Technical Architecture

- Python 3.12
- Windows-compatible implementation
- Modular monolith
- SQLite initially
- CLI-first workflow
- FFmpeg for media processing
- Pillow/OpenCV for image and video processing
- pytest for automated testing
- Replaceable providers for AI text, voice and visual generation
- Independent publishing adapters per platform

Prefer free and open-source tools.

Avoid premature microservices, unnecessary agent swarms, excessive abstractions and expensive infrastructure.

Ollama is optional and should run on demand. Heavy workloads may use Colab or available GPU infrastructure.

Never introduce paid services without explaining their cost and obtaining approval.

## 6. Security and Reliability

- Never hardcode credentials.
- Never place secrets in source code, SQLite records or logs.
- Use environment variables or appropriate secret storage.
- Preserve source provenance and media licensing evidence.
- Use persistent jobs, retries, audit logs and duplicate-upload protection.
- Make publishing operations idempotent wherever possible.
- Quarantine content that fails a mandatory quality gate.
- Never bypass factual verification, copyright checks or platform policies.

## 7. Development Phases

1. Foundation — completed and accepted.
2. Trend discovery, research, fact verification and script generation — completed and accepted.
3. Presenter, voice, visual assets, subtitles and rendering — in progress.
4. YouTube publishing.
5. Instagram and Facebook publishing.
6. X, TikTok and LinkedIn publishing, subject to API permissions.
7. Analytics, dashboard, reliability, backup and recovery.
8. Shadow-mode testing followed by autonomous publishing.

Work on one phase at a time.

Do not begin the next phase until the current phase's acceptance criteria are satisfied.

## 8. Engineering Workflow

Before modifying anything:

1. Inspect the repository structure.
2. Read existing project documentation.
3. Run `git status --short --branch`.
4. Identify modified, staged and untracked files.
5. Understand existing implementations before proposing replacements.
6. Identify the smallest safe implementation.

After implementation:

1. Run relevant tests.
2. Run the full test suite when appropriate.
3. Run Ruff and compile checks where applicable.
4. Inspect the final diff.
5. Report exactly what changed and what was tested.
6. Record remaining issues and blockers.

Never claim that code works unless you actually executed the relevant tests.

## 9. Git Safety — Mandatory

The working tree may contain important uncommitted work.

Never execute these without explicit user approval:

- `git reset --hard`
- `git clean`
- Destructive checkout/restore operations
- Broad file deletion
- Overwriting existing user files
- Commit
- Push
- Force push
- Branch deletion

Do not assume the working tree is clean.

Preserve existing modifications and untracked files.

Never silently discard user changes.

## 10. Voice Selection Rules

The following voice attempts were rejected:

- Edge TTS samples sounded robotic and insufficiently distinct.
- `hi-IN-SwaraNeural` is not approved.
- Veena was rejected for its nasal quality and insufficiently distinct options.
- Chatterbox Colab experiments were difficult to execute reliably.

Do not integrate these rejected options into production.

The identity profile must remain:

- `voice_provider: null`
- `voice_id: null`

No production voice is currently approved.

Do not repeat the same failed auditions with superficial preset changes.

Research and compare genuinely different voice-provider families. Verify official documentation, pricing, commercial rights, data policies and language support before auditioning.

## 11. Communication

Before substantial changes, explain:
- What will change.
- Why it is necessary.
- Files likely to be affected.
- Risks and trade-offs.
- How success will be tested.

Keep changes focused.

Do not introduce unrelated features.

Do not change locked decisions silently.

Maintain project documentation and the work log.

## 12. Current Priority

The current active task is:

**STEP 03.03-E — Independent Verification of TTS Research**

Read `docs/VOICE_PROVIDER_RESEARCH.md`.

Verify all material claims against official provider documentation and pricing/licensing sources.

Do not generate audio, install packages, modify production code or change identity assets during this task.

See `CODEX_HANDOVER.md` for the detailed task and acceptance criteria.