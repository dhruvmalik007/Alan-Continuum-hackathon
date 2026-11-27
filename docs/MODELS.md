# The three models — verified facts, deployment, and what can be fine-tuned

Every claim below was checked against the vendor source on **2026-11-27**. Where
a number comes from a measurement in yesterday's working tree, the file is
named. Where something is a plan rather than a fact, it says so.

---

## Summary

| # | Model | Role | Where it runs | Licence | Fine-tunable? |
|---|---|---|---|---|---|
| 1 | **Phonon 40M** (Gradium) | text → speech | **On the phone**, ONNX Runtime | **CC BY-NC 4.0** | No — and that is a legal answer, not a technical one |
| 2 | **kyutai/stt-1b-en_fr** | speech → text | Modal GPU | CC BY 4.0 | Yes, LoRA — described below |
| 3 | **Claude Sonnet / Haiku** via Amazon Bedrock | the turn | Qovery-reachable API | commercial | No. Prompting only |

**The one-line architecture:** speech recognition and synthesis are small and
local-or-near; the reasoning is rented. That is what makes it cheap at a hundred
thousand users.

---

## 1. Phonon 40M — the voice

**Verified.** Phonon is Gradium's family of small on-device TTS models, released
**20 October 2026** in 31M and 40M sizes, five single-language checkpoints plus
a multilingual one. It **builds on Kyutai's Pocket TTS and the Mimi codec**, and
is distilled from a larger Phonon teacher. The 40M models are **CC BY-NC 4.0**;
Phonon 31M (English) is Apache 2.0.

> That licence distinction matters for this pitch and you should say it out loud:
> **the 40M French voice is non-commercial.** For a hackathon that is fine. As a
> product shippable inside Alan, it needs either a commercial licence from
> Gradium or the Apache-2.0 31M English checkpoint plus a French voice strategy.
> Claiming "we can ship this" would be wrong.

### How it actually runs

This is the part that sounds implausible and is nonetheless measured. From
`moshi-lite/specs/14-phonon-on-device.md`, on a **Samsung SM-A226B** (Android 13,
arm64-v8a):

```
{"frames":50,"audio_s":4.00,"synth_ms":2942,"decode_ms":969,"rms":0.1874}
```

**RTF ≈ 0.98** — 4.00 s of speech synthesised in 3.91 s, on the weakest phone in
the fleet, with no KV cache. Audio is a valid 24 kHz WAV, RMS 0.187.

Three ONNX graphs, not one, because `generate` is data-dependent (each frame
consumes the previous latent and stops on an EOS decision). A single exported
graph would need that loop traced inside the graph, which is where both export
paths failed. The loop stays in Rust; three graphs are exported and
parity-checked individually:

| graph | inputs → outputs | parity vs torch |
|---|---|---|
| `phonon_step2.onnx` | `input_ids`, `audio_latents` → `hidden`, `eos` | 5.2e-06 |
| `phonon_flow.onnx` | `noise`, `condition` → `velocity` (one Euler step) | 7.1e-07 |
| `phonon_codec.onnx` | `latents` → 24 kHz waveform | 1.9e-07 |

**Four export findings, each of which cost a failed attempt** (spec 14):

1. **Export in float32.** ORT has no bf16 kernel for `Where` — a bf16 graph loads
   and then refuses to run.
2. **`use_cache=False`.** The lazy KV cache emits an untraceable
   `aten::full … Device` node.
3. **`dynamo=True`.** The legacy TorchScript path cannot serialise a `device`
   argument on `torch.full`; `torch.export` can. Needs `onnxscript`.
4. **`dynamic_axes` is mandatory**, or the exporter bakes in the prompt length
   and every later frame fails with `Got: 5 Expected: 4`.

### Footprint, and the lever

~**226 MB** total: 116 (backbone) + 36 (flow) + 39 (codec) + 35 (ORT arm64).
Almost all fp32 weights. Int8 on the backbone and flow head should land near
60 MB; the codec should stay fp16 because audio quality is perceptually
sensitive there.

### Fine-tuning: not available

Two independent reasons, and you should lead with the first:

1. **Licence.** CC BY-NC 4.0 forbids commercial use of the weights and of
   derivatives. Fine-tuning would produce a derivative we still could not ship.
