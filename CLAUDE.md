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
- Python 3.12, FastAPI, SQLite now, PostgreSQL later via `schema.sql`
- Redis, Celery, MongoDB and Docker are in the long-term plan. Do not add
  them until there is a problem they solve.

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

- Urdu chat onboarding: five questions, profile card, job matching, apply
- Job scoring: category 55, distance up to 25, salary type, employer rating
- Backend: chat, jobs, applications endpoints on SQLite, tested end to end
- Full PostgreSQL schema written but not yet in use
- M2: the chat screen calls the backend (`src/mauqa/api.ts`) for greeting and
  message steps, and falls back to the on-device assistant
  (`src/mauqa/assistant.ts`) through `src/mauqa/chatService.ts` on any network
  failure or timeout. A failed call starts a 30s cooldown before the network
  is tried again, so a brief signal drop doesn't strand the session offline.
  The header badge reflects real online/offline state.

## What does not exist

Phone OTP login, real voice input (the mic button is a stub), the employer
side, GPT-powered answers, payments, push notifications. Job applications are
still local-only (not sent to the backend) — that gets wired in M3, once
login exists and an application can be tied to a real user.

See `docs/BUILD_PLAN.md` for the order these get built in. Follow that order.
Payments come last on purpose — escrow is the riskiest piece and may be a
regulated activity in Pakistan.

## Things that will bite

- Urdu is right-to-left. Test every new screen with real Urdu text, not
  Lorem Ipsum.
- The user's Windows username used to contain a space, which broke Android
  builds. Paths are now `C:\Users\User`.
- Expo Go needs the phone and PC on the same Wi-Fi. If it will not connect,
  use `npx expo start --tunnel`.
