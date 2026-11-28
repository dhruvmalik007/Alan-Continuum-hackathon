-- Retrieval state for the invented demo notes and the versioned pilot policy.
-- Free text only in policy_* and in notes that CHECK (synthetic); no prompt or reply is stored.
BEGIN;

CREATE TABLE policy_documents (
	policy_doc_id VARCHAR(26) NOT NULL, 
	policy_id VARCHAR(60) NOT NULL, 
	version VARCHAR(30) NOT NULL, 
	effective_date DATE NOT NULL, 
	status VARCHAR(255) NOT NULL, 
	checksum VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_policy_documents PRIMARY KEY (policy_doc_id), 
	CONSTRAINT uq_policy_documents_policy_id UNIQUE (policy_id, version)
);

CREATE TABLE policy_passages (
	passage_ref VARCHAR(255) NOT NULL, 
	policy_doc_id VARCHAR(26) NOT NULL, 
	passage_key VARCHAR(30) NOT NULL, 
	position INTEGER NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	text TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_policy_passages PRIMARY KEY (passage_ref), 
	CONSTRAINT uq_policy_passages_policy_doc_id UNIQUE (policy_doc_id, position), 
	CONSTRAINT fk_policy_passages_policy_doc_id_policy_documents FOREIGN KEY(policy_doc_id) REFERENCES policy_documents (policy_doc_id)
);

CREATE TABLE intake_notes (
	note_id VARCHAR(26) NOT NULL, 
	member_ref VARCHAR(12) NOT NULL, 
	doc_ref VARCHAR(255) NOT NULL, 
	note_date DATE NOT NULL, 
	author_role VARCHAR(80) NOT NULL, 
	synthetic BOOLEAN NOT NULL, 
	text TEXT NOT NULL, 
	checksum VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_intake_notes PRIMARY KEY (note_id), 
	CONSTRAINT ck_intake_notes_synthetic CHECK (synthetic), 
	CONSTRAINT fk_intake_notes_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref), 
	CONSTRAINT uq_intake_notes_doc_ref UNIQUE (doc_ref)
);

CREATE INDEX ix_intake_notes_member_ref ON intake_notes (member_ref);

CREATE TABLE note_passages (
	passage_ref VARCHAR(255) NOT NULL, 
	note_id VARCHAR(26) NOT NULL, 
	position INTEGER NOT NULL, 
	start_offset INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_note_passages PRIMARY KEY (passage_ref), 
	CONSTRAINT uq_note_passages_note_id UNIQUE (note_id, position), 
	CONSTRAINT ck_note_passages_start_offset CHECK (start_offset >= 0), 
	CONSTRAINT fk_note_passages_note_id_intake_notes FOREIGN KEY(note_id) REFERENCES intake_notes (note_id)
);

CREATE TABLE rag_runs (
	run_id VARCHAR(26) NOT NULL, 
	member_ref VARCHAR(12) NOT NULL, 
	mode VARCHAR(20) NOT NULL, 
	review_mode VARCHAR(20) NOT NULL, 
	model VARCHAR(100), 
	policy_doc_id VARCHAR(26), 
	passage_count INTEGER NOT NULL, 
	fact_count INTEGER NOT NULL, 
	rejected_count INTEGER NOT NULL, 
	error_type VARCHAR(60), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_rag_runs PRIMARY KEY (run_id), 
	CONSTRAINT ck_rag_runs_mode CHECK (mode IN ('offline_fixture', 'hosted', 'none')), 
	CONSTRAINT ck_rag_runs_review_mode CHECK (review_mode IN ('offline_fixture', 'hosted', 'none')), 
	CONSTRAINT ck_rag_runs_counts CHECK (passage_count >= 0 AND fact_count >= 0 AND rejected_count >= 0), 
	CONSTRAINT fk_rag_runs_member_ref_members FOREIGN KEY(member_ref) REFERENCES members (member_ref), 
	CONSTRAINT fk_rag_runs_policy_doc_id_policy_documents FOREIGN KEY(policy_doc_id) REFERENCES policy_documents (policy_doc_id)
);

CREATE INDEX ix_rag_runs_member_ref_created_at ON rag_runs (member_ref, created_at);

CREATE TABLE extracted_facts (
	fact_id VARCHAR(26) NOT NULL, 
	run_id VARCHAR(26) NOT NULL, 
	field VARCHAR(30) NOT NULL, 
	value VARCHAR(255) NOT NULL, 
	assertion VARCHAR(10) NOT NULL, 
	clinical_status VARCHAR(10) NOT NULL, 
	resolution VARCHAR(10) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_extracted_facts PRIMARY KEY (fact_id), 
	CONSTRAINT ck_extracted_facts_field CHECK (field IN ('condition', 'symptom', 'allergy', 'procedure', 'support_need', 'living_situation', 'accessibility_aid')), 
	CONSTRAINT ck_extracted_facts_assertion CHECK (assertion IN ('affirmed', 'negated', 'uncertain')), 
	CONSTRAINT ck_extracted_facts_clinical_status CHECK (clinical_status IN ('active', 'historical', 'remission', 'unknown')), 
	CONSTRAINT ck_extracted_facts_resolution CHECK (resolution IN ('stated', 'reviewed', 'unknown')), 
	CONSTRAINT fk_extracted_facts_run_id_rag_runs FOREIGN KEY(run_id) REFERENCES rag_runs (run_id)
);

CREATE INDEX ix_extracted_facts_run_id ON extracted_facts (run_id);

CREATE TABLE fact_evidence (
	evidence_id VARCHAR(26) NOT NULL, 
	fact_id VARCHAR(26) NOT NULL, 
	passage_ref VARCHAR(255) NOT NULL, 
	span_start INTEGER NOT NULL, 
	span_end INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_fact_evidence PRIMARY KEY (evidence_id), 
	CONSTRAINT ck_fact_evidence_span CHECK (span_start >= 0 AND span_end > span_start), 
	CONSTRAINT fk_fact_evidence_fact_id_extracted_facts FOREIGN KEY(fact_id) REFERENCES extracted_facts (fact_id), 
	CONSTRAINT fk_fact_evidence_passage_ref_note_passages FOREIGN KEY(passage_ref) REFERENCES note_passages (passage_ref)
);

CREATE INDEX ix_fact_evidence_fact_id ON fact_evidence (fact_id);

CREATE TABLE model_calls (
	call_id VARCHAR(26) NOT NULL, 
	run_id VARCHAR(26) NOT NULL, 
	purpose VARCHAR(10) NOT NULL, 
	provider VARCHAR(30) NOT NULL, 
	model VARCHAR(100) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	error_type VARCHAR(60), 
	passage_count INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_model_calls PRIMARY KEY (call_id), 
	CONSTRAINT ck_model_calls_purpose CHECK (purpose IN ('extract', 'review')), 
	CONSTRAINT ck_model_calls_status CHECK (status IN ('ok', 'error')), 
	CONSTRAINT ck_model_calls_passage_count CHECK (passage_count >= 0), 
	CONSTRAINT fk_model_calls_run_id_rag_runs FOREIGN KEY(run_id) REFERENCES rag_runs (run_id)
);

CREATE INDEX ix_model_calls_run_id ON model_calls (run_id);

COMMIT;
