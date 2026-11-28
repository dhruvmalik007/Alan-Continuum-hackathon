-- Telegram chat bindings, the update replay guard and the delivery attempt log.
-- Administrative facts only: no message text, symptom or medication is stored here.
-- contacts, notification_deliveries and checkin_instances already exist (0004).
BEGIN;

-- chat_id is Telegram's identifier and stays inside the dispatcher; other services use chat_ref.
CREATE TABLE telegram_chat_bindings (
    binding_id VARCHAR(26) NOT NULL,
    contact_id VARCHAR(26) NOT NULL,
    chat_id BIGINT NOT NULL,
    chat_ref VARCHAR(64) NOT NULL,
    chat_type VARCHAR(20) NOT NULL,
    verified BOOLEAN NOT NULL,
    verified_at TIMESTAMP WITH TIME ZONE,
    revoked_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_telegram_chat_bindings PRIMARY KEY (binding_id),
    CONSTRAINT ck_telegram_chat_bindings_chat_type CHECK (chat_type = 'private'),
    CONSTRAINT uq_telegram_chat_bindings_contact_id UNIQUE (contact_id),
    CONSTRAINT fk_telegram_chat_bindings_contact_id_contacts FOREIGN KEY(contact_id) REFERENCES contacts (contact_id),
    CONSTRAINT uq_telegram_chat_bindings_chat_id UNIQUE (chat_id),
    CONSTRAINT uq_telegram_chat_bindings_chat_ref UNIQUE (chat_ref)
);

-- The primary key is the replay guard: a second insert of an update_id is a duplicate.
CREATE TABLE telegram_updates (
    update_id BIGINT NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL,
    processed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_telegram_updates PRIMARY KEY (update_id)
);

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

CREATE INDEX ix_notification_deliveries_member_ref_status ON notification_deliveries (member_ref, status);

CREATE INDEX ix_notification_deliveries_status_created_at ON notification_deliveries (status, created_at);

COMMIT;
