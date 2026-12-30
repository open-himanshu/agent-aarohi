# Aarohi Voice Audition Protocol

**Status:** User approved the Gemini 3.8 Flash TTS prebuilt `Kore` sound reference on 2026-12-22 and prefers repeat-2. He reports repeat-1 and repeat-2 do not sound like the same voice, so repeatability failed under the fixed prompt. The Gemini adapter now exists behind a swappable provider interface but is not connected to a runtime. The user requires free API use; no live API call was made during adapter implementation.

**Purpose:** Compare original, licensed TTS voices for the same fictional Aarohi identity across conversational and cinematic delivery.

## Decision boundary

- The user-approved selection is `google_gemini` / `Kore` (2026-12-22); keep this choice stable across delivery modes.
- Treat user selection as identity approval only. Do not enable production API use until provider data terms, account billing status and repeated-speaker consistency checks are resolved.
- Do not repeat the rejected Edge, Veena or Chatterbox auditions with superficial preset changes.
- Initial free-API shortlist: Gemini 3.8 Flash TTS and Sarvam Bulbul v4 Flash. This is a feasibility shortlist, not a quality ranking.
- ElevenLabs Free includes API characters, but its official API pricing says Voice Library voices cannot be used through the API on Free; leave it out of this first free-API round unless a suitable free API voice is confirmed.
- Put Cartesia on hold until its current official terms clearly establish suitability for an India-based user. Do not treat its Hinglish marketing page as an eligibility decision.
- Before any sample generation, refresh each shortlisted provider's current model/API availability, commercial terms, data use/retention, India availability and expected cost. Use non-sensitive synthetic text only. No paid plan or charge without Himanshu's explicit approval.
- Prefer prompt-designed or catalog voices. Do not upload a real person's recording or clone a real person's voice.

## Free API route (checked 2026-12-22)

- **First candidate — Gemini 3.8 Flash TTS:** Google's current pricing page lists its standard TTS input and audio output as free of charge on the Free Tier; the TTS guide lists Hindi and English and supports Voice Design. Free-tier content may be used to improve Google products and reviewed by people, so send only the generic audition scripts in this document. Do not use this tier for confidential or personal data. Stop if the request requires paid billing, an upgrade or a paid model. Google's API terms require the account user to be 18 or older.
- **Second candidate — Sarvam Bulbul v4 Flash:** Sarvam lists ₹100 in non-expiring credits for verified users. Commercial rights for output generated while those credits are consumed are documented, subject to its EULA/terms. Before sending even the generic scripts, check the account's organisation training toggle and workspace retention settings; the documented default retention is indefinite until an Owner changes it. Sarvam's terms require parent/guardian consent and supervision for users under 18. Stop if the account has no free credits and would charge.
- **Not in this first API round — ElevenLabs:** Free has API character quota, but Voice Library voices are unavailable through the API on Free. A paid plan is outside this instruction.
- **On hold — Cartesia:** its current Privacy Policy says its Services are intended for US users, so confirm India eligibility before considering it.

