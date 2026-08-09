import * as api from './api';
import * as assistant from './assistant';
import { AssistantReply, Job, Message, Profile, Step } from './types';

// -------------------------------------------------------------------
// The single entry point the chat screen talks to. Onboarding
// (greeting/respond below) runs entirely on-device via assistant.ts —
// no network attempt — so it works the same regardless of connection
// quality. Only sendChatMessage() (the real AI chat, entered once
// onboarding is confirmed) talks to the backend, tried first with a
// fallback to the local assistant on failure.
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

function shouldTryNetwork(): boolean {
  return Date.now() >= retryAt;
}

function markOffline() {
  retryAt = Date.now() + COOLDOWN_MS;
}

function markOnline() {
  retryAt = 0;
}

export function isOnline(): boolean {
  return shouldTryNetwork();
}

export async function greeting(): Promise<AssistantReply> {
  return assistant.greeting();
}

export async function respond(step: Step, input: string, profile: Profile): Promise<AssistantReply> {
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
// profile is confirmed. Unlike greeting()/respond() above, this is the
// only function in this file that touches the network: real backend
// session state (see app/routes/chat.py — sessions and their messages
// are persisted, not stateless), tried first with a fallback to the
// local assistant on failure, gated by the same retryAt/markOnline/
// markOffline cooldown.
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
