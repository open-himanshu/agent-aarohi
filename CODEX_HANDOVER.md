# Agent Aarohi — Codex Project Handover

**Repository:** https://github.com/open-himanshu/agent-aarohi.git  
**Local path:** `C:\PROJECTS\Agent Aarohi`  
**Primary branch:** `main`  
**Runtime:** Windows, Python 3.12

## 1. Current Project Status

| Phase | Status |
|---|---|
| Phase 1 — Foundation | Completed and accepted |
| Phase 2 — Research and script pipeline | Completed and accepted |
| Phase 3 — Avatar, voice and rendering | In progress |
| Phase 4–8 | Not started |

Do not assume previous test counts still represent the current repository. Execute tests before reporting the present status.

## 2. Important Working Tree Warning

The repository previously contained substantial modified and untracked work.

Examples include:
- `.env.example`
- `PROJECT_CONTEXT.md`
- `README.md`
- `docs/WORK_LOG.md`
- `pyproject.toml`
- `src/aarohi`
- Tests
- `.vscode/`
- `Context/`
- Identity assets and provider research documents

This list is historical, not a verified current status.

First inspect:

```powershell
git status --short --branch
```

Preserve all existing changes. Do not reset, clean, overwrite, commit or push without permission.

## 3. Phase 1 and Phase 2

Both phases have been accepted.

Phase 2 covered trend discovery, research, factual verification and Hinglish script generation.

Historical test counts varied as the project evolved. Do not reuse old counts as current evidence.

## 4. Phase 3 — Completed Work

### STEP 03.01 — Canonical Portrait

Approved canonical portrait:

`assets/identity/aarohi/aarohi_mix_v2.png`

SHA-256:

`a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`

The portrait is locked. Do not regenerate or modify it.

Identity profile:

`assets/identity/aarohi/profile.json`

Current identity properties:
- Fictional identity: true
- Disclosure required: true
- Identity status: locked
- Voice provider: null
- Voice ID: null

### STEP 03.02 — Reference Pack

Approved reference sheet:

`assets/identity/aarohi/aarohi_reference_sheet_v1.png`

SHA-256:

`9ea35203f5baf70b8b5b7cb16421bb6fbea2f0e638cfb9a9cdb144405115ada3`

Five reference crops were derived losslessly:

- `aarohi_ref_front.png`
- `aarohi_ref_three_quarter_left.png`
- `aarohi_ref_three_quarter_right.png`
- `aarohi_ref_side_profile.png`
- `aarohi_ref_medium_shot.png`

Their provenance and hashes are documented in:

`docs/SHARED_AVATAR_VOICE.md`

Both STEP 03.01 and STEP 03.02 were independently accepted.

## 5. Voice Selection — Current Position

### Rejected attempts

**Edge TTS**
- Four samples were generated and reviewed.
- User found them robotic and insufficiently different.
- `hi-IN-SwaraNeural` is explicitly rejected.
- Do not integrate Edge TTS into production.

**Veena**
- Rejected for nasal sound and insufficiently distinct speaker options.

**Chatterbox Multilingual V3**
- A Colab T4 notebook exists:
  `notebooks/Aarohi_Chatterbox_T4_Benchmark.ipynb`
- User experienced significant execution problems.
- Preserve the notebook, but do not assume it is production-ready.

### Research document

`docs/VOICE_PROVIDER_RESEARCH.md`

The report compares:
1. Google Gemini TTS with custom Voice Design.
2. Sarvam Bulbul.
3. AI4Bharat Indic-Parler-TTS.
4. ResembleAI Chatterbox.
5. Cartesia Sonic.
6. ElevenLabs.
7. Other excluded candidates.

The report is not yet independently verified.

Do not treat its model IDs, API endpoints, pricing, licensing or free-tier privacy claims as established facts.

## 6. Immediate Next Task

### STEP 03.03-E — Independent Verification of TTS Research

Read:

`docs/VOICE_PROVIDER_RESEARCH.md`

Verify the report using official sources.

At minimum, verify:

1. Exact Gemini TTS model IDs, API availability and custom Voice Design support.
2. Whether the claimed `/v1beta/voices` endpoint exists and is applicable.
3. Sarvam Bulbul versions, language support, pricing and commercial terms.
4. Chatterbox maintenance status, repository activity and licence.
5. Indic-Parler-TTS licence, hardware requirements and practical VRAM requirements.
6. Commercial usage rights for each candidate.
7. Free-tier data handling, retention and training policies.
8. Evidence of natural Hinglish/code-switching support.
9. Stable speaker identity or custom voice capabilities.
10. Last verification date for every provider.

### Evidence requirements

- Prefer official API documentation, official pricing pages, official model cards and official repositories.
- Include direct source URLs.
- Distinguish confirmed facts from estimates and unsupported claims.
- Do not use search snippets as sole evidence.
- Do not invent URLs, prices, model names or licensing terms.
- Correct or remove claims that cannot be verified.
- Mark unresolved questions explicitly.

### Strict scope restrictions

During STEP 03.03-E:

- Do not generate audio.
- Do not install packages.
- Do not make production API calls.
- Do not change `profile.json`.
- Do not modify canonical avatar assets.
- Do not integrate a voice provider.
- Do not commit or push.
- Do not delete existing notebooks or audition outputs.

Update only the research report and, if necessary, a clearly scoped research work-log entry.

Stop after verification and report the findings.

## 7. Acceptance Criteria

STEP 03.03-E is complete only when:

- Every important provider claim has an official source or is explicitly marked unverified.
- Model IDs and endpoints are confirmed.
- Commercial licensing and data policies are clearly distinguished.
- Pricing is dated and sourced.
- Hardware requirements are evidence-based.
- Unsupported claims have been removed or corrected.
- No production code, voice profile or avatar asset has changed.
- The final diff contains only approved research documentation changes.
- A concise verification report is provided.

Do not begin STEP 03.03-F until the research has been reviewed and approved.

## 8. Collaboration Model

**Codex**
- Repository inspection.
- Implementation.
- Test execution.
- Documentation updates.
- Bug fixing.
- Diff reporting.

**ChatGPT**
- Architecture decisions.
- Technical review.
- Security and reliability audit.
- Acceptance criteria.
- Independent review of test evidence and implementation.

The user makes final decisions on product, identity, provider selection and destructive Git operations.

## 9. Current Non-Negotiable Decisions

- Canonical Aarohi portrait remains locked.
- No production voice is selected.
- Voice provider and voice ID remain null.
- No automatic publishing before all mandatory quality gates pass.
- No architecture changes without approval.
- No destructive Git operations without approval.
- No unsupported claims of successful testing.
- No unnecessary spending.

**Next action: inspect the current repository and begin STEP 03.03-E only after confirming the working tree is safe.**