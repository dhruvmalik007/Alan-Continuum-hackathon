"""A small JSON-Schema subset validator and the schemas the contract uses.

Only the keywords the contract needs: type, const, enum, required, properties,
additionalProperties, items, minItems, maxItems, minLength, pattern, minimum,
maximum. Enough to refuse a handoff that carries a phone number or a model
output that tries to set a field it does not own.
"""

from __future__ import annotations

import re

from . import (
    CHECKIN_REPLY_SCHEMA,
    HANDOFF_SCHEMA,
    VOICE_EVENT_SCHEMA,
    VOICE_MODEL_ID,
)


def _is_type(value, name: str) -> bool:
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "null":
        return value is None
    raise ValueError(f"unsupported schema type {name!r}")


def validate(value, schema: dict, path: str = "$") -> list[str]:
    """Return a list of problems; an empty list means the value conforms."""
    errors: list[str] = []
    wanted = schema.get("type")
    if wanted is not None:
        names = wanted if isinstance(wanted, list) else [wanted]
        if not any(_is_type(value, n) for n in names):
            return [f"{path}: expected {wanted}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above {schema['maximum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing {key!r}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                errors.extend(validate(item, props[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property {key!r}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(validate(item, schema["items"], f"{path}[{i}]"))
    return errors


# --- descriptive facts extracted from notes -------------------------------

# There is deliberately no field for independence, consent, age or the
# screening decision. A model cannot return what the schema has no slot for.
FACT_FIELDS = [
    "condition",
    "symptom",
    "allergy",
    "procedure",
    "support_need",
    "living_situation",
    "accessibility_aid",
]
ASSERTIONS = ["affirmed", "negated", "uncertain"]
CLINICAL_STATUSES = ["active", "historical", "remission", "unknown"]

RAW_FACT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["field", "value", "assertion", "clinical_status", "evidence"],
    "properties": {
        "field": {"type": "string", "enum": FACT_FIELDS},
        "value": {"type": "string"},
        "assertion": {"type": "string", "enum": ASSERTIONS},
        "clinical_status": {"type": "string", "enum": CLINICAL_STATUSES},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["passage_id", "quote"],
                "properties": {
                    "passage_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
    },
}

# What a hosted model is asked to return. Kept to keywords the structured
# output feature accepts; length and non-emptiness are checked in code.
MODEL_OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["facts"],
    "properties": {"facts": {"type": "array", "items": RAW_FACT}},
}

VERIFIED_FACT = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "fact_id", "participant_id", "field", "value", "assertion",
        "clinical_status", "resolution", "evidence", "extractor",
    ],
    "properties": {
        "fact_id": {"type": "string", "minLength": 1},
        "participant_id": {"type": "string", "minLength": 1},
        "field": {"type": "string", "enum": FACT_FIELDS},
        "value": {"type": "string", "minLength": 1},
        "assertion": {"type": "string", "enum": ASSERTIONS},
        "clinical_status": {"type": "string", "enum": CLINICAL_STATUSES},
        "resolution": {"type": "string", "enum": ["stated", "reviewed", "unknown"]},
        "evidence": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["doc_id", "passage_id", "date", "span"],
                "properties": {
                    "doc_id": {"type": "string"},
                    "passage_id": {"type": "string"},
                    "date": {"type": "string"},
                    "span": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["start", "end", "text"],
                        "properties": {
                            "start": {"type": "integer", "minimum": 0},
                            "end": {"type": "integer", "minimum": 0},
                            "text": {"type": "string", "minLength": 1},
                        },
                    },
                },
            },
        },
        "extractor": {"type": "object"},
    },
}

# --- voice and check-in events --------------------------------------------

_TIMESTAMP = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
_PARTICIPANT_REF = r"^mem_[0-9a-f]{8}$"

PATIENT_SPEECH_EVENT = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version", "event_id", "participant_ref", "session_id",
        "timestamp", "is_final", "speaker", "source", "text",
    ],
    "properties": {
        "schema_version": {"const": VOICE_EVENT_SCHEMA},
        "event_id": {"type": "string", "minLength": 1},
        "participant_ref": {"type": "string", "pattern": _PARTICIPANT_REF},
        "session_id": {"type": "string", "minLength": 1},
        "timestamp": {"type": "string", "pattern": _TIMESTAMP},
        "is_final": {"type": "boolean"},
        # The patient is the only human speaker. Anything else is refused.
        "speaker": {"const": "patient"},
        # The patient's microphone, transcribed. Never the model's own speech.
        "source": {"const": "patient_microphone_stt"},
        "text": {"type": "string"},
        "transcription_quality": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
    },
}

CHECKIN_REPLY_EVENT = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version", "event_id", "participant_ref", "session_id",
        "timestamp", "channel", "choice", "speaker",
    ],
    "properties": {
        "schema_version": {"const": CHECKIN_REPLY_SCHEMA},
        "event_id": {"type": "string", "minLength": 1},
        "participant_ref": {"type": "string", "pattern": _PARTICIPANT_REF},
        "session_id": {"type": "string", "minLength": 1},
        "timestamp": {"type": "string", "pattern": _TIMESTAMP},
        "channel": {"type": "string", "enum": ["button", "voice"]},
        "choice": {"type": ["string", "null"], "enum": ["ok", "contact_me", None]},
        "speaker": {"const": "patient"},
    },
}

# The minimal handoff. additionalProperties is False at every level so that a
# name, a phone number or a medicine cannot ride along by accident.
VOICE_HANDOFF = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version", "participant_ref", "language", "time_zone", "checkin",
        "medication_plan_ref", "contact_plan_ref", "emergency", "voice_model",
        "policy_version",
    ],
    "properties": {
        "schema_version": {"const": HANDOFF_SCHEMA},
        "participant_ref": {"type": "string", "pattern": _PARTICIPANT_REF},
        "language": {"type": "string", "pattern": r"^[a-z]{2}$"},
        "time_zone": {"type": "string", "minLength": 3},
        "checkin": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "methods", "checkin_time_local", "update_time_local",
                "reply_options", "accessibility", "paused",
            ],
            "properties": {
                "methods": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                "checkin_time_local": {"type": "string", "pattern": r"^\d{2}:\d{2}$"},
                "update_time_local": {"type": "string", "pattern": r"^\d{2}:\d{2}$"},
                "reply_options": {"type": "array", "items": {"type": "string"}},
                "accessibility": {"type": "array", "items": {"type": "string"}},
                "paused": {"type": "boolean"},
            },
        },
        "medication_plan_ref": {"type": "string", "pattern": r"^medplan_[0-9a-f]{12}$"},
        "contact_plan_ref": {"type": "string", "pattern": r"^contactplan_[0-9a-f]{12}$"},
        "emergency": {
            "type": "object",
            "additionalProperties": False,
            "required": ["country", "numbers"],
            "properties": {
                "country": {"type": "string", "pattern": r"^[A-Z]{2}$"},
                "numbers": {"type": "array", "minItems": 1, "items": {"type": "string"}},
            },
        },
        "voice_model": {"const": VOICE_MODEL_ID},
        "policy_version": {"type": "string"},
    },
}

SCHEMAS = {
    "patient_speech_event": PATIENT_SPEECH_EVENT,
    "checkin_reply_event": CHECKIN_REPLY_EVENT,
    "voice_handoff": VOICE_HANDOFF,
    "model_fact_output": MODEL_OUTPUT,
    "verified_fact": VERIFIED_FACT,
}
