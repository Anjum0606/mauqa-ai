# Mauqa.ai — start here

Everything in one place: the app, the backend, the branding, the animation and
the ad. Extract this zip **into** `C:\Projects\mauqa-ai` and let it overwrite.

## Three commands

```powershell
cd C:\Projects\mauqa-ai
powershell -ExecutionPolicy Bypass -File .\setup.ps1
npx expo start
```

Then install **Expo Go** on your Android phone, put the phone on the same Wi-Fi
as the PC, and scan the QR code. You should see the teal Mauqa.ai header and the
assistant greeting you in Urdu.

If it will not connect: `Ctrl+C`, then `npx expo start --tunnel`.
If it complains about a missing module: `npx expo install --fix`, then start again.

`setup.ps1` merges the Mauqa values into your `app.json` without touching your
plugins, removes two leftover template files, blocks secrets in `.gitignore`,
and checks that every required file arrived. It backs `app.json` up first.

## What is where

```
src\app\index.tsx        the Mauqa chat screen — this is the app
src\app\_layout.tsx      router layout
src\mauqa\               theme, types, sample jobs, the assistant, components
assets\                  app icon, adaptive icon, splash, favicon
backend\                 FastAPI server, SQLite, PostgreSQL schema
brand\                   logo files, rationale, animation, the 30s ad
docs\                    build plan, API contract, brand rules, ad script
CLAUDE.md                project context — Claude Code reads this every session
```

## Working with Claude Code

```powershell
cd C:\Projects\mauqa-ai
claude
```

First message:

```
Read CLAUDE.md and docs/BUILD_PLAN.md. We are on M1 — the app should already
run. Confirm what exists, then give me one step at a time.
```

## The branding, in short

- **Logo:** `brand\mark-a-flat.svg` for everything. `mark-b-depth.svg` for the
  splash and website. `mark-c-mono.svg` for one-colour print.
- **What it means:** `docs\LOGO-RATIONALE.md` plus `brand\logo-anatomy.png`
- **Rules:** `docs\BRAND.md` — colours, Urdu type, touch targets
- **Animation:** `brand\animation\` — SVG for web, MP4 and GIF for social
- **The ad:** `brand\ad\` — 30 seconds, three aspect ratios, Urdu subtitles,
  script in `docs\AD-SCRIPT.md`

## Two things that surprise people

1. **Expo Go always shows the Expo logo, not yours.** To see your real icon you
   need `npx expo prebuild` then `npx expo run:android`.
2. **The mic button is a stub.** Real voice input is milestone M6 and needs a
   speech-to-text service. Everything else in the chat works today.

## The backend, when you want it

```powershell
cd C:\Projects\mauqa-ai\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000/docs` to try every endpoint from the browser. The
app does not call it yet — that is milestone M2.
