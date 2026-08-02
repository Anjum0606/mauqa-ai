-- Mauqa.ai — PostgreSQL schema
-- Use this when you move off SQLite (roughly when the pilot passes a few
-- thousand users, or as soon as two people need the same data at once).
--
--   psql -U postgres -c "CREATE DATABASE mauqa;"
--   psql -U postgres -d mauqa -f schema.sql

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ---------------------------------------------------------------- users

CREATE TABLE users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    phone_number        VARCHAR(20)  NOT NULL UNIQUE,
    name_urdu           VARCHAR(120),
    name_english        VARCHAR(120),
    profile_photo_url   TEXT,
    user_type           VARCHAR(10)  NOT NULL DEFAULT 'worker'
                        CHECK (user_type IN ('worker', 'employer', 'both')),
    skills              JSONB        NOT NULL DEFAULT '[]'::jsonb,
    experience_years    SMALLINT     NOT NULL DEFAULT 0,
    location_lat        NUMERIC(9,6),
    location_lng        NUMERIC(9,6),
    location_city       VARCHAR(80),
    location_area       VARCHAR(120),
    expected_salary_min INTEGER,
    expected_salary_max INTEGER,
    preferred_job_types JSONB        NOT NULL DEFAULT '[]'::jsonb,
    education_level     VARCHAR(60),
    languages           JSONB        NOT NULL DEFAULT '["ur"]'::jsonb,
    rating              NUMERIC(3,2) NOT NULL DEFAULT 0,
    total_reviews       INTEGER      NOT NULL DEFAULT 0,
    wallet_balance      NUMERIC(12,2) NOT NULL DEFAULT 0,
    is_verified         BOOLEAN      NOT NULL DEFAULT FALSE,
    cnic_hash           TEXT,        -- store a hash, never the raw CNIC
    fcm_token           TEXT,
    device_info         JSONB,
    preferred_language  VARCHAR(5)   NOT NULL DEFAULT 'ur',
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_active_at      TIMESTAMPTZ
);

CREATE INDEX idx_users_phone     ON users (phone_number);
CREATE INDEX idx_users_city      ON users (location_city);
CREATE INDEX idx_users_type      ON users (user_type);
CREATE INDEX idx_users_skills    ON users USING GIN (skills);

-- ---------------------------------------------------------- job_listings

CREATE TABLE job_listings (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    employer_id              UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title_urdu               VARCHAR(160) NOT NULL,
    title_english            VARCHAR(160),
    description_urdu         TEXT,
    description_english      TEXT,
    job_type                 VARCHAR(20) NOT NULL
                             CHECK (job_type IN ('full_time','part_time','daily_wage','gig','service')),
    category                 VARCHAR(40) NOT NULL,
    salary_min               INTEGER NOT NULL,
    salary_max               INTEGER NOT NULL,
    salary_type              VARCHAR(12) NOT NULL
                             CHECK (salary_type IN ('monthly','daily','per_task')),
    location_lat             NUMERIC(9,6),
    location_lng             NUMERIC(9,6),
    location_city            VARCHAR(80) NOT NULL,
    location_area            VARCHAR(120),
    required_skills          JSONB NOT NULL DEFAULT '[]'::jsonb,
    required_experience_years SMALLINT NOT NULL DEFAULT 0,
    is_active                BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified              BOOLEAN NOT NULL DEFAULT FALSE,
    views_count              INTEGER NOT NULL DEFAULT 0,
    applications_count       INTEGER NOT NULL DEFAULT 0,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at               TIMESTAMPTZ,
    CHECK (salary_max >= salary_min)
);

CREATE INDEX idx_jobs_active_city ON job_listings (is_active, location_city);
CREATE INDEX idx_jobs_category    ON job_listings (category);
CREATE INDEX idx_jobs_employer    ON job_listings (employer_id);
CREATE INDEX idx_jobs_created     ON job_listings (created_at DESC);
CREATE INDEX idx_jobs_skills      ON job_listings USING GIN (required_skills);

-- ---------------------------------------------------------- applications

CREATE TABLE applications (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id         UUID NOT NULL REFERENCES job_listings (id) ON DELETE CASCADE,
    worker_id      UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    status         VARCHAR(12) NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending','viewed','shortlisted','hired','rejected','completed')),
    ai_match_score NUMERIC(5,2),
    ai_match_reason TEXT,
    employer_notes TEXT,
    worker_notes   TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (job_id, worker_id)          -- one application per worker per job
);

CREATE INDEX idx_apps_worker ON applications (worker_id, status);
CREATE INDEX idx_apps_job    ON applications (job_id, ai_match_score DESC);

-- ---------------------------------------------------------- transactions

CREATE TABLE transactions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_user_id        UUID REFERENCES users (id),
    to_user_id          UUID REFERENCES users (id),
    job_id              UUID REFERENCES job_listings (id),
    application_id      UUID REFERENCES applications (id),
    amount              NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    commission_amount   NUMERIC(12,2) NOT NULL DEFAULT 0,
    commission_percent  NUMERIC(5,2)  NOT NULL DEFAULT 0,
    transaction_type    VARCHAR(12) NOT NULL
                        CHECK (transaction_type IN ('payment','commission','withdrawal','deposit','refund')),
    payment_method      VARCHAR(20)
                        CHECK (payment_method IN ('jazzcash','easypaisa','bank')),
    status              VARCHAR(12) NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','held','completed','failed','refunded')),
    payment_gateway_ref VARCHAR(120),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);

CREATE INDEX idx_tx_from   ON transactions (from_user_id, created_at DESC);
CREATE INDEX idx_tx_to     ON transactions (to_user_id, created_at DESC);
CREATE INDEX idx_tx_status ON transactions (status);
CREATE UNIQUE INDEX idx_tx_gateway_ref ON transactions (payment_gateway_ref)
    WHERE payment_gateway_ref IS NOT NULL;   -- blocks double-crediting a callback

-- -------------------------------------------------------- chat + courses

CREATE TABLE chat_sessions (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    session_type VARCHAR(20) NOT NULL DEFAULT 'job_search'
                 CHECK (session_type IN ('onboarding','job_search','support','skill_advice')),
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at     TIMESTAMPTZ
);

CREATE TABLE chat_messages (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id        UUID NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
    user_id           UUID REFERENCES users (id) ON DELETE SET NULL,
    sender_type       VARCHAR(8) NOT NULL CHECK (sender_type IN ('user','ai','system')),
    message_type      VARCHAR(16) NOT NULL DEFAULT 'text'
                      CHECK (message_type IN ('text','voice','job_card','quick_reply','profile')),
    content_text      TEXT,
    content_voice_url TEXT,
    metadata          JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_msgs_session ON chat_messages (session_id, created_at);

CREATE TABLE skill_courses (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title_urdu       VARCHAR(160) NOT NULL,
    title_english    VARCHAR(160),
    description      TEXT,
    provider_name    VARCHAR(120),
    provider_url     TEXT,
    skill_tags       JSONB NOT NULL DEFAULT '[]'::jsonb,
    duration_weeks   SMALLINT,
    cost             NUMERIC(10,2) NOT NULL DEFAULT 0,
    is_free          BOOLEAN NOT NULL DEFAULT TRUE,
    rating           NUMERIC(3,2) NOT NULL DEFAULT 0,
    enrollment_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE reviews (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_id      UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    reviewed_user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    job_id           UUID REFERENCES job_listings (id) ON DELETE SET NULL,
    rating           SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (reviewer_id <> reviewed_user_id)
);

CREATE INDEX idx_reviews_user ON reviews (reviewed_user_id);
