-- One caregiver may follow several patients with the same phone/chat.
-- Keep (member_ref, role) unique; the phone is a lookup key, not an identity.
ALTER TABLE contacts DROP CONSTRAINT IF EXISTS uq_contacts_phone_e164;
CREATE INDEX ix_contacts_phone_e164 ON contacts (phone_e164);
