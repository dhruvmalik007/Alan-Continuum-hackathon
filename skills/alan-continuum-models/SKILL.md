---
name: alan-continuum-models
description: |
  The three-model stack for Alan Continuum: Phonon 40M TTS, Kyutai STT, and Claude on Bedrock.
  Use when answering what runs where and why, what can be fine-tuned (and what legally cannot),
  which papers to cite, or how the stack scales to 100k users. Covers verified licences,
  measured real-time factor, the fine-tuning procedure that is blocked and by what, and the
  prompt constraints that are the safety contract. Trigger phrases: fine-tuning, fine tune,
  licence, CC BY-NC, Phonon, Kyutai, Bedrock, papers, arXiv, scale, cost per user.
license: MIT
---

# The three models

Verified against vendor sources on **2026-11-27**. Numbers marked "measured" come
from `moshi-lite/specs/14-phonon-on-device.md` in the build this kit came from.

| # | model | role | runs | licence | fine-tunable |
|---|---|---|---|---|---|
| 1 | Phonon 40M (Gradium) | text → speech | **phone**, ONNX | **CC BY-NC 4.0** | **no** — legal, not technical |
| 2 | kyutai/stt-1b-en_fr | speech → text | Modal GPU | CC BY 4.0 | yes (LoRA), but no corpus today |
| 3 | Claude Sonnet/Haiku on Bedrock | the turn | API | commercial | no; prompt only |

## Lead with the licence, not the architecture

**Phonon 40M is non-commercial.** Released 20 Oct 2026 by Gradium; 31M and 40M
sizes; five single-language checkpoints plus multilingual; built on Kyutai's
Pocket TTS and the Mimi codec. **Phonon 31M (English) is Apache 2.0; the 40M
models are CC BY-NC 4.0.**

Consequence: the French voice cannot ship inside Alan without a Gradium licence.
Say this in the pitch. Being caught on a licence during a health-tech pitch is
worse than not having the feature.

Fine-tuning is doubly blocked: a derivative of CC BY-NC weights is still
non-commercial, *and* no training code is published for the released
checkpoints (it is a distilled student; re-distilling needs the teacher).

**What you can tune instead:** the conditioning. `duration_delta` (speaking rate)
and voice id, driven by affect and open symptom threads. Slow and calm on
distress; brisk otherwise. That is a real, shippable lever and it needs no
weights.

## Fine-tuning ASR: possible, and why not today

The model is fine. The **data** is the blocker: `DECLICS2016` (French hospital
consultations) is gated, CNIL-controlled patient speech.

Do not train tomorrow. Describe the procedure and show you know the corpus
exists — that is a stronger slide than a broken fine-tune.

If you get more time:

1. **Data.** DECLICS2016 for acoustic domain. Without gating: Common Voice FR
   (age-filtered) and VoxPopuli FR.
2. **Method.** LoRA on encoder attention, `r=16`, `alpha=32`, **frozen
   language-model head**. 1B is small enough for full fine-tuning, but LoRA
   survives a 24 GB GPU and does not destroy the bilingual prior.
3. **Objective — not WER.** **Entity error rate on drug names and numbers**:
   `Lasilix`, `Kardégic`, `Metformine`, `68 kilos`, `deux comprimés`. A general
   model handles *"je suis tombée"* fine and mangles `Kardégic` into
   `cardégique`. That error is the one that matters clinically.
4. **Cheaper alternative, do this instead if you have an hour.** Per-call phrase
   biasing seeded from the patient's medication list. The ASR accepts a phrase
   list; `bias_terms` in the temporal-memory design does exactly this. No
   training, no licence question, immediate gain on the exact failure mode.

### Papers to cite

- **Moshi** — Défossez et al., *Moshi: a speech-text foundation model for
  real-time dialogue*, **arXiv:2410.00037**. Full-duplex + Mimi.
- **LoRA** — Hu et al., *LoRA: Low-Rank Adaptation of Large Language Models*,
  **arXiv:2106.09685**. The adaptation method.
- **Whisper** — Radford et al., *Robust Speech Recognition via Large-Scale Weak
  Supervision*, **arXiv:2212.04356**. The baseline, and the paper that
  established weak supervision at scale for ASR.
- **DECLICS** — cite the corpus (Bigi et al., French linguistics literature), not
  a model paper.

## Why TTS is local and STT is remote

The asymmetry is the architecture, and it is defensible in one sentence:

- **TTS latency is audible.** A 400 ms gap before the voice starts reads as a bad
  line. The 40M model fits on a handset, so it runs there.
- **STT latency is invisible.** The patient just stopped talking; 200 ms is
  nothing. Keeping 1B parameters off the phone is worth it.

The privacy cost is that audio leaves the phone — mitigated by not retaining it
server-side, and by redacting the **transcript on the device** before it is sent.

**Measured on a Samsung A226B:** `{"audio_s":4.00,"synth_ms":2942,"decode_ms":969}`
→ **RTF ≈ 0.98**, with no KV cache. That number is what makes on-device TTS
credible; quote it, and note it is the weakest device in the fleet.

## The turn, and the constraints that are the contract

Gate verdict + state card + utterance → one reply, French, bounded.

Never drifts from these four:

1. Never name a diagnosis.
2. Never change a dose.
3. Never say "you should stop taking".
4. **On `URGENT`, the reply is the gate's fixed script**, not the model's words.

Number 4 is not negotiable. The model must not have the opportunity to soften an
emergency.

Prompt is versioned in the repo with a test asserting each prohibition is
present. That is the closest thing to "fine-tuning" available on a hosted model,
and it is the right tool: it is diffable and reviewable.

## Scaling to 100k users — the number with its inputs

Per user per day: one Bedrock turn (~1k tokens) + one STT minute + **zero GPU for
TTS** (it is on the phone).

At 100k users: **a few thousand dollars per day on demand**, dropping roughly an
order of magnitude if non-urgent check-ins batch overnight.

The architecture claim that makes it work: **state is per-phone**, so there is no
shared vector database to scale and no cross-tenant leak surface to design
around. The cloud holds `{mem_ref, due_at, checked_in}`.

**Never say "cheap at scale" without the inputs.** That is the claim a judge
correctly disbelieves.

## Answering "did you fine-tune anything?"

> "No, and here is why: the TTS weights we use are non-commercial, and the corpus
> that would justify ASR fine-tuning is gated patient speech. What we did instead
> was condition the voice on patient state — measurable today, licensed today —
> and version the prompt constraints as a test. We can tell you exactly what we
> would do with another month."

That answer is stronger than any demo, because it shows you know which parts are
engineering and which are aspiration.
