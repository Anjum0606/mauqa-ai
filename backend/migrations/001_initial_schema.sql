-- ============================================================================
-- Mauqa.ai — PostgreSQL Initial Schema
-- Migration: 001_initial_schema.sql
-- Target: PostgreSQL 15+
--
-- Apply with:  psql -U postgres -d mauqa -f 001_initial_schema.sql
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- EXTENSIONS
-- ----------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS "pgcrypto";    -- gen_random_uuid(), encryption
CREATE EXTENSION IF NOT EXISTS "pg_trgm";     -- fuzzy text search (Urdu/Roman Urdu titles)
CREATE EXTENSION IF NOT EXISTS "cube";        -- required by earthdistance
CREATE EXTENSION IF NOT EXISTS "earthdistance"; -- radius search without full PostGIS

-- NOTE: earthdistance is used instead of PostGIS deliberately.
-- PostGIS is ~100MB and overkill for "jobs within N km". earthdistance gives
-- us ll_to_earth() + earth_box() which is enough for city-scale radius search.

-- ----------------------------------------------------------------------------
-- ENUM TYPES
-- Using native enums (not VARCHAR + CHECK) so bad values fail at insert time.
-- ----------------------------------------------------------------------------
CREATE TYPE user_type_enum          AS ENUM ('worker', 'employer', 'both');
CREATE TYPE language_enum           AS ENUM ('urdu', 'english');
CREATE TYPE job_type_enum           AS ENUM ('full_time', 'part_time', 'daily_wage', 'gig', 'service');
CREATE TYPE salary_type_enum        AS ENUM ('monthly', 'daily', 'hourly', 'per_task');
CREATE TYPE application_status_enum AS ENUM ('pending', 'viewed', 'shortlisted', 'hired', 'rejected', 'completed', 'withdrawn');
CREATE TYPE transaction_type_enum   AS ENUM ('payment', 'commission', 'withdrawal', 'deposit', 'refund');
CREATE TYPE payment_method_enum     AS ENUM ('jazzcash', 'easypaisa', 'bank', 'wallet');
CREATE TYPE transaction_status_enum AS ENUM ('pending', 'held', 'completed', 'failed', 'refunded', 'cancelled');
CREATE TYPE session_type_enum       AS ENUM ('onboarding', 'job_search', 'support', 'skill_advice');
CREATE TYPE sender_type_enum        AS ENUM ('user', 'ai', 'system');
CREATE TYPE message_type_enum       AS ENUM ('text', 'voice', 'job_card', 'quick_reply', 'error');

