-- Additive support for atomic profile enrollment and cancellation.

CREATE TABLE checkin_instances (
	checkin_id VARCHAR(26) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	local_date DATE NOT NULL,
	checkin_time_local TIME WITHOUT TIME ZONE NOT NULL,
	status VARCHAR(20) NOT NULL,
	attempts INTEGER NOT NULL,
	sent_at TIMESTAMP WITH TIME ZONE,
	reply_choice VARCHAR(12),
	reply_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_checkin_instances PRIMARY KEY (checkin_id),
	CONSTRAINT uq_checkin_instances_member_ref UNIQUE (member_ref, local_date),
	CONSTRAINT ck_checkin_instances_status CHECK (status IN ('planned', 'accepted', 'failed', 'invalidated')),
	CONSTRAINT ck_checkin_instances_reply_choice CHECK (reply_choice IN ('ok', 'contact_me')),
	CONSTRAINT fk_checkin_instances_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE TABLE contacts (
	contact_id VARCHAR(26) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	role VARCHAR(20) NOT NULL,
	full_name VARCHAR(80) NOT NULL,
	relationship VARCHAR(80) NOT NULL,
	phone_e164 VARCHAR(16) NOT NULL,
	uses_telegram BOOLEAN NOT NULL,
	sharing_authorized BOOLEAN NOT NULL,
	sharing_scope JSONB NOT NULL,
	recipient_opt_in BOOLEAN NOT NULL,
	opted_in_at TIMESTAMP WITH TIME ZONE,
	bot_started_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_contacts PRIMARY KEY (contact_id),
	CONSTRAINT uq_contacts_member_ref UNIQUE (member_ref, role),
	CONSTRAINT ck_contacts_role CHECK (role IN ('family_member', 'caregiver')),
	CONSTRAINT fk_contacts_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
	CONSTRAINT uq_contacts_phone_e164 UNIQUE (phone_e164)
);

CREATE TABLE medications (
	medicine_id VARCHAR(26) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	generic_name VARCHAR(80) NOT NULL,
	strength_text VARCHAR(80) NOT NULL,
	synthetic BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_medications PRIMARY KEY (medicine_id),
	CONSTRAINT ck_medications_synthetic_only CHECK (synthetic),
	CONSTRAINT fk_medications_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref)
);

CREATE TABLE medication_orders (
	order_id VARCHAR(26) NOT NULL,
	medicine_id VARCHAR(26) NOT NULL,
	frequency_type VARCHAR(12) NOT NULL,
	times_per_day INTEGER,
	quantity_value FLOAT NOT NULL,
	quantity_unit VARCHAR(80) NOT NULL,
	verification_status VARCHAR(20) NOT NULL,
	superseded_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_medication_orders PRIMARY KEY (order_id),
	CONSTRAINT ck_medication_orders_frequency_type CHECK (frequency_type IN ('scheduled', 'as_needed')),
	CONSTRAINT ck_medication_orders_verification_status CHECK (verification_status IN ('verified', 'needs_verification', 'conflicting')),
	CONSTRAINT fk_medication_orders_medicine_id_medications FOREIGN KEY(medicine_id) REFERENCES medications (medicine_id)
);

CREATE TABLE notification_deliveries (
	delivery_id VARCHAR(26) NOT NULL,
	dedupe_key VARCHAR(255) NOT NULL,
	member_ref VARCHAR(12) NOT NULL,
	contact_id VARCHAR(26),
	channel VARCHAR(20) NOT NULL,
	kind VARCHAR(30) NOT NULL,
	status VARCHAR(25) NOT NULL,
	attempts INTEGER NOT NULL,
	last_error_code VARCHAR(80),
	message_ref VARCHAR(255),
	sent_at TIMESTAMP WITH TIME ZONE,
	edited_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_notification_deliveries PRIMARY KEY (delivery_id),
	CONSTRAINT ck_notification_deliveries_status CHECK (status IN ('pending', 'sent', 'failed', 'skipped_unauthorized', 'invalidated', 'delivery_unknown')),
	CONSTRAINT uq_notification_deliveries_dedupe_key UNIQUE (dedupe_key),
	CONSTRAINT fk_notification_deliveries_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref),
	CONSTRAINT fk_notification_deliveries_contact_id_contacts FOREIGN KEY(contact_id) REFERENCES contacts (contact_id) ON DELETE SET NULL
);

CREATE INDEX ix_notification_deliveries_member_ref ON notification_deliveries (member_ref);

CREATE INDEX ix_notification_deliveries_status ON notification_deliveries (status);

CREATE TABLE medication_order_times (
	order_id VARCHAR(26) NOT NULL,
	local_time TIME WITHOUT TIME ZONE NOT NULL,
	CONSTRAINT pk_medication_order_times PRIMARY KEY (order_id, local_time),
	CONSTRAINT fk_medication_order_times_order_id_medication_orders FOREIGN KEY(order_id) REFERENCES medication_orders (order_id)
);
