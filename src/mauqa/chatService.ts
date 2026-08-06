import * as api from './api';
import * as assistant from './assistant';
import { AssistantReply, Job, Message, Profile, Step } from './types';

// -------------------------------------------------------------------
// The single entry point the chat screen talks to. Tries the backend
// first and falls back to the on-device assistant.ts on any failure —
// timeout, dropped connection, malformed response.
//
// No health ping: Pakistani mobile networks drop and recover inside
// seconds, so we don't want to declare "offline" for the rest of the
// session on one bad request. Instead, a failed call starts a 30s
// cooldown during which we skip the network and go straight to the
// local assistant (no point retrying a connection that just failed).
// Once the cooldown passes, the next call tries the network again.
// -------------------------------------------------------------------

const COOLDOWN_MS = 30_000;

let retryAt = 0; // Date.now() timestamp; 0 means "try the network now"
let sessionId: string | null = null;

function shouldTryNetwork(): boolean {
  return Date.now() >= retryAt;
}

function markOffline() {
  retryAt = Date.now() + COOLDOWN_MS;
}

function markOnline() {
  retryAt = 0;
}

// The backend is stateless per request (see docs/API.md) — session_id
// is only used for logging, not for reconstructing the conversation.
// So a call that hasn't gone through a successful greeting yet can
// still talk to the backend with a locally-made id.
function ensureSessionId(): string {
  if (!sessionId) {
    sessionId = `s${Date.now()}`;
  }
  return sessionId;
}

export function isOnline(): boolean {
  return shouldTryNetwork();
}

export async function greeting(): Promise<AssistantReply> {
  if (shouldTryNetwork()) {
    try {
      const result = await api.fetchGreeting();
      sessionId = result.sessionId;
      markOnline();
      return result.reply;
    } catch {
      markOffline();
    }
  }

  sessionId = null;
  return assistant.greeting();
}

export async function respond(step: Step, input: string, profile: Profile): Promise<AssistantReply> {
  if (shouldTryNetwork()) {
    try {
      const result = await api.sendMessage(ensureSessionId(), step, input, profile);
      sessionId = result.sessionId;
      markOnline();
      return result.reply;
    } catch {
      markOffline();
    }
  }

  return assistant.respond(step, input, profile);
}

// Applications aren't wired to the backend yet — that happens in M3,
// once login exists and an application can be tied to a real user.
// Re-exported here so the screen has one import source for chat logic.
export function applied(job: Job, profile: Profile): Message[] {
  return assistant.applied(job, profile);
}

// ---------------------------------------------------------------------
// Chat mode — index.tsx switches here once the onboarding wizard's
// profile is confirmed. Same network-first-with-cooldown pattern as
// greeting()/respond() above, sharing the same retryAt/markOnline/
// markOffline state (a failure is a failure, regardless of which
// endpoint hit it).
// ---------------------------------------------------------------------

export type ChatTurn = {
  messages: Message[];
  quickReplies: string[];
};

let chatSessionId: string | null = null;

async function ensureChatSession(): Promise<string> {
  if (!chatSessionId) {
    chatSessionId = await api.createChatSession();
  }
  return chatSessionId;
}

export async function sendChatMessage(text: string, profile: Profile): Promise<ChatTurn> {
  if (shouldTryNetwork()) {
    try {
      const sid = await ensureChatSession();
      const result = await api.sendChatMessage(sid, text);
      markOnline();
      return result;
    } catch {
      markOffline();
      // Don't keep retrying with a session id that may be stale or was
      // never actually created (e.g. the user isn't logged in at all).
      chatSessionId = null;
    }
  }

  // Offline, backend down, or not logged in — assistant.ts's 'browsing'
  // step already does something reasonable with free text (more local
  // sample-job matches), reused here rather than writing new fallback
  // dialogue for a mode assistant.ts doesn't otherwise know about.
  const fallback = assistant.respond('browsing', text, profile);
  return { messages: fallback.messages, quickReplies: fallback.quickReplies };
}
