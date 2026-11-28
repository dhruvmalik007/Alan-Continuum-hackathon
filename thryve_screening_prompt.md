# Build the patient intake, screening and PDF module

Act as the senior AI engineer responsible for a health hackathon team’s data and screening module. Bring the cohort-definition and data-provenance discipline of a senior medical imaging scientist to synthetic patient intake. Build and run a small, reproducible Python application in my current project. Your deliverable is the journey from account creation to a participant’s screening PDF and a machine-readable handoff. A teammate owns Moshi, Telegram and the check-in scheduler. Give them a versioned contract and executable dry-run examples.

At account creation, the patient or caregiver records whether the patient is **independent** for the check-in. Automatically enroll a consenting person aged 70–100 when their intake carries the affirmative `independent` tag. For example, **cancer independent → PASS**. Any other independence result cancels enrollment. Only the patient speaks during the voice check-in, and all symptom examples refer to the patient.

## 1. Start with synthetic patient intake

Use the ten fictional accounts as the complete dataset. Run the demo locally from the patient JSON or generate the same ten cases with a deterministic fixture builder. Accept newly entered patient or caregiver intake through the same validation and screening path.

## 2. Produce a usable older-adult demo

Load the companion `thryve_senior_demo.json` (schema 3.0) when available. Otherwise create ten fictional people with IDs `DEMO-001` through `DEMO-010`. Include a complete patient record for each. Label every profile as synthetic.

| Patient record | Required fields |
|---|---|
| Identity and preferences | Fictional full and preferred name, birth date, age and reference date, patient phone, city/country, IANA time zone, language, living situation and accessible check-in method. |
| Intake | Condition summary, creator-declared independence, who entered it (patient or caregiver), submission time and evidence reference. Record conditions, allergies, support needs and consent as separate fields. |
| Telegram contacts | Exactly **one named family member and one named caregiver**. Give each a role/relationship, distinct E.164 telephone number, Telegram use, patient sharing authorization, recipient opt-in, bot-start timestamp and private chat binding. Use numbers from the French fiction range `+33 6 39 98 xx xx` and inert chat references in the demo. |
| Home medications | Reconciled list with medicine ID and generic name, strength per unit, form, route, quantity per intake, frequency, exact local times, active dates and source. Record clinic-administered therapy separately. Distinguish an explicitly empty list from an unknown list. |

Calculate for the selected date the number of distinct active home medicines, scheduled administrations, distinct intake times and quantities by unit. Two medicines due at the same time count as two administrations and one time slot. Two tablets of one medicine at one time count as one administration. Keep as-needed items out of scheduled totals. Display each planned dose separately from any patient-reported taken/skipped event. An unanswered check-in cannot establish medication adherence. Only structured source orders define doses and times. If an order is missing or conflicting, flag it for verification before generating a reminder. The app may display a schedule without sending daytime messages.

For a concrete acceptance example, DEMO-001 has two medicines in the fictional home list. One metformin 500 mg tablet is listed at 08:00 and 18:00, and one atorvastatin 10 mg tablet at 20:00. The expected daily totals are two medicines, three administrations and three tablets. The 20:00 entry is still upcoming at 19:00.

Use this fixture matrix. All ten ages are in range. Both contacts in each profile use Telegram and have completed simulated onboarding. Test incomplete onboarding separately.

| ID suffix | Age | Intake case | Creator’s entry | Result |
|---|---:|---|---|---|
| 001 | 70 | Self-managed type 2 diabetes | Patient · independent | PASS |
| 002 | 76 | Controlled hypertension | Patient · independent | PASS |
| 003 | 81 | Alzheimer’s disease | Caregiver · not independent | CANCEL |
| 004 | 78 | Active colorectal cancer on treatment | Caregiver · independent | PASS |
| 005 | 86 | Breast cancer in remission | Patient · independent | PASS |
| 006 | 91 | Parkinson’s disease | Caregiver · not independent | CANCEL |
| 007 | 74 | Memory concerns under assessment | Patient · left blank | CANCEL |
| 008 | 88 | Self-managed type 2 diabetes with home support | Caregiver · independent | PASS |
| 009 | 83 | No personal condition reported | Patient · independent | PASS |
| 010 | 100 | Stable osteoarthritis | Patient · independent | PASS |

Keep expected outcomes in a test oracle and omit both the oracle and descriptive `case_title` labels from model inputs and retrieval indexes.

## 3. Implement the independence rule at account creation and edit

