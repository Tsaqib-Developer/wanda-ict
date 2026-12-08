-- JuruIF Native PostgreSQL Initial Schema Migration (PostgreSQL 15+)
-- Standalone PostgreSQL schema — zero Supabase dependencies.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------------------
-- Shared trigger helper to keep updated_at current on mutable tables
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------------------
-- 1. public.users (Students and Admins — native PostgreSQL authentication)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.users (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email          TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    nim            TEXT UNIQUE,
    full_name      TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_student_requires_nim CHECK (
        (role = 'student' AND nim IS NOT NULL AND length(trim(nim)) > 0)
        OR (role = 'admin')
    )
);

CREATE INDEX IF NOT EXISTS idx_users_role ON public.users(role);
CREATE INDEX IF NOT EXISTS idx_users_email_lower ON public.users(lower(email));

DROP TRIGGER IF EXISTS trg_users_set_updated_at ON public.users;
CREATE TRIGGER trg_users_set_updated_at
    BEFORE UPDATE ON public.users
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. public.revoked_tokens (JWT revocation list for /api/v1/auth/logout)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.revoked_tokens (
    jti         TEXT PRIMARY KEY,
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at ON public.revoked_tokens(expires_at);

-- ---------------------------------------------------------------------------
-- 3. public.intents
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intents (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    intent_code       TEXT NOT NULL UNIQUE,
    display_name      TEXT,
    canonical_answer  TEXT NOT NULL CHECK (length(trim(canonical_answer)) > 0),
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intents_active_code
    ON public.intents(intent_code) WHERE is_active = TRUE;

DROP TRIGGER IF EXISTS trg_intents_set_updated_at ON public.intents;
CREATE TRIGGER trg_intents_set_updated_at
    BEFORE UPDATE ON public.intents
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. public.intent_questions
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.intent_questions (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    intent_id            UUID NOT NULL REFERENCES public.intents(id) ON DELETE CASCADE,
    question_text        TEXT NOT NULL CHECK (length(trim(question_text)) > 0 AND length(question_text) <= 500),
    question_normalized  TEXT NOT NULL UNIQUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_intent_questions_intent_id
    ON public.intent_questions(intent_id);

DROP TRIGGER IF EXISTS trg_intent_questions_set_updated_at ON public.intent_questions;
CREATE TRIGGER trg_intent_questions_set_updated_at
    BEFORE UPDATE ON public.intent_questions
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. public.chat_sessions (Authenticated NIM students ONLY; never guests)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.chat_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL CHECK (length(trim(title)) > 0 AND length(title) <= 120),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_updated
    ON public.chat_sessions(user_id, updated_at DESC);

DROP TRIGGER IF EXISTS trg_chat_sessions_set_updated_at ON public.chat_sessions;
CREATE TRIGGER trg_chat_sessions_set_updated_at
    BEFORE UPDATE ON public.chat_sessions
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 6. public.chat_messages
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id             UUID NOT NULL REFERENCES public.chat_sessions(id) ON DELETE CASCADE,
    user_id                UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    sender                 TEXT NOT NULL CHECK (sender IN ('user', 'assistant')),
    content                TEXT NOT NULL CHECK (length(trim(content)) > 0),
    predicted_intent_code  TEXT,
    confidence             DOUBLE PRECISION CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
    is_in_scope            BOOLEAN,
    model_version          TEXT,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_created
    ON public.chat_messages(session_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_chat_messages_user_created
    ON public.chat_messages(user_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 7. public.training_jobs (DB-enforced single active training job lock)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.training_jobs (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    triggered_by       UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    status             TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    model_version      TEXT,
    base_model         TEXT NOT NULL DEFAULT 'indobenchmark/indobert-base-p1',
    dataset_row_count  INTEGER NOT NULL CHECK (dataset_row_count > 0),
    num_intents        INTEGER NOT NULL CHECK (num_intents > 0),
    dataset_sha256     TEXT NOT NULL,
    hyperparams        JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message      TEXT,
    started_at         TIMESTAMPTZ,
    completed_at       TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_training_jobs_single_active
    ON public.training_jobs ((1))
    WHERE status IN ('queued', 'running');

CREATE INDEX IF NOT EXISTS idx_training_jobs_created_desc
    ON public.training_jobs(created_at DESC);

-- ---------------------------------------------------------------------------
-- 8. public.evaluation_reports
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.evaluation_reports (
    id                        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    training_job_id           UUID REFERENCES public.training_jobs(id) ON DELETE SET NULL,
    trigger_source            TEXT NOT NULL CHECK (trigger_source IN ('ui_retrain', 'ui_eval', 'offline')),
    model_version             TEXT NOT NULL,
    dataset_version           TEXT NOT NULL,
    oos_threshold             DOUBLE PRECISION NOT NULL CHECK (oos_threshold > 0.0 AND oos_threshold < 1.0),
    accuracy                  DOUBLE PRECISION NOT NULL CHECK (accuracy >= 0.0 AND accuracy <= 1.0),
    macro_f1                  DOUBLE PRECISION NOT NULL CHECK (macro_f1 >= 0.0 AND macro_f1 <= 1.0),
    weighted_f1               DOUBLE PRECISION CHECK (weighted_f1 IS NULL OR (weighted_f1 >= 0.0 AND weighted_f1 <= 1.0)),
    per_class_metrics         JSONB NOT NULL,
    confusion_matrix_summary  JSONB NOT NULL,
    oos_metrics               JSONB,
    evaluated_by              UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_evaluation_reports_created_desc
    ON public.evaluation_reports(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_evaluation_reports_model_version
    ON public.evaluation_reports(model_version);

-- ---------------------------------------------------------------------------
-- 9. public.admin_audit_logs (Append-only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.admin_audit_logs (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id       UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    action         TEXT NOT NULL,
    resource_type  TEXT NOT NULL,
    resource_id    TEXT,
    details        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_created_desc
    ON public.admin_audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_admin_id
    ON public.admin_audit_logs(admin_id);
