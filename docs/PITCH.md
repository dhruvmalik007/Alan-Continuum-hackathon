# Pitch — 6 slides, 4 minutes

**Rendered deck:** open [`deck.html`](deck.html) in Chrome → Cmd-P → "Save as PDF",
A4 landscape, margins **None**, background graphics **ON**. Or use the committed
[`deck.pdf`](deck.pdf) (6 pages, 1280×720).

`deck.html` is self-contained — no CDN, no build step, works offline. Verified
rendering: 6 slides, all within 1280×720 with no overflow.

The arc: **a number, a problem, a demo, a proof, a moat, an ask.**

The demo is the argument. Slides exist so the audience keeps up.

---

## Slide 1 — The number

> ### 1,4 M
> personnes de 80 ans et plus vivent seules en France
>
> En 2024 : **174 824 hospitalisations pour chute** chez les 65 ans et plus.
> La lettre de sortie dit « pesée quotidienne, médecin à J+7, infirmière chaque
> semaine ». Pour quelqu'un qui vit seul, c'est une feuille de papier.

**Speaker notes.** 1,435,853, from INSEE RP 2023 × DREES via our own pipeline —
not a market report. 35% of everyone over 80. The fall figure is Santé publique
France (BEH 2026), and it is the *specific* failure this product catches, which is
why it replaced an earlier unsourced claim about hospitalisation rates.

Do not say "the elderly". Say "someone's mother".

Do not say "the elderly". Say "someone's mother".

---

## Slide 2 — The gap

> Alan Mo answers *"I have a question"*.
>
> Nobody answers *"nobody has called me since Tuesday"*.

| | Alan Mo | ALF (this) |
|---|---|---|
| initiated by | the patient | **the care plan** |
| modality | chat | **voice, no screen** |
| population | smartphone-comfortable | **80+, post-op, alone** |
| failure mode | question unanswered | **fall unnoticed** |

**Speaker notes.** This is the complementarity slide. We are not competing with
Alan Mo — we are the package you add when the member is 84 and stopped opening
apps. Alan Mo earns trust; ALF spends it on the people who need a phone call, not
a chat window.

That framing is what gets you taken seriously as an add-on rather than dismissed
as a clone.

---

## Slide 3 — The demo *(live, 90 seconds)*

> **The call.** You say « je suis tombée cette nuit, j'ai très mal à la hanche. »
>
> Phone: *urgent French reply, tells you to call 15.*
>
> **The alert.** The relative's phone buzzes:
> *« Alerte du suivi Alan. Votre proche a dit : … »*

**Speaker notes.** Do not narrate the tech. Let them hear the voice and watch the
second phone. Those two moments are the pitch.

Then one sentence: *"That took eleven seconds, and nobody had to open an app."*

**Fallback.** If the mic fails: play the pre-recorded video, keep talking, and
show the Telegram message with its timestamp.

---

## Slide 4 — Why you can trust it *(the slide that wins)*

> **The gate is not the model.**
>
> ```
> seed/safety/rules.py — 282 lines, 39 tests
> "je suis tombée"         → URGENT
> "je ne suis pas tombée"  → fast      ← negation
> "je peux prendre de l'ibuprofène ?" → BOUNDARY
> ```

Three points, in this order:

1. **Auditable.** A pharmacist can read the rule set in ten minutes and disagree
   with it. You cannot do that with a model.
2. **The model never writes the emergency.** On URGENT the reply is fixed copy;
   the model's draft is discarded. A model that can soften an emergency
   eventually will.
3. **It fails loudly.** A truncated rule file raises at import, because a gate
   that silently stops escalating is more dangerous than a service that will not
   start.

**Speaker notes.** If there is one technical slide that earns credibility, it is
this one. Say the words "we did not use an LLM for the safety decision".

---

## Slide 5 — Why you can trust it with her data *(live, 30 seconds)*

> **What leaves the phone:**
> ```
> member_ref · due_at · checked_in · day_index · total_days
> ```
>
> Five fields. No symptom. No name. No mood.

Then:

- Symptoms, medications, history stay on the handset.
- Identifiers are stripped **on the device** before any request — names, phones,
  dates, postcodes.
- The vector store is local, so there is no shared database of patients to breach.

**Speaker notes.** Show the real payload from the running system if you can. A
live capture beats a diagram by a wide margin, and it is the single most
persuasive artefact you have.

The scaling line, if asked: *"state being per-phone is why 100k users is a
billing question, not an architecture question."*

---

## Slide 6 — What is next, honestly

> **Shipped today:** gate, voice loop, relative alerts, PRADO schedule.
>
> **Next 30 days:** ASR fine-tuning on drug-name error rate; Phonon commercial
> licence; clinical validation with a geriatrician.
>
> **Not claimed:** we did not fine-tune a model today.

**Speaker notes.** This slide is a credibility move, not a hedge. State the
licence constraint before a judge finds it:

- Phonon 40M is **CC BY-NC 4.0** — non-commercial. Shipping needs a Gradium
  licence or a different voice.
- The corpus that would justify ASR fine-tuning (DECLICS2016) is gated,
  CNIL-controlled patient speech. We know what we would do with it.

Ending on a limitation you volunteered is stronger than being caught on one.

---

## Numbers to have ready, not on slides

| question | answer |
|---|---|
| "How many users?" | 1.4M addressable; 202k in Île-de-France alone |
| "What does it cost per user?" | one turn + one STT minute + zero GPU for TTS; a few thousand dollars/day at 100k, an order less if non-urgent checks batch |
| "Why on-device TTS?" | 4.00 s of speech in 3.91 s on a Samsung A226B — RTF 0.98, measured |
| "Why not fine-tune?" | TTS weights are non-commercial; the ASR corpus is gated. We condition the voice instead — rate and voice follow patient state |
| "What if the phone is off?" | the missed check-in is an event; the relative hears about it |
| "Is this medical advice?" | no. The gate escalates; it never diagnoses. `fin_de_vie` is the only category requiring a human, and it never runs unattended |

## Delivery notes

- **Four minutes.** Rehearse to 3:30 so a stumble does not cost the ending.
- **Lead with the number**, not with the architecture.
- **Say "her", not "the patient".** It is a person.
- **Never demo more than four things.** Four working beats beat eight promised.
- The last sentence should be the limitation, not a slogan. It is what they
  remember.
