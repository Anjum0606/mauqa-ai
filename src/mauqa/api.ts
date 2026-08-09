import Constants from 'expo-constants';
import { Platform } from 'react-native';

import { getSession } from './session';
import { Job, Message } from './types';

// -------------------------------------------------------------------
// Talks to the FastAPI backend. Every function here throws on anything
// unexpected — timeout, dropped connection, a bad status code, or a
// response that doesn't match the contract. It never returns a partial
// or guessed result; chatService.ts decides what to do with the
// failure (fall back to assistant.ts).
// -------------------------------------------------------------------

// Web talks to the backend over localhost. A device (Expo Go) can't reach
// "localhost" — that resolves to the phone itself — so derive the dev
// machine's LAN IP from the same host Expo Go already used to load the
// bundle, instead of hand-editing it into .env per network.
function resolveApiBaseUrl(): string {
  if (Platform.OS === 'web') return 'http://localhost:8000';
  const lanHost = Constants.expoConfig?.hostUri?.split(':')[0];
  if (lanHost) return `http://${lanHost}:8000`;
  return process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
}

const API_BASE_URL = resolveApiBaseUrl();
const TIMEOUT_MS = 4000;

let counter = 0;
// Prefixed 'a' (api) so ids never collide with assistant.ts's 'm' ids —
// a fallback can happen mid-conversation, mixing messages from both.
const id = () => `a${Date.now()}_${counter++}`;

// Carries the HTTP status and parsed error body so a caller can react
// differently to specific failures (e.g. auth.ts distinguishing a 429
// rate-limit response from a generic network/server failure) without
// every other caller needing to change — `.message` stays the same
// string `Error` always had here.
export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function fetchWithTimeout(
  path: string,
  options: RequestInit,
  { auth = false }: { auth?: boolean } = {}
): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);

  const headers = new Headers(options.headers);
  if (auth) {
    const session = await getSession();
    if (session) headers.set('Authorization', `Bearer ${session.accessToken}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers, signal: controller.signal });
  } catch {
    throw new Error(`Network request failed: ${path}`);
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    // FastAPI's default error shape is {"detail": {...}} — unwrap it so
    // ApiError.detail is directly the {error, message_urdu, ...} payload
    // callers actually want, not the outer envelope.
    let detail: unknown;
    try {
      const body: unknown = await response.json();
      detail = body && typeof body === 'object' && 'detail' in body ? (body as { detail: unknown }).detail : body;
    } catch {
      detail = undefined;
    }
    throw new ApiError(`API returned ${response.status}: ${path}`, response.status, detail);
  }

  return response.json();
}

// ---------------------------------------------------------------------
// Auth — exchanges a Firebase ID token (from auth.ts, after the phone-OTP
// challenge completes) for the backend's own session JWT. Everything
// else in this file that needs a login calls fetchWithTimeout with
// `{ auth: true }`, which attaches this token from session.ts.
// ---------------------------------------------------------------------

// Gate before auth.ts triggers Firebase's own SMS challenge — the only
// server-side defense against OTP/SMS-bombing (Redis-backed rate limit,
// see backend/app/core/security.py's enforce_otp_rate_limit). Throws
// ApiError with status 429 and a ready-to-show Urdu message in
// `detail.message_urdu` once a phone number exceeds the hourly limit.
export async function sendOtpRequest(phoneNumber: string): Promise<void> {
  await fetchWithTimeout('/api/v1/auth/send-otp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ phone_number: phoneNumber }),
  });
}

type RawVerifyOtpResponse = {
  access_token: string;
  user: { id: string };
};

export async function verifyOtp(idToken: string): Promise<{ accessToken: string; userId: string }> {
  const raw = (await fetchWithTimeout('/api/v1/auth/verify-otp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id_token: idToken }),
  })) as RawVerifyOtpResponse;
  return { accessToken: raw.access_token, userId: raw.user.id };
}

// ---------------------------------------------------------------------
// Users — PATCH /users/{id}. `patch` is intentionally untyped
// (Record<string, unknown>): profileSync.ts owns the mapping from the
// wizard's Profile shape to the backend's structured User fields, this
// is just the transport.
// ---------------------------------------------------------------------

export async function updateProfile(userId: string, patch: Record<string, unknown>): Promise<void> {
  await fetchWithTimeout(
    `/api/v1/users/${userId}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    },
    { auth: true }
  );
}

// ---------------------------------------------------------------------
// Chat — the real AI conversation, entered once onboarding is confirmed.
// Auth required (chatService.ts's sendChatMessage falls back to the
// local assistant when there's no session, same as any other network
// failure).
// ---------------------------------------------------------------------

type RawJobCard = {
  job_id: string;
  title_urdu: string;
  salary_label_urdu: string;
  location_city: string;
  match_score: number;
  match_reason: string;
  // Decimal on the backend — Pydantic may render it as a JSON number or
  // string depending on serialization mode, so accept either.
  employer_rating: number | string;
  employer_review_count: number;
};

type RawChatSendResponse = {
  reply: string;
  job_cards: RawJobCard[];
  quick_replies: string[];
  tokens_used: number;
};

function toJobCardMessage(card: RawJobCard): Message {
  return {
    id: id(),
    kind: 'job',
    sender: 'ai',
    job: {
      id: card.job_id,
      titleUrdu: card.title_urdu,
      city: card.location_city,
      salaryLabel: card.salary_label_urdu,
      matchScore: card.match_score,
      matchReason: card.match_reason,
      employerRating: Number(card.employer_rating),
      employerReviewCount: card.employer_review_count,
      source: 'backend',
    },
  };
}

export async function createChatSession(): Promise<string> {
  const raw = (await fetchWithTimeout(
    '/api/v1/chat/sessions',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) },
    { auth: true }
  )) as { id: string };
  return raw.id;
}

export async function sendChatMessage(
  sessionId: string,
  text: string
): Promise<{ messages: Message[]; quickReplies: string[] }> {
  const raw = (await fetchWithTimeout(
    `/api/v1/chat/sessions/${sessionId}/messages`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content_text: text }),
    },
    { auth: true }
  )) as RawChatSendResponse;

  const messages: Message[] = [];
  if (raw.reply) messages.push({ id: id(), kind: 'text', sender: 'ai', text: raw.reply });
  messages.push(...raw.job_cards.map(toJobCardMessage));

  return { messages, quickReplies: raw.quick_replies };
}

// ---------------------------------------------------------------------
// Applications — POST /applications. Idempotent on the backend (safe to
// retry), so no special handling here for "already applied".
// ---------------------------------------------------------------------

type RawApplicationResponse = {
  ai_match_score: number | string | null;
  ai_match_reason: string | null;
};

export async function applyToJob(
  jobId: string
): Promise<{ score: number | null; reason: string | null }> {
  const raw = (await fetchWithTimeout(
    '/api/v1/applications',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: jobId }),
    },
    { auth: true }
  )) as RawApplicationResponse;

  return {
    score: raw.ai_match_score !== null ? Number(raw.ai_match_score) : null,
    reason: raw.ai_match_reason,
  };
}
