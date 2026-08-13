# CLAUDE.md — Mauqa.ai

This file is read automatically at the start of every Claude Code session.
Keep it current: when a decision changes, change it here.

## What this is

Mauqa.ai is an Urdu-first, AI-powered employment marketplace for Pakistan.
A worker speaks one sentence in Urdu, the assistant builds their profile, and
the app matches them to work nearby. Tagline: "Mauqa do, zindagi badlo."

Domain: mauqa-ai.com

## Who uses it

- Blue-collar workers: labourers, drivers, mechanics, maids, cooks, guards
- Skilled trades: plumbers, electricians, tailors, beauticians
- Women working from home: stitching, tuition, cooking, beauty
- Employers: small shops, offices, households, contractors

Many users cannot read fluently in any language. Assume low literacy, an
old Android phone, a patchy 2G or 3G connection, and no patience for forms.

## Who you are working with

The owner is a beginner developer building this himself, on Windows with
PowerShell. Work accordingly:

- **One step at a time.** Give a single step, wait for confirmation, then the
  next. Never dump a ten-step procedure.
- **Each step must be complete.** Exact commands, exact file paths, and what
  the user should see when it worked.
- **Explain what a command does** before running anything destructive.
- **Small changes.** Prefer one file at a time over sweeping refactors.
- **Verify before moving on.** After any change, say how to check it works.

## Environment

- Windows, PowerShell, projects live in `C:\Projects`
- Node.js 24, npm 11, Git, Android SDK at `C:\Android\sdk`
- No Mac available, so iOS builds are not possible. Android and web only.
- Test on a real Android phone through Expo Go, not an emulator.

## Stack

Frontend (`src/`, Expo Router)
- Expo + React Native, TypeScript
- Routing is **expo-router**: screens live in `src/app/`. The chat screen is
  `src/app/index.tsx`; its logic and components live in `src/mauqa/`.
- Add no further packages without discussing it first. Before installing
  anything, say what it costs in APK size and whether it works on Android 7.
- Planned when needed: React Navigation, Zustand, i18next, FlashList

Backend (`backend/`)
- Python 3.12, FastAPI, async SQLAlchemy 2.0, PostgreSQL 16 — run via Docker
  Compose alongside Redis, MongoDB, and a Celery worker.
- Schema: `backend/migrations/001_initial_schema.sql` (8 tables — users,
  job_listings, applications, transactions, chat_sessions, chat_messages,
  skill_courses, reviews) plus `002_employer_subscriptions.sql` (adds
  `employer_subscriptions` and `users.priority_segment`, additive only).
  Matching ORM models in `backend/app/models/`.
- Run locally: `cd backend`, then `docker compose up -d postgres redis mongo api`
- The old SQLite backend is archived in `backend/_old_backup/` — do not use
  or reference it.

Services, in the order they will be needed
- Firebase Auth for phone OTP
- Google Cloud speech-to-text and text-to-speech for Urdu voice
- OpenAI for free-form questions outside the scripted flow
- JazzCash and EasyPaisa for payments — last, and only when real placements exist

## Constraints that are not negotiable

- APK under 30 MB
- Works on 2 GB RAM, Android 7 and up
- Usable on 2G: no blocking spinners, cached data, queued actions
- Touch targets at least 48 px
- Every user-facing string in Urdu. English is developer-facing only.

## Brand

Full rules in `docs/BRAND.md` and `brand/BRAND.md` — read it before any visual work. Icon, splash
and logo assets are in `assets/` (and the source files in `brand/`); Expo config reference is in
`setup.ps1`.

Colours are defined in `src/mauqa/theme.ts`. Never hardcode a colour
anywhere else. Do not ship font files: the app is Urdu-first and Poppins has
no Urdu glyphs — `docs/BRAND.md` explains why.

- Teal `#0D9488` — primary
- Deep teal `#0F5F5A` — text and dark surfaces
- Amber `#F59E0B` — accents, the mic button, money
- Card `#F1F8F7`, border `#DDECEA`, muted text `#5C8783`

## Code conventions

- TypeScript everywhere on the frontend, with real types, no `any`
- Comments in English explaining *why*, not restating the code
- One component per file, in `src/components/`
- All API calls go through a service module, never inline in a screen
- Python: type hints, docstrings on anything non-obvious
- Secrets only in `.env`, which is git-ignored. Never commit a key.

## What exists today

- Urdu chat onboarding: five questions, profile card, job matching, apply.
  Runs entirely on-device (`src/mauqa/assistant.ts`), no network call, so
  it works the same regardless of connection quality.
- Job scoring: category 55, distance up to 25, salary type, employer rating
  — that's `assistant.ts`'s own simplified local demo scoring, independent
  of the real backend algorithm (see Current progress below); the two are
  not the same weighting.
- Backend: PostgreSQL schema, SQLAlchemy models, and all routers (auth,
  users, jobs, applications, chat) are built, tested, and wired to the
  frontend end to end — see Current progress below for full detail. Only
  the onboarding wizard above stays local; everything past it (real chat,
  profile save, apply, login) talks to the backend for real.

