-- Notification ledger and daily check-ins: codes, references and dates only.
-- No message text, transcript or health data is stored here; errors are short codes.
BEGIN;

-- dedupe_key makes enqueueing the same notification twice a no-op.
CREATE TABLE notification_deliveries (
    delivery_id VARCHAR(26) NOT NULL,
    dedupe_key TEXT NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    contact_id VARCHAR(26) NOT NULL,
    channel VARCHAR(20) NOT NULL,
    kind VARCHAR(40) NOT NULL,
    status VARCHAR(30) NOT NULL,
    attempts INTEGER NOT NULL,
    last_error_code VARCHAR(40),
    message_ref VARCHAR(64),
    sent_at TIMESTAMP WITH TIME ZONE,
    edited_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_notification_deliveries PRIMARY KEY (delivery_id),
    CONSTRAINT ck_notification_deliveries_status CHECK (status IN ('pending', 'sent', 'failed', 'skipped_unauthorized', 'invalidated', 'delivery_unknown')),
    CONSTRAINT uq_notification_deliveries_dedupe_key UNIQUE (dedupe_key),
    CONSTRAINT fk_notification_deliveries_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
    CONSTRAINT fk_notification_deliveries_contact_id_contacts FOREIGN KEY(contact_id) REFERENCES contacts (contact_id)
);

CREATE INDEX ix_notification_deliveries_member_ref_status ON notification_deliveries (member_ref, status);

CREATE INDEX ix_notification_deliveries_status_created_at ON notification_deliveries (status, created_at);

CREATE TABLE delivery_attempts (
    attempt_id VARCHAR(26) NOT NULL,
    delivery_id VARCHAR(26) NOT NULL,
    attempt_no INTEGER NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    outcome VARCHAR(40),
    error_code VARCHAR(40),
    CONSTRAINT pk_delivery_attempts PRIMARY KEY (attempt_id),
    CONSTRAINT uq_delivery_attempts_delivery_attempt UNIQUE (delivery_id, attempt_no),
    CONSTRAINT fk_delivery_attempts_delivery_id_notification_deliveries FOREIGN KEY(delivery_id) REFERENCES notification_deliveries (delivery_id)
);

CREATE TABLE checkin_instances (
    checkin_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    local_date DATE NOT NULL,
    checkin_time_local TIME WITHOUT TIME ZONE NOT NULL,
    status VARCHAR(20) NOT NULL,
    attempts INTEGER NOT NULL,
    sent_at TIMESTAMP WITH TIME ZONE,
    reply_choice VARCHAR(10),
    reply_at TIMESTAMP WITH TIME ZONE,
    incident JSONB,
    CONSTRAINT pk_checkin_instances PRIMARY KEY (checkin_id),
    CONSTRAINT ck_checkin_instances_status CHECK (status IN ('planned', 'accepted', 'failed', 'invalidated')),
    CONSTRAINT ck_checkin_instances_reply_choice CHECK (reply_choice IN ('ok', 'contact_me')),
    CONSTRAINT uq_checkin_instances_member_local_date UNIQUE (member_ref, local_date),
    CONSTRAINT fk_checkin_instances_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

COMMIT;
