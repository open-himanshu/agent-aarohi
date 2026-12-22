# Shared Aarohi Avatar and Voice

## Decision

**Visual identity: APPROVED and LOCKED by user on 2026-11-26.**

The user explicitly approved the second generated concept (**Aarohi MIX v2**) as the canonical portrait and approved the **five-view Aarohi reference sheet** as supplementary multi-angle reference assets. The first portrait concept was rejected as appearing too mature. Do not alter the approved face or identity direction without explicit user approval.

One fictional character identity and one stable speaker identity are intended across both products:

- Agent Aarohi: the assistant's on-screen face and spoken responses.
- WealthCodeX: the virtual presenter's face and documentary narration.

This is one character with two delivery modes, not two separately generated identities. Agent speech may be conversational; WealthCodeX narration may be more measured and cinematic. Delivery changes must not change the speaker identity.

## Approved visual identity

- Fictional, distinctly Indian / South Asian young adult woman.
- Apparent age: 20–21.
- Aesthetic: contemporary Gen-Z, realistic and polished, not corporate or overly mature.
- Personality: confident, intelligent and approachable.
- Hair: long, naturally wavy dark hair.
- Styling: understated contemporary navy outfit and minimal accessories.
- Expression: natural, confident and friendly.
- Visual environment: cinematic, cool-toned technology newsroom with a soft blue world-map display and warm practical lights.
- Continuity: preserve the same face, facial proportions, hair identity and overall styling across every appearance.

## Canonical portrait asset (STEP 03.01)