Official sources checked 2026-12-22: [Gemini TTS pricing](https://ai.google.dev/gemini-api/docs/pricing), [Gemini TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation), [Gemini terms](https://ai.google.dev/gemini-api/terms), [Gemini Voice Design](https://ai.google.dev/gemini-api/docs/voice-design), [Sarvam pricing and credits](https://docs.sarvam.ai/api/getting-started/pricing), [Sarvam commercial terms](https://docs.sarvam.ai/api/getting-started/commercial-licensing), [Sarvam retention](https://docs.sarvam.ai/api/platform/data-retention), [Sarvam training toggle](https://docs.sarvam.ai/api/platform/faq), [Sarvam terms](https://www.sarvam.ai/terms-of-service), [ElevenLabs API pricing](https://elevenlabs.io/pricing/api), and [Cartesia privacy](https://www.cartesia.ai/legal/privacy).

## Controlled sample method

1. Give every provider the exact same two scripts below, unchanged, in Roman Hinglish.
2. Use one candidate voice per provider for both scripts. Keep model version and synthesis settings fixed; change only delivery instructions between conversational and cinematic samples.
3. Save the provider, model/version, reusable voice ID (if supported), settings, date, displayed cost, licence/data-policy URLs and output file hashes in a local audition manifest. Do not put credentials in the manifest.
4. Normalize playback loudness only. Do not change pitch, speed, EQ or denoise. These edits can conceal voice differences.
5. Assign random labels (A, B, C...) and hide provider/voice names during the first listening pass. Listen at the same volume and score each criterion below from 1 to 5.
6. For finalists, synthesize the same short passage twice with the same voice ID to check repeatability. Compare voice identity across both delivery modes; do not infer stable identity from a provider feature description alone.
7. Record pronunciation errors and artifacts verbatim. Do not rewrite a weak candidate's script to improve its score.

## Audition scripts

The documentary script describes a fictional example and must not be presented as factual reporting.

### A — Conversational assistant

> Hi, main Aarohi hoon. Agar tum ek naya idea explore kar rahe ho, to pehle uska goal clear karte hain. Phir available evidence check karenge, options compare karenge, aur uncertainty ko seedha label karenge. Agar koi important detail missing hui, main guess nahi karungi—tumse clarification poochungi. Chalo, ek step at a time.

### B — Cinematic documentary

> Is fictional demo mein ek game studio ne tutorial ka first level do minutes ka rakha. Test group ke kuch players ne steps skip kiye. Team ne ek instruction hata kar controls ko simple kiya. Phir usne wahi level dobara test kiya: kitne players finish karte hain, kitne beech mein rukte hain, aur kis point par confusion hota hai. Yeh real-world data nahi hai. Yeh sirf ek example hai: chhota test, clear metrics aur careful iteration milkar better design dikhate hain.

## Listening scorecard

Score each item from **1 (poor) to 5 (strong)**. Add a short note with a concrete example for every score of 1–3.

| Criterion | Weight | What to listen for |
|---|---:|---|
| Roman-Hinglish fluency | 25% | Hindi-English switching sounds natural; Roman-script words are pronounced correctly without awkward language resets. |
| Clarity and pronunciation | 20% | Hindi words, English terms and sentence endings are intelligible; no dropped or invented words. |
| Voice character fit | 15% | Clearly feminine, warm and approachable; not nasal, overly sharp or robotic. |
| Same-speaker consistency | 20% | Conversational and cinematic samples sound like one speaker; repeated synthesis does not noticeably drift. |
| Delivery control | 10% | Conversational sample feels natural; documentary sample is measured and engaging without exaggerated acting. |
| Technical reliability | 10% | No cut-offs, glitches or unexplained failures; duration and latency are recorded. |

Keep commercial-use rights, data/privacy terms, India eligibility and reusable-voice capability as separate **pass / unresolved / fail** gates. A strong listening score cannot override a failed or unresolved legal/privacy gate.

## Decision rule

- A candidate is eligible for user review only if Roman-Hinglish fluency and same-speaker consistency each score at least **4/5**, no other listening criterion scores below **3/5**, and all commercial/privacy/eligibility gates pass.
- Scores help compare samples; they do not approve a voice automatically. Himanshu makes the final choice after listening.
- If no candidate passes, document the failure and research a genuinely different provider family. Do not lower the gates to force a selection.
- After approval, separately record the selected provider/model/voice ID and exact terms in the identity asset register before integration. Do not change the locked avatar assets.

## Current state

The first free-tier API smoke sample used Gemini 3.8 Flash TTS with the prebuilt `Kore` voice and Script A. The second reused the same model, voice and exact script, changing only the delivery instruction to request a softer, warm, youthful adult-female style. This can alter delivery, but does not create or establish a persistent 19-year-old voice identity. The files are `storage/voice_audition/gemini-free-kore-7e9a964e.wav` (21.37 seconds) and `storage/voice_audition/gemini-free-kore-soft-f629128d.wav` (22.06 seconds); both are Git-ignored.

A separate emotion-range demo, `storage/voice_audition/gemini-free-kore-emotions-b990d8f6.wav` (28.65 seconds), uses the same prebuilt voice with four short Roman-Hinglish transcript segments and separate `speech_metadata.style` directions for happy, empathetic/sad, excited and surprised delivery. This follows Google's documented turn-level style control ([Gemini TTS guide](https://ai.google.dev/gemini-api/docs/speech-generation#controllable)); it is an exploratory style demo, not evidence that every emotional transition will sound natural in production. The demo is Git-ignored. On 2026-12-22, Himanshu approved this sound and delivery direction as Aarohi's canonical voice selection; it remains a prebuilt voice, not a custom voice. Provider data/commercial review and repeatability are still unresolved gates before production integration. No package was installed; actual API billing was not verified.

Himanshu reported that the original emotion demo did not convey the feelings clearly enough and pointed to `gemini-free-kore-repeat-2-e7ff1979.wav` as the soft/natural sound reference. The v2 sample, `storage/voice_audition/gemini-kore-emotions-v2-757dac82.wav` (25.99 seconds), kept the exact original four-line transcript and prebuilt `Kore` voice, with more explicit per-line emotion cues. Himanshu then reported that v2 lost the desired soft feel and preferred the original `gemini-free-kore-emotions-b990d8f6.wav`. The original remains the approved soft/emotional tone reference; v2 is rejected. Future prompts should keep the original softness and add only subtle emotional cues. Both files are Git-ignored; neither replaces or changes the canonical WAV.

On 2026-12-22, two repeatability samples used the same generic Roman-Hinglish Script A, prebuilt `Kore` and exact soft/conversational `speech_metadata.style` prompt: `storage/voice_audition/gemini-free-kore-repeat-1-82b7c537.wav` (17.65 seconds) and `gemini-free-kore-repeat-2-e7ff1979.wav` (17.83 seconds). Both are valid mono 24 kHz, 16-bit WAVs and Git-ignored. Himanshu prefers repeat-2's softness/quality and reports the two samples do not sound like the same speaker; the fixed-prompt repeatability gate therefore **failed**. Google currently lists TTS as free of charge on its Free Tier, while unpaid prompts/responses may be used to improve products and may be human-reviewed. The key project's active-billing status was not observable from these calls, so zero cost is not confirmed; `free` in the filenames is not billing evidence. See [official pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash-tts) and [Gemini API Terms](https://ai.google.dev/gemini-api/terms). No production integration was made.