## Current progress

- Backend done and tested: all routers built and registered in
  `app/main.py` — `auth`, `users`, `jobs`, `applications`, `chat`
  (including WebSocket streaming). Schemas in `app/schemas/`, auth in
  `app/core/security.py` (Firebase phone-OTP verification, app-level JWT,
  Redis-backed OTP rate limiting). Full pytest suite green, OpenAI and
  Firebase fully mocked — no live calls, no keys needed to run it.
- Job matching engine: `backend/app/services/matching.py` — weighted
  scoring (skills 40%, location 25%, salary 20%, employer rating 15%),
  returns a score plus a short Urdu reason. Tests in
  `backend/tests/test_matching.py`.
- Found and fixed a real bug while live-testing the chatbot's search_jobs
  tool: the city/category search filters matched exact strings only, so a
  model saying "Lahore, Pakistan" instead of plain "Lahore" silently
  returned zero jobs. Fixed in `app/core/search.py` — city names normalize
  (strip trailing ", Pakistan"/"City"/etc.) then match exactly, to avoid
  a worse bug a naive substring match would reintroduce (e.g. "Kot" would
  match Sialkot, Kotri, and Kot Addu — three unrelated cities). Category
  keeps a substring match since it doesn't have that collision risk.
- Backend running in Docker: `docker compose up -d postgres redis mongo api`.
- Manual dev tools in `backend/scripts/` (not part of the pytest suite —
  some make real, billed OpenAI calls): seed test job listings, a live
  chatbot smoke test, and matching-engine diagnostics.