-- ----------------------------------------------------------------------------
-- SHARED TRIGGER FUNCTION — auto-maintain updated_at
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- 1. USERS
-- ============================================================================
CREATE TABLE users (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Identity. Phone is the ONLY login credential (no email, no password).
    -- Stored E.164 normalised: +923001234567
    phone_number         VARCHAR(20)  NOT NULL UNIQUE,
    firebase_uid         VARCHAR(128) UNIQUE,

    name_urdu            VARCHAR(120),
    name_english         VARCHAR(120),
    profile_photo_url    TEXT,

    user_type            user_type_enum NOT NULL DEFAULT 'worker',

    -- Skills as JSONB so the AI can write structured objects without migrations.
    -- Shape: [{"name":"electrician","name_urdu":"الیکٹریشن","level":"intermediate","years":3}]
    skills               JSONB NOT NULL DEFAULT '[]'::jsonb,
    experience_years     SMALLINT NOT NULL DEFAULT 0
                         CHECK (experience_years >= 0 AND experience_years <= 70),

    -- Location. Nullable because onboarding may finish before GPS permission.
    location_lat         DOUBLE PRECISION CHECK (location_lat  BETWEEN -90  AND 90),
    location_lng         DOUBLE PRECISION CHECK (location_lng  BETWEEN -180 AND 180),
    location_city        VARCHAR(80),
    location_area        VARCHAR(120),

    expected_salary_min  NUMERIC(12,2) CHECK (expected_salary_min >= 0),
    expected_salary_max  NUMERIC(12,2) CHECK (expected_salary_max >= 0),
    CONSTRAINT users_salary_range_valid
        CHECK (expected_salary_max IS NULL
               OR expected_salary_min IS NULL
               OR expected_salary_max >= expected_salary_min),

    preferred_job_types  JSONB NOT NULL DEFAULT '[]'::jsonb,  -- ["daily_wage","gig"]
    education_level      VARCHAR(60),                          -- 'none','primary','matric','intermediate','bachelors'
    languages            JSONB NOT NULL DEFAULT '["urdu"]'::jsonb,

    rating               NUMERIC(3,2) NOT NULL DEFAULT 0.00
                         CHECK (rating >= 0 AND rating <= 5),
    total_reviews        INTEGER NOT NULL DEFAULT 0 CHECK (total_reviews >= 0),

    -- Money. NUMERIC never float — float rounding on PKR is unacceptable.
    -- Balance may not go negative; escrow holds are debited on hold, not on release.
    wallet_balance       NUMERIC(14,2) NOT NULL DEFAULT 0.00
                         CHECK (wallet_balance >= 0),

    is_verified          BOOLEAN NOT NULL DEFAULT FALSE,
    is_banned            BOOLEAN NOT NULL DEFAULT FALSE,
    -- CNIC encrypted at the application layer (pgcrypto or KMS) — never plaintext.
    cnic_encrypted       BYTEA,
    cnic_hash            VARCHAR(64) UNIQUE,  -- SHA-256, lets us detect duplicate CNICs
                                              -- for fraud checks without decrypting

    fcm_token            TEXT,
    device_info          JSONB NOT NULL DEFAULT '{}'::jsonb,
    signup_ip            INET,

    preferred_language   language_enum NOT NULL DEFAULT 'urdu',

    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_phone           ON users (phone_number);
CREATE INDEX idx_users_type            ON users (user_type) WHERE is_banned = FALSE;
CREATE INDEX idx_users_city            ON users (location_city);
CREATE INDEX idx_users_skills_gin      ON users USING GIN (skills jsonb_path_ops);
CREATE INDEX idx_users_job_types_gin   ON users USING GIN (preferred_job_types jsonb_path_ops);
CREATE INDEX idx_users_last_active     ON users (last_active_at DESC);
-- Geo index for "workers near this job"
CREATE INDEX idx_users_earth ON users USING GIST (ll_to_earth(location_lat, location_lng))
    WHERE location_lat IS NOT NULL AND location_lng IS NOT NULL;
-- Fraud: multiple accounts from one IP
CREATE INDEX idx_users_signup_ip ON users (signup_ip) WHERE signup_ip IS NOT NULL;

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ============================================================================
-- 2. JOB LISTINGS
-- ============================================================================
CREATE TABLE job_listings (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    employer_id              UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    title_urdu               VARCHAR(200) NOT NULL,
    title_english            VARCHAR(200),
    description_urdu         TEXT NOT NULL,
    description_english      TEXT,

    job_type                 job_type_enum NOT NULL,
    category                 VARCHAR(60) NOT NULL,   -- driver, labour, office, maid, freelance...

    salary_min               NUMERIC(12,2) NOT NULL CHECK (salary_min >= 0),
    salary_max               NUMERIC(12,2) NOT NULL CHECK (salary_max >= 0),
    salary_type              salary_type_enum NOT NULL DEFAULT 'monthly',
    CONSTRAINT jobs_salary_range_valid CHECK (salary_max >= salary_min),

    location_lat             DOUBLE PRECISION CHECK (location_lat BETWEEN -90 AND 90),
    location_lng             DOUBLE PRECISION CHECK (location_lng BETWEEN -180 AND 180),
    location_city            VARCHAR(80)  NOT NULL,
    location_area            VARCHAR(120),

    required_skills          JSONB NOT NULL DEFAULT '[]'::jsonb,
    required_experience_years SMALLINT NOT NULL DEFAULT 0
                             CHECK (required_experience_years >= 0),

    -- Cached embedding of title+description for vector matching.
    -- Stored as JSONB float array so this schema stays pgvector-free;
    -- swap to `vector(1536)` once pgvector is installed on the GCP instance.
    embedding                JSONB,

    is_active                BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified              BOOLEAN NOT NULL DEFAULT FALSE,
    is_flagged               BOOLEAN NOT NULL DEFAULT FALSE,  -- fraud detection output

    views_count              INTEGER NOT NULL DEFAULT 0 CHECK (views_count >= 0),
    applications_count       INTEGER NOT NULL DEFAULT 0 CHECK (applications_count >= 0),

    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at               TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '30 days')
);

-- The hot path: "active, unexpired jobs in my city, newest first"
CREATE INDEX idx_jobs_active_feed
    ON job_listings (location_city, created_at DESC)
    WHERE is_active = TRUE AND is_flagged = FALSE;

CREATE INDEX idx_jobs_employer   ON job_listings (employer_id, created_at DESC);
CREATE INDEX idx_jobs_category   ON job_listings (category) WHERE is_active = TRUE;
CREATE INDEX idx_jobs_type       ON job_listings (job_type) WHERE is_active = TRUE;
CREATE INDEX idx_jobs_salary     ON job_listings (salary_min, salary_max) WHERE is_active = TRUE;
CREATE INDEX idx_jobs_expires    ON job_listings (expires_at) WHERE is_active = TRUE;
CREATE INDEX idx_jobs_skills_gin ON job_listings USING GIN (required_skills jsonb_path_ops);

