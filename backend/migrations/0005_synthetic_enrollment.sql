-- Provenance for the fictional enrollment cohort; ordinary rows stay false.
ALTER TABLE members ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE member_preferences ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE intake_cases ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE consents ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE screening_decisions ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE voice_handoffs ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
ALTER TABLE contacts ADD COLUMN synthetic BOOLEAN DEFAULT false NOT NULL;
