-- Relative pairing tokens, hashed at rest.
BEGIN;

CREATE TABLE telegram_invitations (
    invitation_id VARCHAR(26) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    contact_role VARCHAR(20) NOT NULL,
    token_hash VARCHAR(64) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    used_at TIMESTAMP WITH TIME ZONE,
    used_by_chat_id BIGINT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_telegram_invitations PRIMARY KEY (invitation_id),
    CONSTRAINT fk_telegram_invitations_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
    CONSTRAINT uq_telegram_invitations_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_telegram_invitations_member_ref_contact_role ON telegram_invitations (member_ref, contact_role);

CREATE UNIQUE INDEX uq_telegram_invitations_outstanding_member_role ON telegram_invitations (member_ref, contact_role) WHERE used_at IS NULL;

COMMIT;
