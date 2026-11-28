-- Metadata-only voice state; clinical reports are synthetic-only.

CREATE TABLE voice_sessions (
	session_id VARCHAR(64) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	model_id VARCHAR(100) NOT NULL,
	deployment_version VARCHAR(80) NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE NOT NULL,
	ended_at TIMESTAMP WITH TIME ZONE,
	status VARCHAR(10) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_voice_sessions PRIMARY KEY (session_id),
	CONSTRAINT ck_voice_sessions_status CHECK (status IN ('active', 'ended', 'failed')),
	CONSTRAINT fk_voice_sessions_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE INDEX ix_voice_sessions_member_ref_started_at ON voice_sessions (member_ref, started_at DESC);

CREATE TABLE voice_events (
	event_id VARCHAR(64) NOT NULL,
	schema_version VARCHAR(40) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	session_id VARCHAR(64) NOT NULL,
	event_type VARCHAR(40) NOT NULL,
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
	is_final BOOLEAN NOT NULL,
	speaker VARCHAR(10) NOT NULL,
	source VARCHAR(40) NOT NULL,
	transcription_quality FLOAT,
	accepted BOOLEAN NOT NULL,
	reject_code VARCHAR(80),
	route VARCHAR(40),
	record_ref VARCHAR(80),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_voice_events PRIMARY KEY (event_id),
	CONSTRAINT ck_voice_events_speaker CHECK (speaker = 'patient'),
	CONSTRAINT ck_voice_events_source CHECK (source IN ('patient_microphone_stt', 'button', 'voice')),
	CONSTRAINT ck_voice_events_quality CHECK (transcription_quality >= 0 AND transcription_quality <= 1),
	CONSTRAINT fk_voice_events_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
	CONSTRAINT fk_voice_events_session_id_voice_sessions FOREIGN KEY(session_id) REFERENCES voice_sessions (session_id)
);

CREATE INDEX ix_voice_events_member_ref_timestamp ON voice_events (member_ref, timestamp);

CREATE TABLE symptom_reports (
	report_id VARCHAR(26) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	event_id VARCHAR(64) NOT NULL,
	symptom_code VARCHAR(80) NOT NULL,
	assertion VARCHAR(20) NOT NULL,
	temporality VARCHAR(20) NOT NULL,
	qualifiers JSONB NOT NULL,
	onset VARCHAR(80),
	data_class VARCHAR(20) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_symptom_reports PRIMARY KEY (report_id),
	CONSTRAINT ck_symptom_reports_synthetic_only CHECK (data_class = 'synthetic_demo'),
	CONSTRAINT fk_symptom_reports_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
	CONSTRAINT fk_symptom_reports_event_id_voice_events FOREIGN KEY(event_id) REFERENCES voice_events (event_id)
);

CREATE TABLE voice_event_actions (
	action_id VARCHAR(26) NOT NULL,
	event_id VARCHAR(64) NOT NULL,
	action_type VARCHAR(40) NOT NULL,
	recipient_role VARCHAR(20) NOT NULL,
	status VARCHAR(25) NOT NULL,
	dedupe_key VARCHAR(255) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_voice_event_actions PRIMARY KEY (action_id),
	CONSTRAINT uq_voice_event_actions_event_id UNIQUE (event_id, action_type, recipient_role),
	CONSTRAINT fk_voice_event_actions_event_id_voice_events FOREIGN KEY(event_id) REFERENCES voice_events (event_id),
	CONSTRAINT uq_voice_event_actions_dedupe_key UNIQUE (dedupe_key)
);
