# TTS Provider Research — Independent Verification (STEP 03.03-E)

**Original verification date: 2026-12-07.** The provider comparison was checked on that date. Prices, availability, provider terms, and model catalogs can change; re-check immediately before an audition or production decision. At the time of the original audit, no voice was selected. Gemini-specific terms were rechecked on 2026-12-22; subsequent user selection and repeatability status are recorded in the addendum below.

## Status vocabulary

- **Verified** — supported by a currently available official provider source linked here.
- **Partially verified** — only the narrower stated fact is supported; the broader or more specific claim remains unproven.
- **Unverified** — no suitable official evidence located. Treat as unknown, not as a provider capability.

“Commercial output rights” below means rights to use generated output under the cited provider terms. It does not grant rights to the provider’s voice, model, trademarks, input material, or third-party rights. This is not legal advice.

## Executive findings

1. Google’s current Gemini API documents both `gemini-3.8-flash-tts` and `gemini-3.8-flash-lite-tts`, the Interactions API, and a stored prompted-voice flow at `POST /v1beta/voices`. Voice design is documented as persistent, project-scoped, limited to 200 stored voices/project with a one-year TTL. Prompted-voice creation returns a sample preview; the pricing page’s token billing applies, so it is not safe to call that preview unconditionally free.
2. Sarvam’s official Bulbul docs support 11 languages and code-mixing, but recommend writing Indic words in native script and English words in Latin script. This does **not** establish natural speech for an all-Roman Hinglish transcript. Verified-user ₹100 credits do carry production rights for generated output while consumed, subject to Sarvam’s EULA/terms.
3. Cartesia publicly documents Hinglish code-switching and current Free/Pro plan terms. ElevenLabs documents Hindi and model/pricing/licence facts, but no reviewed official source guarantees the quality of Roman-Hinglish delivery.
4. AI4Bharat’s model card declares Apache-2.0 and 0.9B parameters, but does not state a minimum VRAM requirement. The earlier 4–5 GB VRAM claim is an estimate without an official source and is removed. Colab free GPU access is not guaranteed.
5. Chatterbox’s repository says it was retired research and no longer maintained as of August 2026; repo/model cards label it MIT and describe PerTh watermarking. That alone is **not** sufficient evidence to promise blanket commercial clearance of all weights, training data, or outputs. Do a separate provenance/terms review before any commercial use.

## Provider claim audit

