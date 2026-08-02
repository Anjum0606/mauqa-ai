# API contract

Base URL in development: `http://<your-PC-LAN-IP>:8000`
Interactive docs while the server runs: `http://localhost:8000/docs`

All request and response bodies are JSON. All Urdu strings are UTF-8.

---

## GET /health

Returns `{ "status": "ok", "service": "mauqa-api" }`. Use this from the phone
to decide whether to run online or fall back to the on-device assistant.

---

## GET /api/v1/chat/greeting

Starts a conversation. Returns a new `session_id`, the opening messages, and
`next_step: "name"`.

## POST /api/v1/chat/message

Advances the conversation by exactly one step.

Request:
```json
{
  "session_id": "uuid",
  "step": "name",
  "message": "اکرم",
  "profile": { "name": "", "work": "", "experience": "", "area": "", "salary": "" }
}
```

Response:
```json
{
  "session_id": "uuid",
  "messages": [ { "kind": "text", "sender": "ai", "text": "..." } ],
  "quick_replies": ["ڈرائیونگ", "مزدوری"],
  "next_step": "work",
  "profile": { "name": "اکرم", "...": "" }
}
```

`kind` is one of `text`, `profile`, or `job`. The app renders each differently.
Steps run in order: `name → work → experience → area → salary → confirm → browsing`.

The client holds the profile and the step. The server stays stateless apart
from logging messages, which keeps offline fallback simple.

---

## GET /api/v1/jobs

Optional `?category=driver`. Returns `{ count, results }`.

## GET /api/v1/jobs/{job_id}

Single job, or 404.

## GET /api/v1/jobs/recommended/for-profile?work=ڈرائیونگ&limit=3

Ranked matches with `ai_match_score` on each result.

---

## POST /api/v1/applications

Request:
```json
{
  "job_id": "j1",
  "worker_name": "اکرم",
  "worker_phone": "03001234567",
  "profile": { "work": "ڈرائیونگ" }
}
```

Returns 201 with `{ id, job_id, ai_match_score, status }`, or 404 if the job
does not exist.

## GET /api/v1/applications

Optional `?worker_phone=`. Newest first, joined with the job title and area.

---

## Not built yet

Auth (`/auth/send-otp`, `/auth/verify-otp`), users, payments and escrow,
notifications. Add them in the order set out in BUILD_PLAN.md.

## Rules for adding an endpoint

- Version everything under `/api/v1/`
- Pydantic models for both request and response, never a bare dict
- Return the right status code: 201 on create, 404 on missing, 422 on bad input
- Never return a raw stack trace to the app