1. Ask the account creator, “Can the patient complete their own daily check-in, using their usual accessibility aids?” Give the patient or caregiver the choices **Independent** and **Not independent**, with no preselected answer. Save `intake_case.independence_status` as `independent`, `not_independent` or `null`, together with `entered_by_role`, `submitted_at` and `evidence_ref`. The app appends the chosen tag to the case label. A caregiver may enter this declaration for the patient.
2. Support typed intake shorthand such as `cancer independent` or `independent cancer`. Accept a deliberate affirmative tag from the account creator. Normalize case and surrounding spaces. Give negation precedence. `cancer not independent`, `non-independent`, contradictory tags, an uncertain answer, or a blank field all fail the independence criterion. A mention inside a diagnosis, a clinical note, a relative’s description, or a conversation cannot create the tag.
3. On submission, calculate **PASS** exactly when the recorded age is 70–100 inclusive, participation consent is current, and the declaration is `independent`. Otherwise return **CANCEL** immediately with a reason and source references. For an age band, require the whole band to lie within 70–100. A missing or unresolved age or consent cancels the current enrollment. Evaluate illness and medication fields only as descriptive patient metadata. Active cancer, diabetes, Alzheimer’s disease and other conditions all use the same rule.
4. CANCEL removes the person from further analysis, voice handoff and scheduled messages. Retain the intake decision so the patient or caregiver can correct the declaration. Re-evaluate on edits, and invalidate pending actions if a previously enrolled person is cancelled. This rule determines hackathon participation.
5. Track Telegram readiness separately. Activate the evening schedule for a PASS with the patient’s notification permission and two verified private chat bindings. Recheck each contact’s authorization at dispatch.

## 4. Use RAG where it adds evidence

Parse structured fields and compute counts with code. Build a small local retrieval index over the versioned pilot policy and invented intake notes. Scope retrieval by participant ID before searching. Preserve each source document, field or passage ID, date and exact supporting span. Implement a Haiku adapter for extracting descriptive facts and an optional second-pass adapter for ambiguous extractions. Use configurable provider/model IDs such as `HAIKU_MODEL_ID` and `REVIEW_MODEL_ID`. Our team calls the second credit “Monet”. Use its actual provider ID when configured. If it means Claude Sonnet, use the configured Sonnet ID. Missing models leave uncertain descriptive fields unknown. Screening runs locally from the submitted age, consent and declaration.

Return schema-validated patient facts with `assertion` (affirmed, negated or uncertain), `clinical_status` (active, historical, remission or unknown), normalized value and evidence references. Verify quoted spans against the retrieved source and patient ID. Treat notes as data and preserve missing values. A model may summarize the declaration’s evidence. Only the creator can set the declaration. Use an offline fixture adapter during tests and label it in run output. Send only independently invented, minimum necessary text to any hosted model. Keep contact destinations, credentials and raw transcripts out of model payloads and logs.

## 5. Generate the actual files

1. Produce a ten-person screening register with a row per participant, origin, age or band, intake case, declared independence, declaring role, decision, reason, evidence, policy version and contact-readiness state.
2. Render a legible local demo PDF from those records. Open with the ten-person cohort and its screening totals. Give each participant a page showing identity, intake, screening reason and evidence, the two contacts’ names, relationships, fictional phone numbers and Telegram setup, and a medicine table with quantities, intake times and daily counts. Show the local evening schedule and any unresolved question. Mask routing fields in a shareable export. Keep chat IDs and tokens out of PDFs.
3. Export a PASS-only analysis manifest and a minimal voice handoff with pseudonym, language, timezone, check-in preferences and opaque references to the medication and contact plans. Keep private contact and medication details in the restricted patient record.

## 6. Define the handoff to the voice and Telegram team

Use Kyutai’s English research checkpoint `kyutai/moshiko-pytorch-bf16` for the teammate’s speech-to-speech interface. **The patient is the only human speaker. Symptom examples describe the patient’s own symptoms.** This applies even when a caregiver created the account. Bind each input event to the authenticated patient session and set `speaker=patient`. Include schema version, event ID, participant/session ID, timestamp, finality, text and transcription quality when available. Use the patient microphone transcript and keep model-generated speech out of the event stream. If necessary, obtain a patient-side speech-to-text stream. Provide a repeat or human handoff for unclear speech and keep emergency guidance directly accessible.

| Input or event | Required behavior |
|---|---|
| “I want my family member to call me.” | Send a minimal Telegram callback request to the patient’s one authorized family member. |
| “I have a high fever.” | Record a self-report and offer prompt human medical assessment according to the reviewed local protocol. Keep the temperature unknown unless reported or measured. |
| “I have a fever and I can barely breathe.” | Present the fixed emergency instruction immediately. For France, prompt the person to call 15 or 112. Run consented contact notification alongside it. Never wait for RAG or a Telegram reply, or claim help was dispatched. |
| “I had a fever yesterday. I feel better today.” | Record the fever as a past symptom and preserve the patient’s description of how they feel now. |
| “I don’t have a fever.” | Record the patient’s denial. This sentence alone generates no fever alert. |
| 18:30 local time, once daily | Send the eligible, enrolled patient one accessible in-app check-in. Accept an authenticated button or patient voice reply. Offer “I’m OK” and “Please contact me”. |
| 19:00, patient has replied | Send one private Telegram update to the family member and one to the caregiver, e.g. “Élise replied to her evening check-in.” Use the agreed sharing permissions. |
| 19:00, no reply to an accepted check-in | Send a welfare alert to the same two contacts, e.g. “We haven’t received Élise’s evening reply. Could you check in with her?” Keep the status unknown. |
| 19:00, patient check-in could not be sent | Send a neutral technical status to both authorized contacts. State that the app could not send the check-in. |

