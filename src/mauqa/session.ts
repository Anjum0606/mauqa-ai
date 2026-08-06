import * as SecureStore from 'expo-secure-store';

// -------------------------------------------------------------------
// Storage for the backend's app-level JWT (see api.ts's verifyOtp) —
// separate from Firebase's own session, which firebase/auth persists
// itself. This is a bearer token, so it goes in encrypted storage, not
// plain AsyncStorage.
//
// Every call is wrapped: a device without secure storage available
// (rare, but possible on some web contexts) must not crash the app —
// it just means the session doesn't survive a reload, same fallback
// shape as firebase.ts's "shouldn't crash the whole bundle" pattern.
// -------------------------------------------------------------------

const TOKEN_KEY = 'mauqa_access_token';

// In-memory fallback so a SecureStore failure only costs persistence
// across restarts, not the current session.
let memoryToken: string | null = null;

export async function saveToken(token: string): Promise<void> {
  memoryToken = token;
  try {
    await SecureStore.setItemAsync(TOKEN_KEY, token);
  } catch (error) {
    console.error('Failed to persist access token:', error);
  }
}

export async function getToken(): Promise<string | null> {
  if (memoryToken) return memoryToken;
  try {
    const stored = await SecureStore.getItemAsync(TOKEN_KEY);
    memoryToken = stored;
    return stored;
  } catch (error) {
    console.error('Failed to read access token:', error);
    return null;
  }
}

export async function clearToken(): Promise<void> {
  memoryToken = null;
  try {
    await SecureStore.deleteItemAsync(TOKEN_KEY);
  } catch (error) {
    console.error('Failed to clear access token:', error);
  }
}
