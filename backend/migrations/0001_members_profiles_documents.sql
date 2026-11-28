-- BE-00, first slice: members, profiles, documents and idempotency keys.
-- Run once, by hand:  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/0001_members_profiles_documents.sql

BEGIN;

CREATE TABLE documents (
    doc_id VARCHAR(30) NOT NULL,
    member_ref VARCHAR(12) NOT NULL,
    filename VARCHAR(255) NOT NULL,
    mime VARCHAR(100) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    pages INTEGER NOT NULL,
    chars INTEGER NOT NULL,
    scanned BOOLEAN NOT NULL,
    labels JSONB NOT NULL,
    preview VARCHAR(180) NOT NULL,
    extracted JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_documents PRIMARY KEY (doc_id)
);

CREATE INDEX ix_documents_member_ref_created_at ON documents (member_ref, created_at DESC);

CREATE TABLE idempotency_keys (
    member_ref VARCHAR(12) NOT NULL,
    key VARCHAR(36) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response JSONB NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_idempotency_keys PRIMARY KEY (member_ref, key)
);

CREATE INDEX ix_idempotency_keys_expires_at ON idempotency_keys (expires_at);

CREATE TABLE members (
    member_ref VARCHAR(12) NOT NULL,
    display_name VARCHAR(80),
    birth_year SMALLINT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_members PRIMARY KEY (member_ref)
);

CREATE TABLE profiles (
    member_ref VARCHAR(12) NOT NULL,
    data JSONB NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_profiles PRIMARY KEY (member_ref),
    CONSTRAINT fk_profiles_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

COMMIT;