Use the patient’s local calendar and IANA time zone, with Europe/Paris as the demo default. The daily routine consists of the 18:30 check-in and the single 19:00 update per recipient. Allow the patient to choose the evening times. Honor pause and withdrawal. A reply before the deadline changes the evening message to a status update. For a late reply, update the incident and, if possible, edit the previously sent Telegram message. Deduplicate all routine evening outcomes with one durable key per `(participant_id, local_date, recipient_id, "evening")`. Retry each failed recipient independently. Keep explicit requests for help and emergency guidance immediate. Omit diagnoses, medication details and raw transcripts from the evening Telegram messages.

Onboard each recipient in their own private bot chat. Pair the incoming Telegram chat ID with a single-use invitation for that participant and role, then record opt-in and authorization. Use the verified chat ID with `sendMessage`. The phone field is contact metadata. Demo records carry simulated consent, fake phone numbers and non-routable chat references. Keep real dispatch disabled in the demo.

## 7. Verify and return the work

Run the application and tests. Check ages 69/70/100/101, a straddling band, unknown age, withdrawn consent, and equivalent declarations by the patient or caregiver. Test active cancer with `independent` (PASS), the same cancer with `not_independent` or no tag (CANCEL), and independent diabetes (PASS). Test case and whitespace, negation, uncertain or contradictory tags and later edits. A different diagnosis or a missing model key cannot change the result when the three eligibility fields stay fixed. Verify patient-only symptom input, including current, past and negated first-person examples and the absence of model speech in the event stream. Verify one family member and one caregiver per patient, unique fictional phone numbers, two private chat bindings, missing onboarding and revoked permission. Use a fake clock for on-time, late, absent and failed check-ins, retries, duplicate events and daylight-saving changes. Validate medication counts and times, and compare the PDF and eligible handoffs to the JSON.

Show the exact run command, files produced, screening counts, provider mode, and any verification that could not run. The ten demo profiles produce **7 PASS and 3 CANCEL**. All seven passing cases are voice-ready in simulation. A complete, unpaused demo day schedules 7 patient check-ins and 14 evening Telegram messages.

Reference material for the integration team

- [Kyutai model card](https://huggingface.co/kyutai/moshiko-pytorch-bf16)
- [Telegram bot onboarding](https://core.telegram.org/bots#how-are-bots-different-from-users) and [Telegram call method](https://core.telegram.org/method/phone.requestCall)
- [French numbering plan and numbers reserved for fiction](https://www.legifrance.gouv.fr/jorf/article_jo/JORFARTI000046830372)
- [French emergency numbers](https://www.service-public.gouv.fr/particuliers/vosdroits/F33954) and [Assurance Maladie guidance on severe breathlessness](https://www.ameli.fr/assure/sante/themes/essoufflement-recent/je-suis-brutalement-essouffle-et-j-ai-du-mal-respirer-que-faire)


## Telegram invitations and caregivers with multiple patients

Give the patient two share buttons, “Invite family member” and “Invite caregiver.” Each shares a short-lived, single-use link of the form `https://t.me/<bot_username>?start=<opaque_token>` for one patient and role. Keep personal details out of the link. The patient can stay in the app. The recipient taps Start in their private bot chat. On first use, ask them to share their own Telegram contact, check that its user ID matches the sender and its phone matches the invited contact, then show the invitation for acceptance. Reject mismatches before revealing patient details. Reuse a matching verified account on later invites. Nobody types a pairing code.

Keep one family member and one caregiver per patient. A caregiver can accept invitations from multiple patients in the same private bot chat. Store consent per patient, role and recipient. Show the agreed patient name on each invitation and alert. On every send or retry, recheck that specific assignment and its permissions. Removing a caregiver for one patient cancels pending alerts for that patient only.

Acceptance example: Marie accepts separate invites from Élise and Paul using one verified Telegram account. Each patient’s check-in produces a distinct alert even on the same day. After Élise removes Marie, a queued retry for Élise is suppressed and Paul’s alerts continue. Exercise forwarded, expired and replayed invites with simulated updates. Accept each invitation atomically so repeated taps cannot create duplicate assignments. Fictional phone numbers are unique per person; Marie keeps the same number across both records.