-- Radius search: GET /jobs/nearby?lat=&lng=&radius=
CREATE INDEX idx_jobs_earth ON job_listings USING GIST (ll_to_earth(location_lat, location_lng))
    WHERE is_active = TRUE AND location_lat IS NOT NULL;

-- Fuzzy Urdu/Roman-Urdu title search (voice search often returns near-misses)
CREATE INDEX idx_jobs_title_trgm ON job_listings USING GIN (title_urdu gin_trgm_ops);

CREATE TRIGGER trg_jobs_updated_at
    BEFORE UPDATE ON job_listings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ============================================================================
-- 3. APPLICATIONS
-- ============================================================================
CREATE TABLE applications (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID NOT NULL REFERENCES job_listings(id) ON DELETE CASCADE,
    worker_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    status          application_status_enum NOT NULL DEFAULT 'pending',

    ai_match_score  NUMERIC(5,2) CHECK (ai_match_score BETWEEN 0 AND 100),
    ai_match_reason TEXT,          -- human-readable Urdu explanation shown to employer

    employer_notes  TEXT,
    worker_notes    TEXT,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- A worker may only apply to a given job once. This constraint is what makes
    -- the one-tap apply button idempotent under flaky 2G retries.
    CONSTRAINT uq_application_job_worker UNIQUE (job_id, worker_id)
);

CREATE INDEX idx_apps_worker    ON applications (worker_id, created_at DESC);
-- Employer's applicant list, best match first
CREATE INDEX idx_apps_job_score ON applications (job_id, ai_match_score DESC NULLS LAST);
CREATE INDEX idx_apps_status    ON applications (status);

CREATE TRIGGER trg_apps_updated_at
    BEFORE UPDATE ON applications
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Keep job_listings.applications_count accurate without an extra query per read.
CREATE OR REPLACE FUNCTION bump_application_count()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE job_listings
           SET applications_count = applications_count + 1
         WHERE id = NEW.job_id;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE job_listings
           SET applications_count = GREATEST(applications_count - 1, 0)
         WHERE id = OLD.job_id;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_apps_count
    AFTER INSERT OR DELETE ON applications
    FOR EACH ROW EXECUTE FUNCTION bump_application_count();

-- ============================================================================
-- 4. TRANSACTIONS  (escrow ledger)
-- ============================================================================
CREATE TABLE transactions (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- NULL from_user = money entering the system (deposit from JazzCash)
    -- NULL to_user   = money leaving the system (withdrawal) or platform commission
    from_user_id         UUID REFERENCES users(id) ON DELETE SET NULL,
    to_user_id           UUID REFERENCES users(id) ON DELETE SET NULL,

    job_id               UUID REFERENCES job_listings(id) ON DELETE SET NULL,
    application_id       UUID REFERENCES applications(id) ON DELETE SET NULL,

    amount               NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    commission_amount    NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (commission_amount >= 0),
    commission_percent   NUMERIC(5,2)  NOT NULL DEFAULT 0
                         CHECK (commission_percent BETWEEN 0 AND 100),
    CONSTRAINT txn_commission_not_over_amount CHECK (commission_amount <= amount),

    transaction_type     transaction_type_enum   NOT NULL,
    payment_method       payment_method_enum,
    status               transaction_status_enum NOT NULL DEFAULT 'pending',

    payment_gateway_ref  VARCHAR(128),   -- JazzCash/EasyPaisa txn id
    failure_reason       TEXT,

    -- Client-supplied idempotency key. Critical: on 2G, the app WILL retry a
    -- deposit call it never saw a response for. This makes the retry a no-op.
    idempotency_key      VARCHAR(80) UNIQUE,

    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at         TIMESTAMPTZ
);

CREATE INDEX idx_txn_from       ON transactions (from_user_id, created_at DESC);
CREATE INDEX idx_txn_to         ON transactions (to_user_id, created_at DESC);
CREATE INDEX idx_txn_job        ON transactions (job_id);
CREATE INDEX idx_txn_status     ON transactions (status) WHERE status IN ('pending', 'held');
CREATE INDEX idx_txn_gateway_ref ON transactions (payment_gateway_ref)
    WHERE payment_gateway_ref IS NOT NULL;

-- Only one live escrow hold per application — prevents double-funding a job.
CREATE UNIQUE INDEX uq_txn_active_escrow
    ON transactions (application_id)
    WHERE transaction_type = 'payment' AND status = 'held';

