import { AssistantReply, Job, Message, Profile, Step } from './types';

// -------------------------------------------------------------------
// Talks to the FastAPI backend (see docs/API.md). Every function here
// throws on anything unexpected — timeout, dropped connection, a bad
// status code, or a response that doesn't match the contract. It never
// returns a partial or guessed result; chatService.ts decides what to
// do with the failure (fall back to assistant.ts).
// -------------------------------------------------------------------

const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
const TIMEOUT_MS = 4000;

let counter = 0;
// Prefixed 'a' (api) so ids never collide with assistant.ts's 'm' ids —
// a fallback can happen mid-conversation, mixing messages from both.
const id = () => `a${Date.now()}_${counter++}`;

const STEPS: Step[] = ['name', 'work', 'experience', 'area', 'salary', 'confirm', 'browsing'];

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

async function fetchWithTimeout(path: string, options: RequestInit): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, signal: controller.signal });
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
    area: raw.area ?? '',
    salary: raw.salary ?? '',
  };
}

function toJob(raw: Record<string, unknown>): Job {
  return {
    id: String(raw.id),
    titleUrdu: String(raw.title_urdu),
    titleEnglish: String(raw.title_english),
    category: String(raw.category),
    area: String(raw.area),
    city: String(raw.city),
    salaryMin: Number(raw.salary_min),
    salaryMax: Number(raw.salary_max),
    salaryType: asSalaryType(raw.salary_type),
    employerRating: Number(raw.employer_rating),
    distanceKm: Number(raw.distance_km),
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
