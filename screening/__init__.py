"""ALF data and screening module.

From an intake record to a screening decision, a participant PDF and a
machine-readable handoff for the voice / Telegram / scheduler side.

Standard library only, on purpose: `python3 -m screening run` works on a laptop
with no virtualenv, the same way `seed/safety/gate.py` does.
"""

APP_VERSION = "1.0.0"
POLICY_VERSION = "pilot-policy/1.2.0"
DEMO_SCHEMA_VERSION = "3.0"
CONTRACT_VERSION = "handoff-contract/1.2.0"
VOICE_EVENT_SCHEMA = "patient-speech-event/1.0"
CHECKIN_REPLY_SCHEMA = "checkin-reply/1.0"
VOICE_OUTCOME_SCHEMA = "voice-outcome/1.0"
HANDOFF_SCHEMA = "voice-handoff/1.0"
VOICE_MODEL_ID = "kyutai/moshiko-pytorch-bf16"

# The demo's "today". Ages, active medicines and the evening schedule are all
# computed against this date so that two runs give the same files.
REFERENCE_DATE = "2026-11-28"