2. **No training code published** for the released checkpoints. It is a distilled
   student; re-distilling needs the teacher.

What *is* tunable is the **conditioning**, and that is where the voice of the
product actually lives: `duration_delta` (rate) and voice id, driven by a
prosody plan derived from affect and the open symptom threads. Yesterday's
`tone.rs` and `prosody.rs` do exactly this — slow and calm on distress, brisk
otherwise. That is a real, shippable lever and it needs no weights.

**For the deck:** "We do not fine-tune the voice; we condition it. Speaking rate
and voice follow the patient's state, which is measurable today and licensed
today."

---

## 2. kyutai/stt-1b-en_fr — the ears

**Verified.** Kyutai's streaming STT, `kyutai/stt-1b-en_fr`, bilingual
English/French, served through `transformers ≥ 4.53`. Deployed in
`deploy/stt/` as a Modal GPU service with a wire protocol compatible with the
mobile client (`deploy/stt/server.py`).

Moshi, the parent model, is a **speech-text foundation model and full-duplex
dialogue framework** built on the Mimi streaming codec (arXiv:2410.00037). The
full-duplex property is what makes sub-200 ms turn-taking possible; we use only
its STT sibling, because our turn logic is the gate, not a dialogue model.

### Why STT is remote and TTS is local

Asymmetry worth explaining in one slide:

- **TTS must be local** because latency is audible. A 400 ms gap before the
  voice starts reads as a bad line, and the 40M model fits on a phone.
- **STT can be remote** because the patient has just stopped talking and a
  200 ms wait is invisible. It also keeps the 1B parameters off the handset.

The privacy cost is that audio leaves the phone. Mitigated two ways, both
already implemented: audio is not retained server-side, and the *transcript* is
redacted on the device before it is sent anywhere (`seed/privacy/`).

### Fine-tuning: possible, and here is the procedure

