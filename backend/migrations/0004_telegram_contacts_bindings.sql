-- Relatives and caregivers, their private Telegram chats, and the update replay guard.
-- Administrative facts only: no message text, symptom or medication is stored here.
BEGIN;

CREATE TABLE contacts (
    contact_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    role VARCHAR(20) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    relationship VARCHAR(40),
    phone_e164 VARCHAR(16),
    uses_telegram BOOLEAN NOT NULL,
    sharing_authorized BOOLEAN NOT NULL,
    sharing_scope JSONB NOT NULL,
    recipient_opt_in BOOLEAN NOT NULL,
    opted_in_at TIMESTAMP WITH TIME ZONE,
    bot_started_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_contacts PRIMARY KEY (contact_id),
    CONSTRAINT ck_contacts_role CHECK (role IN ('family_member', 'caregiver')),
    CONSTRAINT ck_contacts_phone_e164 CHECK (phone_e164 ~ '^[+][1-9][0-9]{6,14}$'),
    CONSTRAINT uq_contacts_member_ref_role UNIQUE (member_ref, role),
    CONSTRAINT fk_contacts_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
    CONSTRAINT uq_contacts_phone_e164 UNIQUE (phone_e164)
);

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

COMMIT;
