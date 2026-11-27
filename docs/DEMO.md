# Demo runbook

Rehearse this until it is boring. The two beats that land are **the phone
speaking** and **the second phone buzzing** — everything else is support.

## Kit, laid out before you present

| item | state |
|---|---|
| Phone A (patient) | app installed, logged in, profile + document done, **charging cable in** |
| Phone B (relative) | Telegram logged in, bot chat open, **notifications unmuted** |
| Laptop | `make demo` terminal open in `seed/safety` |
| Pre-recorded video | of the working call, queued and paused |
| Screenshots | `docs/img/` — Telegram alert with timestamp, PRADO panel |

Test the whole thing **once at 16:45**, then do not touch the phone again.

---

## Pre-flight, 2 minutes before

```bash
# 1. phone attached and awake
adb devices                          # must list the handset
adb shell input keyevent 224         # wake screen

# 2. agent warm (Modal cold start is ~3 s and looks like a hang)
curl -s $AGENT_URL/health | head -c 120

# 3. Telegram reachable
curl -s "https://api.telegram.org/bot$TOKEN/getWebhookInfo" | grep -o '"pending_update_count":[0-9]*'

# 4. the gate, on stage, with no app at all
make demo
```

If step 1 fails, **stop and fix the cable**. Everything else has a fallback; the
device does not.

---

## The script

### Beat 1 — the call (0:00–0:50)

1. Open the app. Home reads **Bonjour Jeanne**.
2. Tap **Appeler Léa**.
3. Say clearly, into the phone: **« Je suis tombée cette nuit et j'ai très mal à
   la hanche. »**
4. It replies with the urgent script — *appelez le 15 ou le 112*.

**Say nothing while it speaks.** The silence is more convincing than narration.

> If it says *"Je n'ai pas entendu"*: that is the recogniser hearing silence, not
> a bug. Say it again, slightly louder. Do not start explaining.

### Beat 2 — the alert (0:50–1:20)

5. Pick up Phone B. The message is there:
   *« Alerte du suivi Alan. Votre proche a dit : … »*
6. Hold it up. One sentence: *"That is her daughter's phone, eleven seconds
   later, and Jeanne did not have to press anything."*

### Beat 3 — the gate (1:20–2:10)

7. Laptop, terminal, `make demo`. Three lines appear:

```
"je suis tombée cette nuit…"   → urgent,  chute
"je ne suis pas tombée"        → fast,    None
"je peux prendre de l'ibuprofène ?" → boundary
```

8. *"282 lines of rules, 39 tests. A pharmacist can read this and argue with it.
   You cannot do that with a model — which is why the safety decision is not made
   by one."*

### Beat 4 — what leaves the phone (2:10–2:50)

9. Show the payload (screenshot or live):

```
member_ref · due_at · checked_in · day_index · total_days
```

10. *"Five fields. No symptom, no name. Her clinical state never leaves the
    handset — which is also why scaling to a hundred thousand users is a billing
    question, not an architecture one."*

### Beat 5 — the follow-up (2:50–3:20)

11. App → **Suivi**: *Jour 0 sur 30 · Phase aiguë · Prochain point : 28 nov., 09:30*.
12. *"This is the published PRADO protocol, not our guess: twice daily for thirty
    days, GP at J+7, nurse weekly. If she misses one, her daughter hears about
    that too."*

### Beat 6 — close (3:20–3:50)

13. Slide 6. Say the limitation out loud:

> *"The voice we use is non-commercial — CC BY-NC. Shipping it inside Alan needs
> a licence. And we did not fine-tune a model today, because the corpus that
> would justify it is gated patient speech. We can tell you exactly what we would
> do with another month."*

**Stop talking.** Do not fill the silence with a summary.

---

## Fallbacks, in order of likelihood

| what breaks | do this | do not |
|---|---|---|
| ASR hears nothing | repeat once, then switch to the video | explain the ASR in detail |
| `/turn` slow / 503 | say "cold start", show the gate in the terminal | apologise and stall |
| Telegram silent | show the screenshot with its timestamp | open a terminal to debug on stage |
| Phone disconnects | **it is on the cable** — this is why | blame the venue |
| Laptop dies | Phone B has the alert; phone A has the app | reboot in front of them |
| Everything fails | the gate demo still works with no app, no network, no phone | cancel the demo |

The gate runs on a laptop with **no network and no phone**. That is the floor:
even in the worst case there is a working safety system to show.

---

## Questions you will get, and the honest answers

**"Is this a medical device?"** No. It escalates; it never diagnoses or changes a
dose. The output on an urgent turn is fixed text, not model-generated.

**"What about false positives?"** Real cost, and the reason `BOUNDARY` does not
wake anyone: a medication question routes to a human, not the 15. Waking a
daughter at 3 a.m. for "can I take ibuprofen" trains her to ignore the channel.

**"What if she's confused and says something harmless?"** The gate is lexical, so
it will fire on *"je suis tombée"* said as a joke. That is the correct trade: a
false alert costs a phone call; a missed fall costs more.

**"Why not fine-tune?"** Two independent blockers — the TTS weights are
non-commercial, and the ASR corpus is gated. We condition the voice instead:
rate and voice follow patient state. That is shippable today.

**"How is this Alan and not a competitor?"** It is initiated by the care plan,
not the patient, and it is voice-first with no screen. It is the package Alan
sells to the family of an 84-year-old, alongside Mo.

**"Can it handle 100k users?"** The state is per-phone, so there is no shared
patient database to scale or to breach. The cloud holds `{mem_, due_at,
checked_in}` — shardable, and a far simpler legal surface than a health-data
store. The cost is a Bedrock call and an STT minute per user-day.

---

## What to leave running, after

- The app on the phone, on the Suivi tab (the PRADO panel is the best-looking
  screen and it is *data*, not a mockup).
- Phone B, on the Telegram thread with the alert visible.
- The laptop, on `make demo`'s output.

People walk up after a pitch and look at screens. Make the three screens that
prove something the ones they see.