- Employer job-posting via WhatsApp — backend done and tested (built ahead
  of the in-app Employer UI on purpose, see Roadmap): a webhook
  (`app/routes/whatsapp.py`) receives text or voice-note messages from an
  employer's own WhatsApp, transcribes voice via `app/services/stt.py`
  (Google Cloud Speech-to-Text v2, Chirp), and runs the conversation
  through `app/services/employer_chatbot.py` — a sibling to the
  worker-facing `ChatbotService`, not a reuse of it, since that class's
  system prompt and tools are entirely worker-facing. Replies are
  text-only via `app/services/whatsapp.py`, always inside the free
  24-hour customer-service window, never a template message. Every
  inbound message is de-duplicated by its WhatsApp message id
  (`chat_messages.client_msg_id`) so a Meta webhook retry can't
  double-post a job or double-charge quota.
  - Posting is metered by `employer_subscriptions` (free=5,
    professional=20, business=unlimited posts/month) via
    `app/services/subscriptions.py`. There's no payment integration yet,
    so `plan_type` upgrades are a **manual DB update**, not an API:
    `UPDATE employer_subscriptions SET plan_type = 'professional', post_limit = 20 WHERE user_id = '<uuid>';`
    (set both columns together — see that file's module docstring).
  - `posts_used` resets monthly via a lazy check-on-read, not a
    scheduled job — Celery is referenced in `docker-compose.yml` and
    `requirements.txt` but isn't actually wired up (`app/worker.py`
    doesn't exist), so real Beat infrastructure wasn't worth standing up
    for one housekeeping check.
  - `users.priority_segment` (worker category: skilled_blue_collar,
    student, freelancer, daily_wage, home_based_woman, domestic_worker)
    landed in the same migration — nullable, not yet consumed by
    `services/matching.py`.
  - Not yet activated with real users: needs a real Meta WhatsApp
    Business API app + credentials (`WHATSAPP_ACCESS_TOKEN`,
    `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`,
    `WHATSAPP_APP_SECRET` in `.env`) and a GCP project
    (`GOOGLE_CLOUD_PROJECT_ID`) for STT — see "Things that will bite"
    for the WhatsApp pricing change to check before going live.
- Frontend now wired to the real backend end to end (`docs/API.md`
  deleted — it documented a step-wizard chat contract that was never
  built; the real chat is session + message endpoints, see
  `app/routes/chat.py` and `src/mauqa/chatService.ts`):
  - Auth bridge: Firebase ID token exchanged for the backend's own JWT
    via `POST /auth/verify-otp` right after phone-OTP confirms, stored
    in `expo-secure-store` (`src/mauqa/session.ts`).
  - Onboarding wizard gained a city step (Lahore, Karachi, Islamabad,
    Faisalabad, Multan, or type your own) — defaulting to Lahore would
    have silently sent every other city's worker the wrong jobs.
  - The profile the wizard builds is saved for real via
    `PATCH /users/{id}` once confirmed (`src/mauqa/profileSync.ts`),
    prompting login first if needed — skippable, retried automatically
    the next time the user does log in.
  - Once onboarding confirms, the chat screen switches into the real
    AI chat (`POST /chat/sessions` + `.../messages`) instead of the
    scripted wizard. Any failure — network down, or simply not logged
    in — falls back to the existing local wizard logic unchanged.
  - `employer_rating`/`employer_review_count` added to the backend's
    job schemas (`JobRead`, `JobListItem`, `JobCardOut`) and rendered
    on real job cards — a worker's main defense against fake job ads.
  - Real apply: backend-sourced job cards call `POST /applications`.
    Local sample jobs are marked with a "نمونہ کام" (example) badge and
    never claim a fake success — tapping apply explains nothing was
    sent. A failed real apply shows an honest error too.
- Next up: see Roadmap & progress below.

## What does not exist

Real voice input in the app (the mic button is a stub — though the STT
backend it would call now exists, proven via WhatsApp, see Current
progress), an in-app employer UI, payments, push notifications. (Phone
OTP login, GPT-powered chat, real backend-wired job applications, and
WhatsApp employer job-posting are all live/built — see Current progress.
Only the offline sample/demo jobs shown before a real search stay local by
design, clearly marked as examples in the UI.)

See `docs/BUILD_PLAN.md` for the original milestone-by-milestone build order
(M1-M9) — the Roadmap below is the current, actively-tracked version of the
same plan, since several of those milestones are now done or reordered.
Payments come last on purpose — escrow is the riskiest piece and may be a
regulated activity in Pakistan.

## Roadmap & progress

Remaining work, in order. **Update this section the moment a phase
completes** — move it to "done", promote the next one to "next up". This is
the single source of truth for "what's next," not the milestone list in
`docs/BUILD_PLAN.md`.

1. ⬜ **Next up — Real-device testing.** Verify the full flow (Urdu
   onboarding, real AI chat, apply, phone-OTP login) on an actual Android
   phone via Expo Go — not just Expo web or an emulator. Nothing below
   this line touching the Expo app should be started until this passes.
   (Item 2 is the one deliberate exception — it's a WhatsApp-only channel
   with no Expo app involvement, so it doesn't depend on this gate.)
2. ⬜ **Activate WhatsApp employer job-posting.** Code is done and tested
   (see Current progress) — what's left is real-world activation: a Meta
   WhatsApp Business API app + credentials, a GCP project for STT, and a
   live test against Meta's sandbox number end to end.
3. ⬜ **Employer UI (in-app).** Now that WhatsApp is the first version of
   employer job-posting, revisit scope here before building — this may
   end up as a lighter dashboard (view/manage posts, see applicants
   ranked by match score, shortlist/reject) rather than a full posting
   flow, since posting itself already works over WhatsApp.
4. ⬜ **Push notifications.** Firebase Cloud Messaging: new matching job,
   employer replied, payment received. Urdu copy, sent at sensible hours.
5. ⬜ **Offline sync queue.** A real, persisted queue for actions taken with
   no network — survives an app restart, retried on reconnect. Not the same
   as the login-gated retry that already exists (`pendingProfileSync`/
   `pendingApplyJob` in `src/app/index.tsx`, retried via `useFocusEffect`
   once a session exists) — that's in-memory and only about being logged
   in, not about being offline.
6. ⬜ **Voice STT/TTS (in-app mic).** The mic button is still a stub.
   `backend/app/services/stt.py` (Google Cloud Speech-to-Text v2, Chirp,
   `ur-PK`) already exists and is proven via the WhatsApp flow above —
   wiring the in-app mic reuses it rather than building STT from scratch.
   TTS to read replies aloud for low-literacy users is still net-new.
   Fall back to typing if transcription fails or confidence is low.
7. ⬜ **Deployment + Play Store.** EAS build config, a signed APK/AAB under
   the 30MB constraint, store listing, staged rollout.
8. ⬜ **Payments/escrow — last, on purpose.** Do not start until real
   placements are happening and there's legal advice on whether Mauqa.ai
   may hold customer funds at all. Routing money through JazzCash's own
   rails and taking a fee on settlement is far simpler than operating an
   escrow account, and may be the only lawful option.

Already done, not repeated here — see Current progress above: Urdu chat
onboarding, full backend (auth, users, jobs, applications, chat), phone-OTP
login with server-side rate limiting, real AI chat, real job apply, employer
rating on job cards, WhatsApp employer job-posting backend + subscriptions.

## Things that will bite

- Urdu is right-to-left. Test every new screen with real Urdu text, not
  Lorem Ipsum.
- The user's Windows username used to contain a space, which broke Android
  builds. Paths are now `C:\Users\User`.
- Expo Go needs the phone and PC on the same Wi-Fi. If it will not connect,
  use `npx expo start --tunnel`.
- WhatsApp replies are free today because they land inside the 24-hour
  customer-service window — but Meta has announced that from **October 1,
  2026**, those same free-form replies become billable too. Exact
  per-market rates publish by Sept 1, 2026; the closest current proxy is
  Pakistan's utility-template rate, ~$0.014/message. Revisit the WhatsApp
  employer job-posting cost assumption before then.
- Celery is referenced in `docker-compose.yml` (a `worker` service) and
  pinned in `requirements.txt`, but `app/worker.py` doesn't exist — that
  compose service would fail to start if run today. There is no Celery
  Beat. Don't assume Celery works just because it's in the compose file.