- **Approval status:** Approved and locked by user (`identity_status: "locked"`, `identity_approved_on: "2026-11-26"`).
- **Approved concept:** Aarohi MIX v2 (exact original portrait preserved without cropping, retouching, recolouring or regeneration).
- **Canonical portrait path:** `assets/identity/aarohi/aarohi_mix_v2.png` (`PNG`, `1402 x 1122`, `RGBA`, `2,979,794` bytes).
- **Image SHA-256 checksum:** `a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`
- **Multi-angle reference pack:** **Approved and integrated (STEP 03.02)** — see [Multi-angle reference pack (STEP 03.02)](#multi-angle-reference-pack-step-0302) below (`aarohi_mix_v2.png` remains the sole primary canonical portrait).
- **Voice selection:** **User-approved and locked on 2026-12-22** — Gemini 3.8 Flash TTS prebuilt voice `Kore`, with soft, natural, context-aware emotional delivery. Provider/data terms and repeatability still gate production integration.

## Multi-angle reference pack (STEP 03.02)

- **Approval status:** Approved and locked by user (`2026-11-26`) as supplementary multi-angle reference assets alongside the canonical `aarohi_mix_v2.png` portrait.
- **Source reference sheet (preserved byte-for-byte unchanged):** `assets/identity/aarohi/aarohi_reference_sheet_v1.png` (`PNG`, `1536 x 1024`, `RGBA`, `3,042,200` bytes).
- **Source sheet SHA-256 checksum:** `9ea35203f5baf70b8b5b7cb16421bb6fbea2f0e638cfb9a9cdb144405115ada3`
- **Provenance:** The five individual view files below are **lossless crops extracted directly from `assets/identity/aarohi/aarohi_reference_sheet_v1.png`** (excluding white grid divider borders). They are derived crops from the approved sheet, **not** independently generated views.

| View | Derived file | Source crop `(left, upper, right, lower)` | Dimensions / format | Bytes | SHA-256 |
|---|---|---|---|---:|---|
| Front close-up | `assets/identity/aarohi/aarohi_ref_front.png` | `(3, 3, 510, 510)` | `507 x 507` PNG (`RGBA`) | 437,524 | `3329cac3e19fda35ca93e45c36ff5552f8da36eac2f62b5dea274eb013e60c7a` |
| Three-quarter left | `assets/identity/aarohi/aarohi_ref_three_quarter_left.png` | `(514, 3, 1022, 510)` | `508 x 507` PNG (`RGBA`) | 423,330 | `78d134ed13a7d0dd8c3208e91569d268f27569c068524aaffe4d99bd98219f5d` |
| Three-quarter right | `assets/identity/aarohi/aarohi_ref_three_quarter_right.png` | `(1026, 3, 1533, 510)` | `507 x 507` PNG (`RGBA`) | 431,267 | `8bc28039eef46f32de5675c6d7fcfa887331f6435b21e93a50feca66e237a42b` |
| Side profile | `assets/identity/aarohi/aarohi_ref_side_profile.png` | `(3, 514, 766, 1022)` | `763 x 508` PNG (`RGBA`) | 576,703 | `01666054ba232403a0399e16d0319b257988b006139512b8ef9abfef2ce24392` |
| Medium shot | `assets/identity/aarohi/aarohi_ref_medium_shot.png` | `(770, 514, 1533, 1022)` | `763 x 508` PNG (`RGBA`) | 526,439 | `0c0b7da71648c47a43ebf5c83cb41e0e243a45f55088f1e620f3ad986a28c371` |

## Shared identity contract

The source of truth is `assets/identity/aarohi/profile.json`.

- identity_id: aarohi-shared-v1
- identity_status: locked (`2026-11-26`)
- avatar_asset: `assets/identity/aarohi/aarohi_mix_v2.png`
- avatar_asset_sha256: `a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`
- Supplementary multi-angle pack: `assets/identity/aarohi/aarohi_reference_sheet_v1.png` and its five documented view crops
- voice_profile_id: aarohi-female-hinglish-v1
- Language: Hindi/Hinglish (hi-IN)
- Fictional female identity; no real-person face or voice imitation.
- Required disclosure: the face and voice are AI-generated.
- One canonical portrait/reference image (`assets/identity/aarohi/aarohi_mix_v2.png`) remains the primary canonical visual reference used by the agent interface and video renderer.
- One canonical voice profile/provider speaker ID will be used for agent TTS and WealthCodeX narration.
- Only delivery instructions differ between conversational agent speech and cinematic narration.

**Voice selection is user-approved and locked (2026-12-22).** The canonical voice choice is Gemini 3.8 Flash TTS with prebuilt voice `Kore`, recorded in `assets/identity/aarohi/profile.json`. The internal voice profile ID remains the shared contract for both products. This locks the selected sound and delivery direction; it does not authorize production API integration until commercial/data handling and repeatability gates are resolved.

## Architecture

`aarohi.identity.profile` validates and loads the shared identity manifest, verifies safe project-root containment for `avatar_asset`, validates image integrity via Pillow (`verify()` + `load()`), and verifies `avatar_asset_sha256` when configured. Media provider interfaces live in `aarohi.providers.media`:

- SpeechSynthesisProvider: accepts the same voice_profile_id for both use cases, with a delivery mode.
- SpeechRecognitionProvider: accepts user audio and returns a transcript. It must not retain audio by default.
- AvatarRenderer: renders the canonical portrait, optionally driven by audio for lip synchronisation.

The interfaces are provider-neutral. No paid API, cloud service, model download, audio recording, webcam access, or background microphone process is enabled by this foundation.

## Integration boundaries

- Agent UI will consume the shared profile for avatar display and voice output.
- Agent voice input will use speech recognition, but transcribed text still passes through normal goal understanding, tool discovery, policy and approval. Speech is never an execution bypass.
- WealthCodeX rendering will consume the same profile and speaker ID in video rendering.
- Platform-specific avatar crops, subtitles, animation or audio mastering must derive from the canonical source, not create a new face or voice.
- AI disclosure must be visible/audible where appropriate, especially on public WealthCodeX content.

## Asset creation and licensing gate

Before real media integration:

1. Canonical portrait asset imported and SHA-256 verified (`assets/identity/aarohi/aarohi_mix_v2.png`, `a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`); do not generate a replacement face.
2. Select a TTS provider that supports a stable reusable custom voice/speaker ID, or create an original licensed voice. Verify its terms allow both interactive assistant use and commercial social-video narration.
3. Record provider, model, voice ID, licence/terms URL, creation date and consent/provenance evidence in a local asset register. Never use a real person's voice or likeness without permission.
4. Test the same speaker on conversational and documentary samples; reject providers whose voice drifts noticeably between styles.
5. Approved multi-angle reference sheet (`assets/identity/aarohi/aarohi_reference_sheet_v1.png`) and five derived crops (`front`, `three_quarter_left`, `three_quarter_right`, `side_profile`, `medium_shot`) imported and verified; any future expressions or poses must preserve face consistency with the canonical portrait.
6. Add lip-sync only after voice identity consistency passes (**pending**).

## Delivery roadmap

1. Identity contract: implemented; visual identity approved and locked by user (`2026-11-26`).
2. Canonical portrait asset (STEP 03.01): **complete** — `assets/identity/aarohi/aarohi_mix_v2.png` integrated and SHA-256 verified.
3. Multi-angle reference pack (STEP 03.02): **complete** — `assets/identity/aarohi/aarohi_reference_sheet_v1.png` and five documented view crops integrated and verified.
4. Voice identity: **user-approved selection** (Gemini 3.8 Flash TTS / prebuilt `Kore`); production integration remains pending commercial/data review and repeatability validation.
5. Agent presentation: UI shell, avatar display, push-to-talk input, TTS output, mute/interrupt controls and visible listening state.
6. WealthCodeX integration: reuse the same portrait and speaker ID in video rendering.
7. Animation: lip-sync, expressions and movement, with performance measured on target hardware.

## Resource and privacy policy

- Do not run a local LLM continuously to animate or speak.
- Generate video assets offline/in batches; interactive agent TTS is on demand.
- Microphone is opt-in and push-to-talk initially; no always-listening mode.
- Show a clear microphone/listening indicator and provide mute/stop controls.
- Do not save raw microphone audio by default. Keep transcripts only under an explicit retention policy.
- Provider credentials belong in environment variables/secure OS storage, never in the identity manifest or SQLite.
- If a provider is unavailable, show text output rather than silently switching to a different voice.

## Current status

Visual identity is approved and locked by the user (`2026-11-26`): the canonical Aarohi MIX v2 portrait (`assets/identity/aarohi/aarohi_mix_v2.png`, SHA-256 `a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1`) and the approved five-view reference pack (`assets/identity/aarohi/aarohi_reference_sheet_v1.png`, SHA-256 `9ea35203f5baf70b8b5b7cb16421bb6fbea2f0e638cfb9a9cdb144405115ada3`, plus its five documented view crops) are integrated and verified. Voice choice is user-approved and locked as Gemini 3.8 Flash TTS / `Kore`; production integration still needs commercial/data and repeatability gates. TTS/STT integration, UI, lip-sync/animation and media/video rendering remain pending. No media generation or publishing is enabled.
