-- Bootstrap the ledger before any application migration records its checksum.
BEGIN;

CREATE TABLE schema_migrations (
    version VARCHAR(255) NOT NULL,
    applied_at TIMESTAMP WITH TIME ZONE NOT NULL,
    checksum VARCHAR(64) NOT NULL,
    CONSTRAINT pk_schema_migrations PRIMARY KEY (version)
);

COMMIT;
