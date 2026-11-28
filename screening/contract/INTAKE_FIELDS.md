# Sign-up form ↔ screening: the fields

For the onboarding form on `feat/mob-01-rn-onboarding`
(`frontend/src/app/(onboarding)/`). It compares what the form collects today
with what the screening rule in `screening/intake.py` needs to decide.

**The short version:** the form has no way yet to say whether the patient is
independent, who filled it in, or whether they consent. Without those three,
the rule cancels every new sign-up, whatever the patient's health.

---

## Message to paste to the team

> Hi! The screening module is on `data-v2v` (`screening/`). To enrol someone it
> needs three answers the onboarding form doesn't ask yet:
>
> 1. **Autonomie** (one question, two buttons, nothing pre-selected):
>    *« Le patient peut-il faire lui-même son point quotidien, avec ses aides
>    habituelles (lunettes, appareil auditif…) ? »* → **Autonome** / **Pas autonome**
> 2. **Qui remplit le formulaire ?** → **Moi, le patient** / **Un proche ou un aidant**
> 3. **Consentement** to take part, and permission to notify the contacts
>
> Also needed: the full birth date (not only the year), **two** contacts (one
> family member and one caregiver, each with their own Telegram pairing), and
> times for each medicine. Full list in `screening/contract/INTAKE_FIELDS.md`.
> Conditions and medicines never decide PASS/CANCEL; only age 70–100, consent
> and the autonomy answer do.

---

## 1. Must add: the screening cannot decide without these

| Screening field | Ask in the form | Saved as | Why |
|---|---|---|---|
| `intake_case.independence_status` | « Le patient peut-il faire lui-même son point quotidien, avec ses aides habituelles ? » **Autonome** / **Pas autonome**. Neither pre-selected; no "skip" | `independent` / `not_independent` / `null` if unanswered | One of the three conditions. Unanswered counts as *not* independent → CANCEL |
| `intake_case.entered_by_role` | « Qui remplit ce formulaire ? » **Moi, le patient** / **Un proche ou un aidant** | `patient` / `caregiver` | A caregiver may answer for the patient; the record must say who did |
| `intake_case.submitted_at` | nothing to ask: set when the answer is saved | ISO date-time with offset | Evidence for the decision |
| `intake_case.evidence_ref` | nothing to ask: an ID for this form version and field | e.g. `intake-form:{mem_ref}:v1#independence` | Shown on the PDF as the source of the decision |
| `consent.participation` | A consent screen with an explicit tick, and a way to withdraw later | `{status: "current" \| "withdrawn", given_at, version}` | One of the three conditions. Missing → CANCEL |
| `consent.notification_permission` | Already asked on the permissions screen (notifications) | `{granted: true/false, at}` | Needed before the evening routine can start |
| `identity.birth_date` | Full date (jour / mois / année) | `YYYY-MM-DD` | The form asks only the year. With only the year, a person born in 1956 is 69 *or* 70 today, so the rule cannot pass them until the date is known. Fine for everyone clearly inside 70–100 |

The independence answer must come from this question only. Text typed into
"conditions", the GP name, or anything the patient says in a call cannot set it.

## 2. Must change: contacts

| Screening field | The form today | Change needed |
|---|---|---|
| `contacts[]` with role `family_member` | One "relative" pairing code | Keep it, labelled as the family member |
| `contacts[]` with role `caregiver` | Not asked | A second pairing, labelled as the caregiver (nurse, home aide, neighbour…) |
| each contact: `full_name`, `relationship` | Not asked | Two short fields per contact |
| each contact: `phone_e164` | Not asked | A phone field, stored as `+33…`. Contact information only: messages go to the Telegram chat, not the number |
| each contact: `patient_sharing_authorization` | Not asked | A tick per contact: « J'accepte que [nom] reçoive mes nouvelles du soir » |
| each contact: chat binding | `/start ALAN-XXXX` deep link | One single-use code **per contact and per role**, opened in a **private** chat with the bot |

## 3. Should change: medicines

The form stores medicines as free text (`medications: string[]`). The screening
shows free-text medicines but cannot count them or remind about them: only a
structured order defines a dose and a time. Each free-text entry comes out as
"needs verification".

To get counts and an evening schedule, each medicine needs:
`generic_name`, `strength` (e.g. 500 mg), `form`, `quantity_per_intake`,
`local_times` (e.g. `08:00`, `18:00`), `active_from`, and the prescription it came
from. That can come later, from a pharmacist or a photographed prescription,
rather than being typed by the patient.

Also useful: a way to say « je ne prends aucun médicament », so an empty list
means *none* rather than *not asked yet*.

## 4. Already in the form: map as is

| Form field (`PatientProfile`) | Screening field | Note |
|---|---|---|
| `displayName` | `identity.full_name` and `identity.preferred_name` | |
| `birthYear` | used for `identity.birth_date` until the full date is added | see section 1 |
| `livesWith` (`seul` / `famille` / `ehpad`) | `identity.living_situation` | descriptive only |
| `mobility` (`seul` / `aide` / `fauteuil`) | `support_needs` | descriptive only; does **not** answer the autonomy question |
| `conditions[]` | `conditions.items` | descriptive only; never decides |
| `surgery`, `surgeryDate` | `conditions.items` (historical) | descriptive only |
| `weightKg` | not used by the screening | |
| `gpName` | not used by the screening | |
| `permissions.microphone` | `preferences.checkin_methods` includes `voice` when granted | |
| `memberRef` (`mem_…`) | `participant_ref` | Use the app's `mem_` reference as the pseudonym in the handoff, so both sides share one ID |

## 5. Still missing, but with a sensible default

| Screening field | Default if not asked |
|---|---|
| `identity.time_zone` | `Europe/Paris` |
| `identity.language` | `fr` in the app. The voice handoff currently assumes English for Moshi: to settle (see `CONTRACT.md`, open point 3) |
| `preferences.checkin_time_local`, `update_time_local` | `18:30`, `19:00`; the patient can change them later |
| `allergies` | `unknown` (shown as unknown, not as "none") |

---

## What one sign-up should produce

Enough for the rule to decide, as JSON:

```json
{
  "participant_id": "mem_7e039585",
  "identity": {"full_name": "Jeanne Dupont", "birth_date": "1942-04-30", "time_zone": "Europe/Paris", "language": "fr"},
  "intake_case": {
    "condition_summary": "diabète de type 2",
    "independence_status": "independent",
    "entered_by_role": "caregiver",
    "submitted_at": "2026-11-28T15:02:00+01:00",
    "evidence_ref": "intake-form:mem_7e039585:v1#independence"
  },
  "consent": {
    "participation": {"status": "current", "given_at": "2026-11-28T15:01:00+01:00", "version": "consent/1.0"},
    "notification_permission": {"granted": true, "at": "2026-11-28T15:03:00+01:00"}
  }
}
```

With those fields, `screening.intake.evaluate_record()` returns PASS or CANCEL
with a reason. The contacts and medicines sections decide what happens *after*
a PASS: whether the evening routine can start, and what the PDF shows.
