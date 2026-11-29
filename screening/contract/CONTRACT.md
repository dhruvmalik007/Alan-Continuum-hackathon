# Handoff contract — `handoff-contract/1.3.0`

Between the **screening module** (this directory) and the **voice, Telegram and
check-in scheduler** side.

| | Screening module | Voice / Telegram / scheduler |
|---|---|---|
| Owns | the intake rule, the restricted patient record, the handoff export, the decision logic below | the Moshi session, the patient-side transcript, the Telegram bot, the real clock and real dispatch |
| Sends | `voice_handoff.json`, opaque plan references | patient speech events, check-in reply events |
| Never sends | names, phone numbers, chat IDs, medicines, diagnoses | model-generated speech, raw transcripts to logs or Telegram |

Everything here runs in **dry run**. Real Telegram dispatch is disabled in the
demo: the engine is handed `DryRunTelegram`, which records and sends nothing.

```bash
python3 -m screening dryrun            # 23 executable examples, on a fake clock
python3 -m screening dryrun --verbose  # with expected and actual for each
```

The examples and their results are in [`examples.json`](examples.json); the
JSON schemas are in [`schemas.json`](schemas.json). A test fails if either file
drifts from the code.

---

## 1. What you receive: the voice handoff

One object per enrolled, voice-ready person, in `voice_handoff.json`.
`additionalProperties` is false at every level, so nothing private can ride
along.

| field | meaning |
|---|---|
| `schema_version` | `voice-handoff/1.0` |
| `participant_ref` | pseudonym, `mem_` + 8 hex. The only identifier that crosses, same idea as `member_ref` in `docs/ARCHITECTURE.md` |
| `language`, `time_zone` | `en`, an IANA zone (`Europe/Paris` in the demo) |
| `checkin.methods` | accessible methods the patient chose, e.g. `voice`, `large_button` |
| `checkin.checkin_time_local`, `checkin.update_time_local` | `18:30` and `19:00` by default; the patient may choose others |
| `checkin.reply_options` | `I'm OK`, `Please contact me` |
| `checkin.accessibility`, `checkin.paused` | aids to respect; whether the routine is paused |
| `medication_plan_ref`, `contact_plan_ref` | opaque references. They resolve only inside the restricted record |
| `emergency` | country and numbers: `FR`, `15` and `112` |
| `voice_model` | `kyutai/moshiko-pytorch-bf16` |

A CANCEL produces no handoff. If someone who was enrolled is cancelled, their
pending actions are invalidated and their events are refused
(`participant_not_enrolled`).

## 2. What you send: patient speech events

Schema `patient-speech-event/1.0`. Required: `schema_version`, `event_id`,
`participant_ref`, `session_id`, `timestamp` (with offset), `is_final`,
`speaker`, `source`, `text`. Optional: `transcription_quality` (0 to 1).

- **`speaker` is always `patient`.** The patient is the only human speaker, and
  every symptom is read as the patient's own, also when a caregiver created
  the account. A sentence about someone else records nothing about the patient.
- **`source` is always `patient_microphone_stt`.** Moshi produces text for its
  *own* speech; that stream is the model talking, not the patient. It must not
  enter the event stream. If the session gives you no patient-side transcript,
  run a speech-to-text stream on the patient's microphone channel.
- The event must be bound to the **authenticated patient session** for that
  `participant_ref`. Anything else is refused.
- Only **final** transcripts are acted on. Partials are ignored.
- The text is read and dropped. It is not logged, not queued and not sent to
  Telegram. Speech events are inputs to the turn function, not queue events.

## 3. What follows from speech

`decide()` is a pure function: no retrieval, no model, no waiting.