-- ============================================================================
-- 5. CHAT SESSIONS
-- ============================================================================
CREATE TABLE chat_sessions (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_type session_type_enum NOT NULL DEFAULT 'job_search',
    title        VARCHAR(160),     -- auto-generated summary for the history list
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at     TIMESTAMPTZ
);

CREATE INDEX idx_sessions_user ON chat_sessions (user_id, created_at DESC);
-- A user should have at most one open session at a time.
CREATE UNIQUE INDEX uq_sessions_one_active
    ON chat_sessions (user_id) WHERE is_active = TRUE;

-- ============================================================================
-- 6. CHAT MESSAGES
-- ============================================================================
CREATE TABLE chat_messages (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id        UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    sender_type       sender_type_enum  NOT NULL,
    message_type      message_type_enum NOT NULL DEFAULT 'text',

    content_text      TEXT,
    content_voice_url TEXT,
    voice_duration_ms INTEGER CHECK (voice_duration_ms >= 0),

    -- metadata carries job cards, quick replies, function-call results:
    -- {"job_ids":[...], "quick_replies":["ہاں","نہیں"], "tool":"search_jobs"}
    metadata          JSONB NOT NULL DEFAULT '{}'::jsonb,

    -- Client-generated UUID, so an offline-queued message that syncs twice
    -- does not appear twice in the thread.
    client_msg_id     VARCHAR(80) UNIQUE,

    tokens_used       INTEGER,   -- cost tracking per message
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT msg_has_content
        CHECK (content_text IS NOT NULL OR content_voice_url IS NOT NULL
               OR metadata <> '{}'::jsonb)
);

-- Primary read pattern: last N messages of a session, oldest-last
CREATE INDEX idx_messages_session ON chat_messages (session_id, created_at DESC);
CREATE INDEX idx_messages_user    ON chat_messages (user_id, created_at DESC);
-- Chat history search
CREATE INDEX idx_messages_text_trgm ON chat_messages USING GIN (content_text gin_trgm_ops)
    WHERE content_text IS NOT NULL;

-- ============================================================================
-- 7. SKILL COURSES
-- ============================================================================
CREATE TABLE skill_courses (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title_urdu       VARCHAR(200) NOT NULL,
    title_english    VARCHAR(200),
    description      TEXT,
    provider_name    VARCHAR(120),      -- DigiSkills, TEVTA, NAVTTC, Coursera...
    provider_url     TEXT,
    skill_tags       JSONB NOT NULL DEFAULT '[]'::jsonb,
    duration_weeks   SMALLINT CHECK (duration_weeks > 0),
    cost             NUMERIC(10,2) NOT NULL DEFAULT 0 CHECK (cost >= 0),
    is_free          BOOLEAN NOT NULL DEFAULT TRUE,
    language         language_enum NOT NULL DEFAULT 'urdu',
    rating           NUMERIC(3,2) NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5),
    enrollment_count INTEGER NOT NULL DEFAULT 0 CHECK (enrollment_count >= 0),
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_courses_tags_gin ON skill_courses USING GIN (skill_tags jsonb_path_ops);
CREATE INDEX idx_courses_free     ON skill_courses (is_free) WHERE is_active = TRUE;

-- ============================================================================
-- 8. REVIEWS
-- ============================================================================
CREATE TABLE reviews (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reviewed_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_id           UUID REFERENCES job_listings(id) ON DELETE SET NULL,

    rating           SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT reviews_no_self CHECK (reviewer_id <> reviewed_user_id),
    -- One review per person per job, in each direction.
    CONSTRAINT uq_review_per_job UNIQUE (reviewer_id, reviewed_user_id, job_id)
);

CREATE INDEX idx_reviews_reviewed ON reviews (reviewed_user_id, created_at DESC);

-- Recalculate the reviewed user's cached rating whenever reviews change.
CREATE OR REPLACE FUNCTION recalc_user_rating()
RETURNS TRIGGER AS $$
DECLARE
    target UUID := COALESCE(NEW.reviewed_user_id, OLD.reviewed_user_id);
BEGIN
    UPDATE users u
       SET rating = COALESCE(agg.avg_rating, 0),
           total_reviews = COALESCE(agg.cnt, 0)
      FROM (
            SELECT AVG(rating)::NUMERIC(3,2) AS avg_rating, COUNT(*) AS cnt
              FROM reviews
             WHERE reviewed_user_id = target
           ) agg
     WHERE u.id = target;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_reviews_recalc
    AFTER INSERT OR UPDATE OR DELETE ON reviews
    FOR EACH ROW EXECUTE FUNCTION recalc_user_rating();

COMMIT;

-- ============================================================================
-- SANITY CHECK — run after applying
--   SELECT table_name FROM information_schema.tables
--    WHERE table_schema = 'public' ORDER BY table_name;
-- Expect 8 tables.
-- ============================================================================
