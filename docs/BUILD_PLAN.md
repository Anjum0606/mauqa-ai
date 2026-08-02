# Build plan

Each milestone is small enough to finish in one or two sessions and ends with
something you can see working on your phone. Do them in order. Do not start
the next one until the "done when" line is true.

---

## M1 — App runs on a phone ✅ built, needs verifying

Chat screen, Urdu onboarding, profile card, job matching, apply button.

**Done when:** the teal Mauqa.ai header appears in Expo Go, you can answer all
five questions, and tapping Apply shows a match score.

---

## M2 — App talks to the backend

Replace the on-device assistant with API calls, keeping the local version as
the offline fallback.

- Create `src/services/api.ts` with the base URL and a timeout of 8 seconds
- Create `src/services/chat.ts` calling `POST /api/v1/chat/message`
- On network failure, fall back to the local assistant and show an offline chip
- Base URL is the PC's LAN IP, for example `http://192.168.1.5:8000`

**Done when:** you stop the backend, the app still works offline, you start it
again and messages come from the server. Check the terminal to confirm.

---

## M3 — Phone OTP login

Firebase Auth, phone number only. No email, no password.

- Firebase project, Android app registered, SHA-1 added
- Login screen: phone input, OTP input, resend timer
- Persist the session with AsyncStorage
- Rate-limit OTP requests on the backend

**Done when:** you log in with your own number, close the app, reopen it, and
you are still logged in.

---

## M4 — Real profiles and jobs in the database

Save the profile the chat produces against the logged-in user, and load jobs
from the backend rather than the sample array.

**Done when:** two different phone numbers see their own profile and their own
application history.

---

## M5 — Employer side

Post a job in three short steps, then see applicants ranked by match score.

- Post job screen, Urdu labels, one question per screen
- Applicants list sorted by `ai_match_score`
- Shortlist and reject buttons

**Done when:** you post a job from one phone and see yourself as an applicant
on another.

---

## M6 — Voice input

The mic button becomes real: record, send audio, transcribe, feed the text
into the same conversation.

- Expo AV for recording, permission flow in Urdu
- Google Cloud speech-to-text, Urdu model, on the backend not the phone
- Fall back to typing if transcription fails or confidence is low

**Done when:** you speak "میں ڈرائیور ہوں" and the profile fills in correctly.

---

## M7 — Free-form AI answers

Questions outside the five-step flow go to a language model. The scripted
onboarding stays scripted — it is cheaper, faster and more predictable.

- Backend service with a system prompt written for Pakistani job context
- Last 20 messages as context, streamed response
- Hard token cap per user per day so a bug cannot empty the account

**Done when:** a user asks "کیا مجھے لائسنس چاہیے؟" and gets a useful answer.

---

## M8 — Notifications

Firebase Cloud Messaging: new matching job, employer replied, payment received.
Urdu copy, sent at sensible hours.

---

## M9 — Payments and escrow — LAST

Do not start this until real placements are happening and you have legal advice
on whether Mauqa.ai may hold customer funds at all. Routing money through
JazzCash's own rails and taking a fee on settlement is far simpler than
operating an escrow account, and may be the only lawful option.

---

## Rules

- Never skip ahead to a later milestone because it seems more exciting.
- When a milestone is done, update the "what exists" section of `CLAUDE.md`.
- Commit after every milestone with a plain message describing what changed.
