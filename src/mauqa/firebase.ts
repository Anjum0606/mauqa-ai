import { FirebaseApp, getApps, initializeApp } from 'firebase/app';
import { Auth, getAuth } from 'firebase/auth';

// -------------------------------------------------------------------
// Firebase init only — no auth flow logic here (that's auth.ts).
//
// initializeApp() is local and synchronous: it builds a config object,
// it does not touch the network. That's what lets the rest of the app
// boot normally even when Firebase itself is unreachable — only the
// actual sign-in calls in auth.ts depend on the network.
// -------------------------------------------------------------------

const config = {
  apiKey: process.env.EXPO_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.EXPO_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.EXPO_PUBLIC_FIREBASE_PROJECT_ID,
  appId: process.env.EXPO_PUBLIC_FIREBASE_APP_ID,
  messagingSenderId: process.env.EXPO_PUBLIC_FIREBASE_MESSAGING_SENDER_ID,
};

let app: FirebaseApp | null = null;
let auth: Auth | null = null;

try {
  app = getApps().length > 0 ? getApps()[0] : initializeApp(config);
  auth = getAuth(app);
} catch (error) {
  // A bad or missing .env shouldn't crash the whole bundle — login just
  // won't work, and auth.ts / login.tsx are responsible for handling
  // a null auth instance with a clear Urdu error.
  console.error('Firebase init failed:', error);
}

export { auth };
