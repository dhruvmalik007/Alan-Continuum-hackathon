-- Let a relative who joins through Telegram exist before their phone number is known, and give
-- the daily check-in a place for operational incident facts. Safe on a database that already
-- holds rows: dropping NOT NULL rejects nothing, the CHECK passes NULL and every phone the
-- profile accepts (+, 7 to 15 digits), and the new column is nullable.
BEGIN;

ALTER TABLE contacts ALTER COLUMN phone_e164 DROP NOT NULL;

ALTER TABLE contacts ALTER COLUMN relationship DROP NOT NULL;

ALTER TABLE contacts ADD CONSTRAINT ck_contacts_phone_e164 CHECK (phone_e164 ~ '^[+][1-9][0-9]{6,14}$');

ALTER TABLE checkin_instances ADD COLUMN incident JSONB;

COMMIT;
