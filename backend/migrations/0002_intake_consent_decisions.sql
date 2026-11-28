-- Administrative enrollment only; clinical summaries stay on the device.
BEGIN;

ALTER TABLE members ADD COLUMN birth_date DATE;

CREATE TABLE consents (
    consent_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    kind VARCHAR(30) NOT NULL,
    status VARCHAR(10) NOT NULL,
    granted_at TIMESTAMP WITH TIME ZONE,
    withdrawn_at TIMESTAMP WITH TIME ZONE,
    version INTEGER NOT NULL,
    evidence_ref VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_consents PRIMARY KEY (consent_id),
    CONSTRAINT ck_consents_kind CHECK (kind IN ('participation', 'notification_permission')),
    CONSTRAINT ck_consents_status CHECK (status IN ('current', 'withdrawn')),
    CONSTRAINT ck_consents_positive_version CHECK (version > 0),
    CONSTRAINT fk_consents_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE UNIQUE INDEX uq_consents_current_member_kind ON consents (member_ref, kind) WHERE status = 'current';

CREATE TABLE intake_cases (
    intake_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    independence_status VARCHAR(20),
    entered_by_role VARCHAR(10) NOT NULL,
    submitted_at TIMESTAMP WITH TIME ZONE NOT NULL,
    evidence_ref VARCHAR(255) NOT NULL,
    version INTEGER NOT NULL,
    superseded_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_intake_cases PRIMARY KEY (intake_id),
    CONSTRAINT ck_intake_cases_independence_status CHECK (independence_status IN ('independent', 'not_independent')),
    CONSTRAINT ck_intake_cases_entered_by_role CHECK (entered_by_role IN ('patient', 'caregiver')),
    CONSTRAINT ck_intake_cases_positive_version CHECK (version > 0),
    CONSTRAINT fk_intake_cases_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE INDEX ix_intake_cases_member_ref_submitted_at ON intake_cases (member_ref, submitted_at);

CREATE UNIQUE INDEX uq_intake_cases_current_member ON intake_cases (member_ref) WHERE superseded_at IS NULL;

CREATE TABLE member_preferences (
    member_ref VARCHAR(12) NOT NULL,
    language VARCHAR(10) NOT NULL,
    time_zone VARCHAR(64) NOT NULL,
    checkin_time_local TIME WITHOUT TIME ZONE NOT NULL,
    update_time_local TIME WITHOUT TIME ZONE NOT NULL,
    paused BOOLEAN NOT NULL,
    notification_permission BOOLEAN NOT NULL,
    microphone_permission BOOLEAN NOT NULL,
    accessibility_aids JSONB NOT NULL,
    home_list_status VARCHAR(20) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_member_preferences PRIMARY KEY (member_ref),
    CONSTRAINT ck_member_preferences_home_list_status CHECK (home_list_status IN ('reconciled', 'explicitly_empty', 'unknown')),
    CONSTRAINT ck_member_preferences_schedule_order CHECK (checkin_time_local < update_time_local),
    CONSTRAINT fk_member_preferences_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE TABLE voice_handoffs (
    handoff_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    schema_version VARCHAR(30) NOT NULL,
    payload JSONB NOT NULL,
    medication_plan_ref VARCHAR(255),
    contact_plan_ref VARCHAR(255),
    superseded_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_voice_handoffs PRIMARY KEY (handoff_id),
    CONSTRAINT fk_voice_handoffs_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE UNIQUE INDEX uq_voice_handoffs_current_member ON voice_handoffs (member_ref) WHERE superseded_at IS NULL;

CREATE TABLE screening_decisions (
    decision_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    intake_id VARCHAR(26) NOT NULL,
    decision VARCHAR(6) NOT NULL,
    reason VARCHAR(80) NOT NULL,
    evidence_refs JSONB NOT NULL,
    policy_version VARCHAR(30) NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    superseded_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_screening_decisions PRIMARY KEY (decision_id),
    CONSTRAINT ck_screening_decisions_decision CHECK (decision IN ('PASS', 'CANCEL')),
    CONSTRAINT fk_screening_decisions_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
    CONSTRAINT fk_screening_decisions_intake_id_intake_cases FOREIGN KEY(intake_id) REFERENCES intake_cases (intake_id)
);

CREATE INDEX ix_screening_decisions_member_ref_decided_at ON screening_decisions (member_ref, decided_at DESC);

CREATE UNIQUE INDEX uq_screening_decisions_current_member ON screening_decisions (member_ref) WHERE superseded_at IS NULL;

COMMIT;