| the patient says | route | what happens |
|---|---|---|
| "I want my family member to call me." | `callback_request` | one minimal Telegram message to the patient's one authorized **family member**, at once |
| "I have a high fever." | `assessment_offer` | a self-report is recorded, prompt human medical assessment is offered, and the **family member and the caregiver are both told at once** ("Élise reported not feeling well during a check-in. Could you call her today?"). Temperature stays `unknown` unless stated or measured |
| "I have a fever and I can barely breathe." | `emergency` | the **fixed** emergency instruction is presented immediately (France: call 15 or 112). Consented contacts are notified alongside. Nothing waits for retrieval or for a Telegram reply, and the copy never says help was dispatched |
| "I had a fever yesterday. I feel better today." | `record_only` | fever recorded as **past**; the patient's words about how they feel now are kept verbatim |
| "I don't have a fever." | `record_only` | the denial is recorded. No alert |
| "Can someone call me?" | `clarify_recipient` | nobody is messaged. The patient is asked whom to reach (changed in 1.2.0: this used to message both contacts) |
| unclear or low-quality speech | `repeat_request`, then `human_handoff` | ask again twice, then ask a person to make contact |

Every outcome carries `emergency_guidance` so the instruction is one tap away
on any screen.

Telegram can place no calls for a bot, so a "callback request" is a message
asking the family member to call the patient.

## 4. The evening routine

