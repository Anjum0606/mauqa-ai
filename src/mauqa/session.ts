import * as secureStorage from './secureStorage';

// -------------------------------------------------------------------
// Storage for the backend's app-level session (JWT + the user's own
// id, needed for calls like PATCH /users/{id}) — separate from
// Firebase's own session, which firebase/auth persists itself. A
// bearer token shouldn't sit in plain storage, hence SecureStore
// rather than AsyncStorage.
//
// Every call is wrapped: a device without secure storage available
// (rare, but possible on some web contexts) must not crash the app —
// it just means the session doesn't survive a reload, same fallback
// shape as firebase.ts's "shouldn't crash the whole bundle" pattern.
// -------------------------------------------------------------------

export type Session = {
  accessToken: string;
  userId: string;
};

const SESSION_KEY = 'mauqa_session';

// In-memory fallback so a SecureStore failure only costs persistence
// across restarts, not the current session.
let memorySession: Session | null = null;

export async function saveSession(session: Session): Promise<void> {
  memorySession = session;
  try {
    await secureStorage.setItemAsync(SESSION_KEY, JSON.stringify(session));
  } catch (error) {
    console.error('Failed to persist session:', error);
  }
}

export async function getSession(): Promise<Session | null> {
  if (memorySession) return memorySession;
  try {
    const raw = await secureStorage.getItemAsync(SESSION_KEY);
    memorySession = raw ? (JSON.parse(raw) as Session) : null;
    return memorySession;
  } catch (error) {
    console.error('Failed to read session:', error);
    return null;
  }
}

export async function clearSession(): Promise<void> {
  memorySession = null;
  try {
    await secureStorage.deleteItemAsync(SESSION_KEY);
  } catch (error) {
    console.error('Failed to clear session:', error);
  }
}
