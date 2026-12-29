-- MAES v3 Schema Migrations: Cross-Session Epistemic Memory & Human Study Tables

CREATE TABLE IF NOT EXISTS concept_memory_state (
    student_id TEXT NOT NULL,
    concept TEXT NOT NULL,
    mastery DOUBLE PRECISION NOT NULL DEFAULT 0.15,
    stability DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    decay_lambda DOUBLE PRECISION NOT NULL DEFAULT 0.10,
    last_retention DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    recall_count INTEGER NOT NULL DEFAULT 0,
    last_practiced_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, concept)
);

CREATE TABLE IF NOT EXISTS study_participants (
    participant_id TEXT PRIMARY KEY,
    assigned_arm TEXT NOT NULL,
    cohort TEXT NOT NULL DEFAULT 'default',
    registered_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS study_assessments (
    id BIGSERIAL PRIMARY KEY,
    participant_id TEXT NOT NULL REFERENCES study_participants(participant_id),
    phase TEXT NOT NULL, -- 'pretest' | 'posttest' | 'delayed_retention' | 'transfer'
    score DOUBLE PRECISION NOT NULL,
    responses_json JSONB,
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