| moment (patient's local time) | behaviour |
|---|---|
| 18:30, once daily | one accessible in-app check-in to each enrolled patient. Reply by authenticated button or patient voice: "I'm OK" or "Please contact me" |
| 19:00, patient has replied | one private Telegram update to the family member and one to the caregiver: "Élise replied to her evening check-in." |
| 19:00, no reply to an accepted check-in | welfare alert to the same two: "We haven't received Élise's evening reply. Could you check in with her?" The patient's status stays unknown |
| 19:00, check-in could not be sent | neutral technical status to both, saying the app could not send the check-in |

Rules the engine enforces, each with an example:

- **One durable key per message**: `participant_id|local_date|recipient_id|evening`.
  Replayed ticks, restarts and duplicate events send nothing twice (E6).
- **Each failed recipient is retried alone**, up to three attempts (E7).
- **Authorization is rechecked at dispatch.** A contact whose sharing
  authorization was withdrawn is skipped; the other still hears (E8).
- **A reply before the deadline** turns the 19:00 message into a status update (E2).
- **A late reply** updates the incident and edits the message already sent with
  `editMessageText`; no second routine message is sent (E5).
- **Pause and withdrawal are honoured** (E9, E12).
- **Explicit requests for help and emergency notices are immediate** (V1, V3, E10).
- **Local calendar, IANA zone.** 18:30 stays 18:30 across daylight-saving changes (E11).
- **Evening messages carry a name and a status.** No diagnosis, no medicine, no transcript (E13).

A complete, unpaused demo day is 7 check-ins and 14 Telegram messages.

## 5. Telegram onboarding and dispatch

A bot cannot write to someone who has not started it, and a phone number is
not an address. So:

1. Issue a **single-use invitation** for one participant and one role
   (`Onboarding.create_invitation`). Send it as a `/start` deep link.
2. The recipient opens the bot **in their own private chat**. Pair the incoming
   chat ID with the invitation (`Onboarding.handle_start`). Group chats, reused
   invitations and a chat already bound to the other role are refused.
3. Record the recipient's opt-in and the patient's sharing authorization.
4. Send with `sendMessage` to the **verified chat ID**. The phone field is
   contact metadata only.

The evening schedule activates for a PASS with the patient's notification
permission and **two verified private chat bindings**. Demo records carry
simulated consent, numbers from the French fiction range (+33 6 39 98 xx xx)
and `demo-chat://` references that no client can route.

## 6. How this maps onto `docs/ARCHITECTURE.md`

| here | event in the architecture doc |
|---|---|
| check-in accepted and answered | `checkin.completed` |
| 19:00 with no reply | `checkin.missed` |
| route `emergency` | `alert.urgent` (says *that*, not *what*) |
| each Telegram send or failure | `notify.sent`, `notify.failed` |

The rule there is the rule here: payloads carry references and booleans, never
clinical content.

## 7. Open points to settle together

The sign-up form fields the screening needs, compared with the onboarding
form on `feat/mob-01-rn-onboarding`, are listed in
[`INTAKE_FIELDS.md`](INTAKE_FIELDS.md).

These are differences between this contract and the kit as it stands. They
need a decision, not a guess:

1. **Fever — decided, one file still to change.** Decision of 28 November: a
   reported fever is not a "call 15" emergency by itself; the family member and
   the caregiver are told at once. This module does that as of version 1.1.0.
   `seed/safety/rules.py` still lists `fièvre` as a red flag answered with the
   fixed "call 15" copy, and has not been edited here because it belongs to the
   gate's owner. Until it changes, the French gate and this contract disagree.
2. **Cadence.** The architecture doc describes two check-ins a day with a
   90-minute grace period. This contract describes one evening check-in with a
   30-minute window.
3. **Language — English for the demo.** Translating was not the faster route:
   the Moshi checkpoint named here is English only, so French speech would need
   a different voice model as well as translated patterns. The demo therefore
   stays in English. The English patterns in `screening/voice.py` cover the
   examples only; the French gate has the reviewed red-flag list.
4. **Patient-facing wording** in `screening/voice.py` is a hackathon draft and
   has not had clinical review.
5. **The checkpoint's own limits.** The model card for
   `kyutai/moshiko-pytorch-bf16` (English, CC-BY 4.0) says the model is for
   research only and is not recommended for giving advice or performing a
   professional duty. That is the reason every route above is decided by rules
   and spoken as fixed copy: Moshi may carry the conversation, but it must not
   be what decides or words an emergency, an assessment offer or a callback.
   Say so if a judge asks.

## 8. Versioning

`handoff-contract/MAJOR.MINOR.PATCH`. Removing or renaming a field, changing a
route or a key shape is MAJOR. Adding an optional field or a route is MINOR.
Wording changes in message text are PATCH. Each schema also carries its own
`schema_version`; a consumer must refuse a version it does not know.

## 9. The voice turn endpoint (`POST /v1/ai/chat`), added in 1.2.0

One patient utterance in; the approved reply and, when asked for, a callback request out.
Implemented in `screening/turn.py` and exposed by `backend/app/controllers/ai.py`.

"Request a call" means one private Telegram message asking a person to call back. Nothing
places a telephone call.

**Order of work for every utterance**

1. Only the authenticated patient session's own final speech is accepted. Partial
   transcripts, assistant audio and playback do nothing. The patient is the session token;
   a name, ID or number spoken in the transcript is never used as an identity or address.
2. Safety rules run before retrieval or any model call. An emergency returns the fixed
   instruction even when the model, retrieval and Telegram are all down.
3. The whole utterance is read (`screening/callbacks.py`): a request, a refusal, a report
   of a past call, a question about the feature, or someone else's quoted words. Only a
   request can lead to a message.
4. "My daughter" resolves only if the contact record lists that relationship.
5. The server decides: enrolled, sharing authorized, contact opted in, private chat verified.
6. The existing dispatcher sends, keyed by `participant | original utterance | recipient |
   action`, so a retry or a replayed transcript cannot send twice.
7. The acknowledgment is worded from what the dispatcher returned.

| the patient says | what happens |
|---|---|
| "What time is my evening medicine?" | answered from the active structured order and local time; no message |
| "Did I take it already?" | the schedule is known, intake is not: says so |
| "Could my daughter call me?" | one request to the family contact, if she is the listed daughter |
| "Please ask my caregiver and my daughter to call me." | one request each |
| "Don't call my daughter. Ask my caregiver instead." | caregiver only |
| "Can somebody call me?" then "My caregiver." | one question, then one request, tied to the first utterance |
| "My daughter said, 'Call my caregiver.'" | nothing sent; the patient is asked to confirm |
| an emergency during an outage | fixed instruction at once; no claim that anyone was reached |

**Action statuses** (one per recipient): `simulated` (dry run), `provider_accepted` (sent;
not read, nobody calling yet), `queued` (failed, will retry with authorization rechecked),
`failed`, `delivery_unknown` (not retried, to avoid a double send), `not_authorized`.

**A model, if configured,** may propose a reading of unusual phrasing or rephrase a factual
answer. Its proposal is schema-checked, must quote words the patient said, and never sends:
the patient is asked to confirm. It is given role words only, never a number or a chat.

**Still to settle or verify**

1. **Clinical state on the server.** `CONVENTIONS.md` says medicines and history stay on the
   phone. This endpoint reads a medicine schedule server-side, from the fictional demo
   records only. For real patients either the phone sends the schedule with the request, or
   the invariant changes. Nothing is written to the database.
2. **Deployment.** The API image copies only `backend/app`; `screening/` is not in it.
3. **Sign-in.** Demo tokens stand in for real authentication (`/v1/auth/dev` is called by
   the app but does not exist in the API).
4. **French.** French gets the project's fixed emergency and boundary copy from
   `seed/safety`. Callback requests and medicine questions are English only.
5. **Not live, not verified:** speech-to-text (the app's call screen is still a
   placeholder), speech output (replies are text; the design in `docs/MODELS.md` speaks
   supplied text with on-device Phonon, not with Moshi), a hosted model call, and any real
   Telegram delivery.
6. **French urgent copy** in `seed/safety` says the Alan team is being notified. This
   endpoint returns it unchanged for French; nothing here notifies an Alan team.

## 10. One caregiver, several patients, and sending for real (added in 1.3.0)

**One caregiver can support several patients through the same Telegram account and the same
chat with the bot.** The chat belongs to the person, not to the patient. (Example E14.)

- **Pairing is per patient.** The caregiver opens one single-use invitation per patient, from
  the same private chat. The binding is (chat, patient, role), never chat → one patient.
- **Consent is per patient.** Each patient authorizes sharing with that caregiver separately,
  and withdrawing it stops that patient's messages only.
- **Every message names its patient**, first thing. If two patients in one chat share a first
  name, that chat gets full names.
- **A message about one patient never mentions another**, and a chat is never sent a list of
  patients it was not paired for.
- **One key per patient and recipient**, as before, so two patients' evening updates to the
  same chat are two messages with two keys.
- **Anything the caregiver sends back must say which patient it is about.** In a shared chat a
  bare `/stop` or `/ack` is ambiguous. Use buttons that carry the patient or the message
  they answer (callback data), or ask "for whom?". Never assume "the last message".
- **Cadence and mute are per (chat, patient)**, not per chat.
- **Pace one chat.** Telegram asks for about one message a second in a chat. The sender here
  spaces them. With many patients, one evening digest per caregiver may read better; that is
  not built.
- One patient's family member and caregiver stay two different chats.

**Sending for real** is `screening/telegram.py`, off by default (BE-03):

- `TelegramBotSender` sends plain text with `sendMessage` to the verified private chat ID,
  and corrects a message with `editMessageText`. It refuses anything that is not a real
  private chat ID, so unpaired demo contacts cannot be messaged.
- Errors become stable codes: `rate_limited`, `network_error` and `provider_error` are
  retried; `recipient_blocked_bot`, `chat_unreachable`, `no_real_chat` and
  `bot_token_rejected` are final; `timeout` is reported as `delivery_unknown` and not
  retried. `last_send_error` holds the latest code for a health check.
- `handle_update` turns `/start <code>` into a binding and returns a reply on every branch.
  `python3 -m screening pair` uses it with long polling; a webhook route can call the same
  function. Polling fails with `webhook_active` if the bot has a webhook.

**Not built:** the `POST /telegram/webhook` route, storing bindings in Postgres, `/stop`,
`/frequence`, `/ack`, cadence, the urgent bypass of cadence, and the deep link back into the
app. Those remain BE-03 and BE-06.

**To settle:** the handoff still names `kyutai/moshiko-pytorch-bf16` as the voice model. The
team's plan (`docs/MODELS.md`, VOICE-01, MOB-03) is speech-to-text, then rules and Claude, then
text-to-speech, with full-duplex Moshi out of scope. The handoff field should follow whichever
the team keeps.
