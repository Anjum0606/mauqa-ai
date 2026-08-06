import { getSession } from './session';
import { AssistantReply, Job, Message, Profile, Step } from './types';

// -------------------------------------------------------------------
// Talks to the FastAPI backend. Every function here throws on anything
// unexpected — timeout, dropped connection, a bad status code, or a
// response that doesn't match the contract. It never returns a partial
// or guessed result; chatService.ts decides what to do with the
// failure (fall back to assistant.ts).
//
// NOTE: fetchGreeting/sendMessage below call a step-wizard contract
// (docs/API.md) the backend never implemented — the real backend is a
// free-form AI chat instead. They're superseded by the chat session
// functions further down, wired up in a later step.
// -------------------------------------------------------------------

const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
const TIMEOUT_MS = 4000;

let counter = 0;
// Prefixed 'a' (api) so ids never collide with assistant.ts's 'm' ids —
// a fallback can happen mid-conversation, mixing messages from both.
const id = () => `a${Date.now()}_${counter++}`;

const STEPS: Step[] = ['name', 'work', 'experience', 'city', 'area', 'salary', 'confirm', 'browsing'];

function asStep(value: string): Step {
  if (!STEPS.includes(value as Step)) {
    throw new Error(`Unknown step from API: ${value}`);
  }
  return value as Step;
}

const SALARY_TYPES: Job['salaryType'][] = ['monthly', 'daily', 'per_task'];

function asSalaryType(value: unknown): Job['salaryType'] {
  if (typeof value !== 'string' || !SALARY_TYPES.includes(value as Job['salaryType'])) {
    throw new Error(`Unknown salary type from API: ${value}`);
  }
  return value as Job['salaryType'];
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
    throw new Error(`API returned ${response.status}: ${path}`);
  }

  return response.json();
}

function toProfile(raw: Record<string, string>): Profile {
  return {
    name: raw.name ?? '',
    work: raw.work ?? '',
    experience: raw.experience ?? '',
    city: raw.city ?? '',
    area: raw.area ?? '',
    salary: raw.salary ?? '',
  };
}

function toJob(raw: Record<string, unknown>): Job {
  const salaryMin = Number(raw.salary_min);
  const salaryMax = Number(raw.salary_max);
  const salaryType = asSalaryType(raw.salary_type);
  const unit =
    salaryType === 'monthly' ? 'ماہانہ' : salaryType === 'daily' ? 'یومیہ' : salaryType === 'hourly' ? 'فی گھنٹہ' : 'فی کام';
  return {
    id: String(raw.id),
    titleUrdu: String(raw.title_urdu),
    titleEnglish: String(raw.title_english),
    category: String(raw.category),
    area: String(raw.area),
    city: String(raw.city),
    salaryLabel: `${salaryMin.toLocaleString('en-PK')}–${salaryMax.toLocaleString('en-PK')} روپے · ${unit}`,
    salaryMin,
    salaryMax,
    salaryType,
    employerRating: Number(raw.employer_rating),
    distanceKm: Number(raw.distance_km),
    source: 'backend',
  };
}

type RawMessage = {
  kind: string;
  sender?: string;
  text?: string;
  profile?: Record<string, string>;
  job?: Record<string, unknown>;
};

function toMessage(raw: RawMessage): Message {
  if (raw.kind === 'text') {
    const sender = raw.sender === 'user' ? 'user' : raw.sender === 'ai' ? 'ai' : null;
    if (!sender || typeof raw.text !== 'string') {
      throw new Error('Malformed text message from API');
    }
    return { id: id(), kind: 'text', sender, text: raw.text };
  }

  if (raw.kind === 'profile') {
    if (!raw.profile) {
      throw new Error('Malformed profile message from API');
    }
    return { id: id(), kind: 'profile', sender: 'ai', profile: toProfile(raw.profile) };
  }

  if (raw.kind === 'job') {
    if (!raw.job) {
      throw new Error('Malformed job message from API');
    }
    return { id: id(), kind: 'job', sender: 'ai', job: toJob(raw.job) };
  }

  throw new Error(`Unknown message kind from API: ${raw.kind}`);
}

type RawChatResponse = {
  session_id: string;
  messages: RawMessage[];
  quick_replies: string[];
  next_step: string;
  profile: Record<string, string>;
};

function toReply(raw: RawChatResponse): { sessionId: string; reply: AssistantReply } {
  return {
    sessionId: raw.session_id,
    reply: {
      messages: raw.messages.map(toMessage),
      quickReplies: raw.quick_replies,
      nextStep: asStep(raw.next_step),
      profile: toProfile(raw.profile),
    },
  };
}

export async function fetchGreeting(): Promise<{ sessionId: string; reply: AssistantReply }> {
  const raw = (await fetchWithTimeout('/api/v1/chat/greeting', { method: 'GET' })) as RawChatResponse;
  return toReply(raw);
}

export async function sendMessage(
  sessionId: string,
  step: Step,
  message: string,
  profile: Profile
): Promise<{ sessionId: string; reply: AssistantReply }> {
  const raw = (await fetchWithTimeout('/api/v1/chat/message', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, step, message, profile }),
  })) as RawChatResponse;
  return toReply(raw);
}

// ---------------------------------------------------------------------
// Auth — exchanges a Firebase ID token (from auth.ts, after the phone-OTP
// challenge completes) for the backend's own session JWT. Everything
// else in this file that needs a login calls fetchWithTimeout with
// `{ auth: true }`, which attaches this token from session.ts.
// ---------------------------------------------------------------------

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
// Chat — the real AI conversation, superseding fetchGreeting/sendMessage
// above. Auth required (chatService.ts's sendChatMessage falls back to
// the local assistant when there's no session, same as any other
// network failure).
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