### Google Gemini TTS

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Model IDs and API are `gemini-3.8-flash-tts` and `gemini-3.8-flash-lite-tts`; TTS uses the Interactions API and `v1beta`. | **Verified** | [TTS generation guide](https://ai.google.dev/gemini-api/docs/speech-generation) lists these model IDs and shows `client.interactions.create` with API version `v1beta`. The [Voice Design guide](https://ai.google.dev/gemini-api/docs/voice-design) gives both REST endpoints, including `POST https://generativelanguage.googleapis.com/v1beta/voices` and `/v1beta/interactions`. This confirms endpoint existence and applicability. |
| Prompted Voice Design creates a reusable synthetic voice ID and preview. | **Verified** | [Voice Design](https://ai.google.dev/gemini-api/docs/voice-design) documents natural-language descriptions, `type: "prompted"`, `store: true`, a reusable `voice_...` ID, and WAV `sample_audio` preview. A prompt-created synthetic voice does not require cloning a real speaker. |
| Storage limit and lifetime. | **Verified with correction** | The same [Voice Design guide](https://ai.google.dev/gemini-api/docs/voice-design) states 200 stored voices/project and one-year TTL. Do not claim that synthesis “resets” TTL: the current official page gives the TTL but does not establish that reset trigger. Renewal/reset behavior is **unverified**. |
| API library minimum. | **Verified** | [TTS generation guide](https://ai.google.dev/gemini-api/docs/speech-generation) specifies Python `google-genai >= 2.25.0` or JS `@google/genai >= 2.24.0`, or REST. This is documentation only; no package was installed. |
| Hindi/English support and Roman-Hinglish performance. | **Partially verified** | [Supported languages in the TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation#supported-models) documents broad language coverage including Hindi and English. The guide says input language is detected. It does not guarantee Roman-Hinglish pronunciation, an urban Indian accent, or code-switching quality. Those are audition questions. |
| Paid pricing and free-tier data use. | **Verified; previous estimate corrected** | [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash-tts) lists Standard Flash TTS at $0.50/1M text tokens + $9/1M audio tokens through 2026-12-31, then $1 + $18 from 2027-01-01. Flash-Lite is $0.50 + $6, then $1 + $12. Audio is 25 tokens/second. A 60-second output-only estimate is therefore $0.0135 Flash / $0.009 Flash-Lite at current listed rates, before text tokens, retries, taxes, currency conversion, and any billed voice-design preview. Previous blanket monthly cost ranges and “₹0 eval” assertions are not provider prices and are withdrawn. |
| Free vs paid data handling; commercial permission. | **Partially verified** | [Gemini API terms](https://ai.google.dev/gemini-api/terms) say unpaid-service prompts/outputs may be used to improve products and may be reviewed by people; paid-service prompts/outputs are not used to improve products, but may be logged for limited safety/security purposes. The terms state age and use restrictions and generated-content ownership terms; they do not amount to a bespoke TTS commercial licence or a guarantee that any proposed use is permitted. Read current terms for the actual product and audience. |
| Voice-design preview is free. | **Unverified / corrected** | The pricing page bills TTS token usage; the official voice guide returns a generated preview but does not promise a free creation/preview. Do not treat it as zero-cost. |

### Sarvam Bulbul

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Model versions, speakers, languages. | **Verified** | [Bulbul model docs](https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul) list `bulbul:v4-flash` (200+ personas) and `bulbul:v3` (37 named speakers), both with 11 languages (10 Indic + Indian English). |
| Natural Roman-only Hinglish. | **Partially verified; old claim corrected** | Official [Bulbul best practices](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices) describe code-mixing and instruct users to write Indic words in their native script and English words in Latin script. This supports mixed-script Hindi-English, **not** the project’s all-Roman Hinglish requirement. Roman-only performance remains unknown and requires an audition; do not silently transliterate production scripts. |
| Pricing. | **Verified** | [Sarvam pricing](https://docs.sarvam.ai/api/getting-started/pricing) lists pay-as-you-go Bulbul v4 Flash ₹2/1,000 characters and v3 ₹3/1,000 characters. For 26k–30k characters, the simple text-only estimates are v4 ₹52–₹60 or v3 ₹78–₹90, excluding retries/other services. Do not combine the different model rates into an unqualified ₹52–₹90 figure. |
| ₹100 signup credits and commercial rights. | **Verified; old caution corrected** | [Pricing/credits](https://docs.sarvam.ai/api/getting-started/pricing) says ₹100 credits for each verified signup. [Commercial Licensing](https://docs.sarvam.ai/api/getting-started/commercial-licensing) explicitly says free credits are not evaluation-only and generated output receives production rights while credits are consumed, subject to the EULA/Terms and cloning-consent requirements. Rights apply to output, not Sarvam models/voices/marks. |
| Voice identity consistency. | **Partially verified** | Named catalog speaker/persona IDs are documented; there is no official guarantee of perceived identity stability across different delivery modes or long-term model changes. Must audition and re-check version behavior. |

### ElevenLabs

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Hindi support and model IDs. | **Verified with status correction** | [Model docs](https://elevenlabs.io/docs/overview/models/) list `eleven_v3`, `eleven_multilingual_v2`, and Hindi support; v3 is labelled a previous-generation model. Hindi support does not guarantee Roman-Hinglish prosody. The report’s “90+ languages” applies to newer v4 documentation, not v3; keep each model’s claims separate. |
| Voice Design/custom identity. | **Verified** | [Voice capabilities](https://elevenlabs.io/docs/overview/capabilities/voices) documents generated voices from text descriptions and Voice Design; [models](https://elevenlabs.io/docs/overview/models/) lists `eleven_ttv_v3`. A voice ID can be reused, but consistency across styles/versions is not guaranteed by a language/model listing. |
| Monthly price and free commercial rights. | **Verified** | [Official pricing](https://elevenlabs.io/pricing) lists Free $0/10k credits and Starter $6/30k credits; Starter includes commercial licence. [Official billing docs](https://elevenlabs.io/docs/overview/administration/billing) describe paid-plan output as commercial and India INR/UPI availability. The old ₹555 estimate depends on exchange rate and taxes; do not present it as a fixed provider charge. The free plan is not a production/commercial tier; verify current free-tier attribution terms before evaluation. |
| “10k credits = 10 minutes” and “30k = 30 minutes.” | **Partially verified / too broad** | Credits depend on model and product; [pricing](https://elevenlabs.io/pricing) says character-to-credit rate varies. The exact minutes are model-dependent estimates, not fixed entitlements. |
| Roman Hinglish quality. | **Unverified** | Official language coverage is not a naturalness or code-switching benchmark. No official evidence located that guarantees this project’s Roman-Hinglish scripts. |

### Cartesia Sonic

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Pricing and commercial terms. | **Verified; annual-price claim corrected** | [Cartesia pricing](https://www.cartesia.ai/pricing) currently lists Free at 20k credits/month and Pro at $5/month with 100k credits/month; Pro includes a commercial-use licence. Its pricing FAQ states commercial use requires a paid plan. The older `$4 annual` figure was not supported by the current pricing page and is removed. Dollar-to-INR cost varies; taxes/FX are not fixed here. |
| Free-tier restriction. | **Verified** | [Cartesia Terms](https://www.cartesia.ai/legal/terms) permit personal non-commercial use unless commercial use is expressly allowed by subscription tier; [pricing](https://www.cartesia.ai/pricing) says paid plans from $5 include commercial-use licence. Do not publish monetized output generated under Free. |
| Hindi/Hinglish. | **Partially verified** | Cartesia’s official [Indian/Hinglish voice page](https://www.cartesia.ai/voices/indian-accent) explicitly claims English-Hindi code-switching and offers Hinglish voices. This is vendor capability evidence, not independent listening evidence, and does not establish exact script coverage or project-quality suitability. |
| Voice creation and stable identity. | **Partially verified** | [Pricing](https://www.cartesia.ai/pricing) says Pro includes instant voice cloning; the [Sonic page](https://www.cartesia.ai/sonic) describes cloning from short audio. Prompt-only fictional Voice Design parity with Gemini/ElevenLabs was not found. Cloning a synthetic seed may still be subject to provider terms; no identity/quality guarantee is asserted. |
| India availability/privacy-policy geography. | **Partially verified; material caveat** | Cartesia’s [Privacy Policy](https://www.cartesia.ai/legal/privacy) says its Services are designed for users in the United States and are not intended for users outside the US. That conflicts with treating the India/Hinglish marketing page as proof that an India-based deployment is eligible. India account availability and contractual suitability are **unverified**; resolve with Cartesia before any audition or use. |
| Specific architecture, <90ms TTFA, India routing and 11 Indic locales. | **Unverified as previously worded** | Current official product pages describe Sonic and speed, but the old exact family/latency/locale claims were not established from a versioned technical specification in this review. They are removed pending a direct model/API spec. |

### AI4Bharat Indic-Parler-TTS

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Model/license/languages. | **Verified** | [Official Hugging Face model card](https://huggingface.co/ai4bharat/indic-parler-tts) declares Apache-2.0, 0.9B parameters, and 20 Indic languages plus English. It is gated: access requires accepting the repository conditions. Apache-2.0 is the model’s declared licence; retain required notices and check bundled components separately. |
| Female Hindi speaker conditioning. | **Verified** | The [model card](https://huggingface.co/ai4bharat/indic-parler-tts) gives Hindi speaker prompts (including Divya and Rani) and describes transcript plus acoustic caption conditioning. It is prompt conditioning, not a formally locked enrolled voice ID. Stable identity across delivery changes is not guaranteed. |
| VRAM/RAM requirement and T4 suitability. | **Unverified / old number removed** | The official model card gives parameter count and F32 tensor type but no minimum VRAM requirement or guaranteed T4 runtime. The 4–5 GB estimate is not an official documented requirement. Colab’s [official FAQ](https://research.google.com/colaboratory/faq.html) says free resources/GPU type and limits vary and are not guaranteed. Actual memory/runtime must be measured in an approved benchmark. |
| Roman Hinglish. | **Unverified** | Card documents Hindi and English, not natural all-Roman code-switching quality. Keep it an audition question. |

### ResembleAI Chatterbox

| Material claim | Finding | Evidence and correction |
|---|---|---|
| Repository maintenance. | **Verified** | The [official repository README](https://github.com/resemble-ai/chatterbox) says that as of August 2026 the project is retired research and no longer maintained; Resemble says it no longer sells TTS/voice cloning. Treat as archived software without support. |
| License and watermark. | **Partially verified; commercial promise narrowed** | The [repository licence](https://github.com/resemble-ai/chatterbox/blob/master/LICENSE) and [Hugging Face model card](https://huggingface.co/ResembleAI/chatterbox) label MIT; official README describes PerTh watermarking. This verifies those declarations for the referenced repo/model card. It does **not**, by itself, settle provenance/licensing for every bundled dependency, training dataset, reference voice, or output use. Remove blanket “commercial use cleared”; conduct artifact-specific licence/provenance review first. |
| Hindi and speaker cloning. | **Verified narrowly** | The [official Hindi checkpoint](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-hi) exists and its card describes Hindi TTS/voice cloning with an audio prompt. This does not establish Roman-Hinglish accuracy. Do not use a real-person reference recording without documented permission. |
| VRAM/runtime claims. | **Unverified** | Official project sources reviewed do not establish the report’s 6–8 GB minimum or guarantee Colab T4 performance. Remove the specific figure; benchmark only if later approved. |

### Cross-provider data, licensing, naturalness, identity

- **Data retention/model training:** Google’s [Gemini terms](https://ai.google.dev/gemini-api/terms) distinguish unpaid service use (content may be used to improve products and may be human-reviewed) from paid service use (not used for product improvement, but limited safety/security logging may occur); the cited terms do not give a fixed general retention duration. Sarvam’s [workspace retention docs](https://docs.sarvam.ai/api/platform/data-retention) say retention is indefinite until an Owner configures a period; Model APIs support zero-day retention, and periods/settings can change. Sarvam’s [platform FAQ](https://docs.sarvam.ai/api/platform/faq) separately documents an organisation-level model-training toggle. Cartesia’s [Terms](https://www.cartesia.ai/legal/terms) and [Privacy Policy](https://www.cartesia.ai/legal/privacy) allow Inputs/Outputs to be used for model improvement, with an opt-out request for future use of selected categories; no general retention period was found. Its Privacy Policy also limits intended users to the US, so India suitability needs resolution. ElevenLabs’ [data-use help](https://elevenlabs.io/docs/help-center/legal/is-my-data-used-to-improve-eleven-labs-ai-models) says certain supplied data is used to improve models and users can opt out for future submissions; Enterprise customer data is not used for training by default. Its [Privacy Policy](https://elevenlabs.io/privacy-policy) says personal information is generally retained as needed and voice data generated by it is not kept longer than three years after last interaction, subject to legal exceptions. These are provider policy statements, not a guarantee about every processing path. Open-model runtime hosts (e.g. Colab) require separate host-account/data review. **No common retention period applies across candidates.**
- **Natural Hinglish:** Official documentation establishes only limited product claims: Sarvam mixed-script code-mixing; Cartesia English-Hindi code-switching; Gemini language coverage; ElevenLabs Hindi language support. None proves natural all-Roman Hinglish delivery or satisfies the blind-listening acceptance rubric. Human audition is required.
- **Stable identity:** Gemini prompted voice IDs and ElevenLabs generated voice IDs provide reusable custom-voice mechanisms; Sarvam uses named/persona catalog IDs; Cartesia offers cloning; Indic-Parler uses text captions/speaker prompts; Chatterbox supports audio-reference cloning. These capabilities do not establish identical timbre across delivery styles, revisions, or model updates. Identity stability is an audition/operational requirement, not a verified guarantee.
- **Cost comparisons:** Do not compare converted rupee estimates as fixed commitments. USD provider prices exclude possible tax/FX, audio/text usage calculations differ, retries and previews add cost, and monthly tiers have distinct terms. Use each official pricing page and compute from actual planned characters/audio and current checkout before approval.

## Superseded claims removed or narrowed

- The old generic “free Gemini audition” and voice-design-free implication: removed; output pricing is free-tier-listed, but prompted-voice preview billing is not promised free.
- The old Gemini TTL-reset trigger: marked unknown; only the one-year TTL and 200/project quota are currently confirmed in official docs.
- Sarvam all-Roman Hinglish: narrowed to official mixed-script code-mixing guidance; Roman-only is unknown.
- Sarvam commercial rights on signup credits: corrected; official documentation says credits carry production rights for output while consumed, under terms.
- ElevenLabs minutes per credit: changed from guarantees to model-dependent estimates; model generations and language claims separated.
- Cartesia $4 annual price, precise 11-locale/architecture claims, and fixed INR conversion: removed or marked unverified/currently unsupported.
- AI4Bharat 4–5 GB and Chatterbox 6–8 GB VRAM claims: removed as unsourced provider requirements. Free Colab GPU is not guaranteed.
- Blanket Chatterbox “commercially cleared”: narrowed to the stated MIT labels, with artifact/data provenance unresolved.
- Sarvam example costs were split by model; any monthly usage illustration is explicitly arithmetic based on character assumptions, not a provider quotation.

## Remaining unknowns and next gate

1. Roman-only Hinglish naturalness, pronunciation, acting range, and identity drift for every candidate.
2. Gemini created-voice expiry/reset details beyond the documented one-year TTL; exact per-account quotas and access may vary.
3. Actual GPU memory/runtime for AI4Bharat and Chatterbox on the available runtime.
4. Full component/data provenance and commercial-output review for Chatterbox, and account-specific privacy/retention settings for every hosted provider.
5. Current tax/FX/checkout amount in India for USD subscriptions.

At the time of the original 2026-12-07 audit, do not select or integrate a voice from this report. The subsequent user selection, policy recheck and repeatability status are documented in the 2026-12-22 addendum below.

## Source register

All links below are official provider documentation, pricing/terms, model cards, or repositories. Checked 2026-12-07.

| Provider | Official sources |
|---|---|
| Google | [TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation); [Voice Design](https://ai.google.dev/gemini-api/docs/voice-design); [Pricing](https://ai.google.dev/gemini-api/docs/pricing); [Additional Terms](https://ai.google.dev/gemini-api/terms) |
| Sarvam | [Bulbul models](https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul); [Best practices / code mixing](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices); [Pricing and credits](https://docs.sarvam.ai/api/getting-started/pricing); [Commercial licensing](https://docs.sarvam.ai/api/getting-started/commercial-licensing) |
| ElevenLabs | [Models and languages](https://elevenlabs.io/docs/overview/models/); [Voice capabilities](https://elevenlabs.io/docs/overview/capabilities/voices); [Pricing](https://elevenlabs.io/pricing); [Billing](https://elevenlabs.io/docs/overview/administration/billing); [Data-use controls](https://elevenlabs.io/docs/help-center/legal/is-my-data-used-to-improve-eleven-labs-ai-models); [Privacy and retention](https://elevenlabs.io/privacy-policy) |
| Cartesia | [Pricing](https://www.cartesia.ai/pricing); [Terms](https://www.cartesia.ai/legal/terms); [Privacy policy](https://www.cartesia.ai/legal/privacy); [Sonic](https://www.cartesia.ai/sonic); [Indian/Hinglish voices](https://www.cartesia.ai/voices/indian-accent) |
| AI4Bharat | [Indic-Parler-TTS model card](https://huggingface.co/ai4bharat/indic-parler-tts); [Google Colab limits](https://research.google.com/colaboratory/faq.html) |
| ResembleAI | [Chatterbox repository](https://github.com/resemble-ai/chatterbox); [MIT licence](https://github.com/resemble-ai/chatterbox/blob/master/LICENSE); [model card](https://huggingface.co/ResembleAI/chatterbox); [Hindi checkpoint](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-hi) |
| Sarvam data policy | [Platform FAQ: training toggle](https://docs.sarvam.ai/api/platform/faq); [Workspace retention policy](https://docs.sarvam.ai/api/platform/data-retention) |

## Scope confirmation

- No audio generation, package installation, production API call, voice integration, avatar edit, or identity-profile change was performed.
- At the original 2026-12-07 audit, provider and voice remained unselected and the identity profile was not changed.
- No audition or next development step was started as part of that original verification.

## Gemini follow-up and current voice status — 2026-12-22

### Official terms rechecked

- The current [Gemini TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation) still documents `gemini-3.8-flash-tts`, the `v1beta` Interactions API, the prebuilt `Kore` voice and per-turn `speech_metadata.style` controls.
- The current [pricing page](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash-tts) lists Flash TTS input and output as free of charge on the Free Tier. It lists paid Standard rates separately: $0.50/1M text tokens and $9/1M audio tokens through 2026-12-31; $1 and $18 respectively from 2027-01-01. The API response alone did not establish whether the key's project has active Cloud Billing, so account-specific zero-cost status remains unverified.
- The [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms) say unpaid-service prompts and responses may be used to improve/develop Google products, and human reviewers may process them; they say not to submit sensitive, confidential or personal information. For a Paid Service, Gemini API access requires a Cloud Project with active billing; prompts/responses are not used to improve products but may be logged for limited safety, security and legal purposes.
- The same terms say Google does not claim ownership of generated content and makes the developer responsible for its use. This supports output ownership language but is not a separate TTS commercial licence. Treat commercial permission as **partially verified**, not as a bespoke licence or account-specific legal clearance.

### Voice choice and repeatability status

- Himanshu selected Gemini 3.8 Flash TTS prebuilt `Kore` as Aarohi's preferred sound reference on 2026-12-22; the choice is recorded in `assets/identity/aarohi/profile.json`. It is not cleared for production because the fixed-prompt repeatability check failed.
- Two repeatability samples were made with the same generic Roman-Hinglish text, prebuilt voice and exact soft/conversational style prompt: `storage/voice_audition/gemini-free-kore-repeat-1-82b7c537.wav` (17.65 seconds) and `storage/voice_audition/gemini-free-kore-repeat-2-e7ff1979.wav` (17.83 seconds). Both are Git-ignored. Their `free` filename prefix refers to the intended route, not confirmed billing. Technical WAV validity passed. Himanshu prefers repeat-2's softness and reports the samples do not sound like the same voice; same-speaker consistency **failed for this setup**.
- The scripts contained no personal, confidential or sensitive information. No package was installed and no production code was integrated. No account billing dashboard was available to verify that the calls were charged at $0.

### Remaining gates

1. Find a free path that produces the preferred soft voice consistently; do not treat repeat-2 as repeatable based on one output.
2. Confirm the API key's Cloud Project billing state before any further calls. If it has active billing, TTS is a paid service under the terms and has listed token prices; do not assume a free call.
3. For any production script, use the unpaid service only if its product-improvement/human-review data terms are acceptable for that text. Otherwise, a paid service or another approved route is needed; no paid service was authorized here.
4. Do not claim a bespoke commercial TTS licence. Preserve the current user-selected voice, but hold production integration until repeatability and the chosen data/billing path are resolved.

### Free-path alternatives checked against the current requirements

- **Gemini prompted Voice Design:** Google's [official guide](https://ai.google.dev/gemini-api/docs/voice-design) documents a persistent project-scoped `voice_...` ID and recommends putting stable timbre/accent traits in the voice design, leaving `speech_metadata.style` for situational emotion. The guide does not state that voice creation/sample preview is free. Do not create a stored voice under a no-billing constraint until its exact cost path is confirmed.
- **Sarvam Bulbul v4 Flash:** official docs list stable persona IDs, 11 languages and a ₹100 free-credit grant for verified users; credits fail with 402 after exhaustion rather than silently supplying more. Its docs say Romanised Indic input significantly degrades quality and recommend native Indic script. This conflicts with Aarohi's locked all-Roman Hinglish requirement; exact v4 output-license applicability and same-speaker repeatability still need evidence. Account credits/verification are unknown, and `SARVAM_API_KEY` is not present in the project `.env`.
- **Cartesia Free:** official pricing offers a free TTS credit allowance, but its commercial-use licence starts on Pro. That does not meet the no-billing plus commercial-content requirement.
- **Decision:** no alternative has been verified to meet all three constraints simultaneously: free/no billing, Roman-Hinglish quality, and stable speaker identity for commercial content. Keep production integration blocked; do not spend or call another provider until a suitable free route and account entitlement are confirmed.