Unlike Phonon, this one is a plain speech model with public training tooling.
**But — and this is the honest part — there is no labelled French elderly
consultation corpus available in one day.** `DECLICS2016` is the right corpus
and it is gated (patients' real voices, CNIL-controlled). So:

**Do not train tomorrow.** Describe the procedure and the evidence that the
corpus exists. That is a stronger slide than a broken fine-tune.

If you get more time, the procedure is:

1. **Data.** `DECLICS2016` (French hospital consultations, gated) for acoustic
   domain; the Thryve synthetic wearable set is *not* speech and is irrelevant
   here. For French elderly speech without gating, the realistic sources are
   Common Voice FR (age-banded if you filter) and VoxPopuli FR.
2. **Adaptation.** LoRA on the encoder attention (`r=16`, `alpha=32`), keeping
   the language-model head frozen. 1B parameters is small enough that full
   fine-tuning is possible but LoRA is the right default: it survives a 24 GB
   GPU and does not destroy the bilingual prior.
3. **The actual objective.** Not WER. **Entity error rate on drug names and
   numbers** — `Lasilix`, `Kardégic`, `Metformine`, `68 kilos`, `deux
   comprimés`. A general model handles "je suis tombée" fine; it mangles
   `Kardégic` into `cardégique`. That error is the one that matters clinically.
4. **Domain biasing without training** — do this one tomorrow if you have an
   hour. The ASR accepts a phrase list per call, seeded from the patient's
   medication list. That is `bias_terms` in `specs/07-temporal-memory.md`, and
   it is cheaper and safer than fine-tuning.

**Papers to cite:**

- **Moshi** — Défossez et al., *Moshi: a speech-text foundation model for
  real-time dialogue*, arXiv:2410.00037. The full-duplex + Mimi architecture.
- **LoRA** — Hu et al., *LoRA: Low-Rank Adaptation of Large Language Models*,
  arXiv:2106.09685. The adaptation method.
- **Whisper** — Radford et al., *Robust Speech Recognition via Large-Scale Weak
  Supervision*, arXiv:2212.04356. The baseline everyone compares to, and the
  paper that established weak supervision at scale for ASR.
- **DECLICS** — the corpus itself is documented in French linguistics
  literature (Bigi et al.); cite the corpus, not a model paper.

---

## 3. The decision model — the turn

Two layers, and the *order* is the product.

### Layer A — the deterministic gate (not a model)

`seed/safety/rules.py`, 282 lines. Decides `URGENT` / `BOUNDARY` / `NORMAL`
from the transcript before any language model is involved.

**Why this is not negotiable:** a rule that says "a fall plus head trauma plus
anticoagulant is urgent" can be read by a clinician and argued with. A model
that produces the same verdict cannot. In a regulated product the first is
defensible and the second is not, regardless of accuracy.

The measured cost: it misses paraphrase ("je me suis retrouvée par terre" if
the rule only knows "tombée"). That is a known limitation, and the answer is
more rules, not a model — because the failure mode of a missing rule is visible
and fixable, and the failure mode of a wrong model is neither.

### Layer B — Claude Sonnet / Haiku on Amazon Bedrock

**Verified from `final-day-instructions.md`:** Claude Sonnet and Claude Haiku,
both vision-capable, **$150 of Bedrock budget per team paid by Qovery**, and the
AI key works in Claude Code too. Embeddings are **Amazon Titan**.

The turn: gate verdict + state card + patient utterance → one reply, French,
bounded, never diagnostic.

**Prompt constraints that must not drift** (they are the safety contract):

- Never name a diagnosis.
- Never change a dose.
- Never say "you should stop taking".
- If the gate says `URGENT`, the reply is **the gate's own script**, not the
  model's words. `URGENT_RESPONSE` is fixed text. This is deliberate: the model
  must not have the opportunity to soften an emergency.

### Fine-tuning: no, and here is what to do instead

Bedrock-hosted Claude is not fine-tunable by us. What is tunable and *should*
be:

- **The system prompt**, versioned in the repo, with the constraint list above
  as a test (`tests/test_prompt_contract.py` style — assert the prompt contains
  each prohibition).
- **The state card**, which is assembled deterministically from threads and
  documents. That is where "the agent knows this patient" actually comes from —
  not from model weights.

### Scaling to hundreds of thousands of users

The architecture that makes this claim defensible, using yesterday's workspace as
the reference:

```
phone (state)  ──►  Qovery / EKS (France)  ──►  Bedrock (Claude)
   │                      │
   │                      ├──► Telegram  (alerts, frequency-gated)
   └─ local vector store  └──► Postgres    (mem_ refs, due dates, audit)
```

- **State is per-phone.** The vector store is local, so there is no shared
  vector database to scale and no cross-tenant leakage to design around. That
  single decision removes the hardest scaling problem.
- **The cloud holds references, not records.** What scales is rows of
  `{mem_ref, due_at, checked_in}` — cheap, and legally far simpler than scaling
  a health-data store.
- **Notifications are event-driven.** A missed check-in is an event on the
  reconcile table, not a cron scanning users. One queue, one consumer.
- **Cost.** Per user per day: one Bedrock turn (~1k tokens) + one STT minute +
  zero GPU for TTS. At 100k users that is a few thousand dollars a day on
  demand, and it drops an order of magnitude with a nightly batch for the
  non-urgent check-ins. **State the number and its inputs**, do not hand-wave.

---

## What to say when the judge asks "is this real?"

Because this is the question that decides the pitch:

> "The gate is 282 lines of rules with tests. The voice runs on the phone at
> real-time factor 0.98, measured. The redaction is a tested port with a shared
> fixture against the Rust original. The schedule is the published PRADO
> protocol as data. The only thing we are *not* claiming is that we fine-tuned a
> model, because the TTS weights we use are non-commercial and the corpus that
> would justify ASR fine-tuning is gated. We can tell you exactly what we would
> do with another month."

That answer is stronger than any demo, because it shows you know which parts are
engineering and which are aspiration.

---

## Sources

- [Phonon 40M — LLM Reference](https://www.llmreference.com/model/phonon-40m)
- [Phonon by Gradium — model family, licences](https://www.llmreference.com/model-family/phonon)
- [Gradium Phonon: On-Device Text-to-Speech](https://gradium.ai/content/gradium-phonon-on-device-tts)
- [Open-Sourcing Phonon: Frontier On-Device TTS Models](https://gradium.ai/blog/release-phonon-open-weight)
- [Moshi — kyutai-labs/moshi (GitHub)](https://github.com/kyutai-labs/moshi)
- [Moshi: a speech-text foundation model for real-time dialogue — arXiv:2410.00037](https://arxiv.org/abs/2410.00037)
