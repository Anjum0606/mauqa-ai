-- ============================================================================
-- Mauqa.ai — Employer Subscriptions + Worker Priority Segment
-- Migration: 002_employer_subscriptions.sql
-- Target: PostgreSQL 15+
--
-- Additive only — does not modify any table/column/type from 001.
-- Apply with:  psql -U postgres -d mauqa -f 002_employer_subscriptions.sql
-- (docker-compose only auto-runs migrations/ on first container boot, so
--  this must be applied by hand against an already-initialized dev DB)
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- ENUM TYPES
-- Native enums, matching the convention established in 001.
-- ----------------------------------------------------------------------------
CREATE TYPE plan_type_enum         AS ENUM ('free', 'professional', 'business');
CREATE TYPE priority_segment_enum  AS ENUM (
    'skilled_blue_collar', 'student', 'freelancer',
    'daily_wage', 'home_based_woman', 'domestic_worker'
);

-- New session type for WhatsApp-originated job posting (see app/routes/whatsapp.py).
-- Safe inside this transaction: the value is not used by any statement below.
ALTER TYPE session_type_enum ADD VALUE 'whatsapp_job_post';

-- ============================================================================
-- USERS — worker priority segment (additive column)
-- ============================================================================
-- Nullable, no default, no backfill — existing users stay NULL until a
-- worker (or the matching pipeline) sets one. Not an account tier; this is
-- the worker-category concept from the phased launch.
ALTER TABLE users ADD COLUMN priority_segment priority_segment_enum;

CREATE INDEX idx_users_priority_segment ON users (priority_segment)
    WHERE priority_segment IS NOT NULL;

-- ============================================================================
-- 9. EMPLOYER SUBSCRIPTIONS
-- ============================================================================
-- One current-state row per employer (not a billing-history table). No RLS —
-- access is enforced in the route layer, same as every other table in this
-- schema (see app/core/security.py's get_current_user).
--
-- There is no payment integration yet (JazzCash/EasyPaisa are last on the
-- roadmap on purpose), so plan_type is set by a manual DB update for now —
-- there is deliberately no self-serve upgrade path or admin API here.
CREATE TABLE employer_subscriptions (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id               UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,

    plan_type             plan_type_enum NOT NULL DEFAULT 'free',
    -- NULL = unlimited (business tier). The free/professional numeric limits
    -- (5 / 20) are set by application code at row-creation time, not a DB
    -- default per tier — see app/services/subscriptions.py.
    post_limit            INTEGER CHECK (post_limit IS NULL OR post_limit >= 0),
    posts_used            INTEGER NOT NULL DEFAULT 0 CHECK (posts_used >= 0),

    -- Reset monthly via a lazy check-on-read in app/services/subscriptions.py
    -- (compares this to NOW() when the quota is enforced) — not a cron job or
    -- Celery beat schedule. Celery isn't wired up anywhere in this codebase
    -- yet (app/worker.py doesn't exist despite being referenced in
    -- docker-compose.yml), so standing up real Beat infrastructure for one
    -- housekeeping check would be disproportionate.
    billing_period_start  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TRIGGER trg_employer_subscriptions_updated_at
    BEFORE UPDATE ON employer_subscriptions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMIT;

-- ============================================================================
-- SANITY CHECK — run after applying
--   SELECT typname FROM pg_type WHERE typname IN ('plan_type_enum', 'priority_segment_enum');
--   -- expect 2 rows
--   SELECT enumlabel FROM pg_enum WHERE enumtypid = 'session_type_enum'::regtype;
--   -- expect 5 rows, including 'whatsapp_job_post'
--   SELECT column_name FROM information_schema.columns
--    WHERE table_name = 'users' AND column_name = 'priority_segment';
--   -- expect 1 row
--   SELECT count(*) FROM employer_subscriptions;
--   -- expect 0
-- ============================================================================
