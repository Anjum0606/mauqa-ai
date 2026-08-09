import {
  ConfirmationResult,
  RecaptchaVerifier,
  User,
  onAuthStateChanged,
  signInWithPhoneNumber,
  signOut,
} from 'firebase/auth';
import { Platform } from 'react-native';

import { ApiError, sendOtpRequest } from './api';
import { auth } from './firebase';

// -------------------------------------------------------------------
// The only place that talks to Firebase Auth. login.tsx must never see
// a raw Firebase error code — every function here throws (or logs)
// with an Urdu message already resolved, the same boundary pattern as
// api.ts translating backend shapes before chatService.ts sees them.
// -------------------------------------------------------------------

const OTP_TIMEOUT_MS = 10_000;

const ERROR_MESSAGES: Record<string, string> = {
  'auth/invalid-phone-number': 'فون نمبر درست نہیں ہے۔ براہ کرم چیک کر کے دوبارہ کوشش کریں۔',
  'auth/missing-phone-number': 'براہ کرم اپنا فون نمبر درج کریں۔',
  'auth/too-many-requests': 'بہت زیادہ کوششیں ہو گئیں۔ کچھ دیر بعد دوبارہ کوشش کریں۔',
  'auth/invalid-verification-code': 'کوڈ درست نہیں ہے۔ دوبارہ کوشش کریں۔',
  'auth/code-expired': 'کوڈ کی میعاد ختم ہو گئی۔ نیا کوڈ منگوائیں۔',
  'auth/captcha-check-failed': 'تصدیق ناکام ہوئی۔ صفحہ دوبارہ کھول کر کوشش کریں۔',
  'auth/network-request-failed': 'انٹرنیٹ کنکشن میں مسئلہ ہے۔ دوبارہ کوشش کریں۔',
  'app/timeout': 'انٹرنیٹ کنکشن میں مسئلہ ہے۔ دوبارہ کوشش کریں۔',
  'app/unavailable': 'لاگ ان کی سہولت اس وقت دستیاب نہیں۔ بعد میں کوشش کریں۔',
  'app/unsupported-platform': 'یہ سہولت فی الحال صرف ویب پر دستیاب ہے۔',
};

const DEFAULT_ERROR_MESSAGE = 'کچھ غلط ہو گیا۔ دوبارہ کوشش کریں۔';

function toUrduMessage(error: unknown): string {
  const code =
    typeof error === 'object' && error !== null && 'code' in error
      ? String((error as { code: unknown }).code)
      : undefined;
  if (!code || !ERROR_MESSAGES[code]) {
    console.error('Unmapped Firebase auth error:', error);
  }
  return (code && ERROR_MESSAGES[code]) || DEFAULT_ERROR_MESSAGE;
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject({ code: 'app/timeout' }), ms);
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      }
    );
  });
}

let recaptchaVerifier: RecaptchaVerifier | null = null;

// Web only for now — native needs expo-firebase-recaptcha (no DOM for
// RecaptchaVerifier to attach to), deferred to the Android step.
function getRecaptchaVerifier(): RecaptchaVerifier {
  if (Platform.OS !== 'web') {
    throw { code: 'app/unsupported-platform' };
  }
  if (!auth) {
    throw { code: 'app/unavailable' };
  }
  if (!recaptchaVerifier) {
    recaptchaVerifier = new RecaptchaVerifier(auth, 'recaptcha-container', { size: 'invisible' });
  }
  return recaptchaVerifier;
}

// Gate before Firebase's own SMS challenge — POST /auth/send-otp is the
// only server-side defense against OTP/SMS-bombing (a Redis-backed
// per-phone-number rate limit, see backend/app/core/security.py). Only an
// explicit 429 (rate-limited) blocks the send; any other failure (offline,
// backend unreachable) fails open — same "don't strand the user over a
// network hiccup" philosophy login.tsx already applies to the backend
// session exchange after OTP confirms.
async function enforceServerRateLimit(phoneNumber: string): Promise<void> {
  try {
    await sendOtpRequest(phoneNumber);
  } catch (error) {
    if (error instanceof ApiError && error.status === 429) {
      const detail = error.detail as { message_urdu?: string } | undefined;
      throw new Error(detail?.message_urdu || ERROR_MESSAGES['auth/too-many-requests']);
    }
    console.error('OTP rate-limit check failed (continuing):', error);
  }
}

export async function sendOtp(phoneNumber: string): Promise<ConfirmationResult> {
  if (!auth) {
    throw new Error(ERROR_MESSAGES['app/unavailable']);
  }
  await enforceServerRateLimit(phoneNumber);
  try {
    const verifier = getRecaptchaVerifier();
    return await withTimeout(signInWithPhoneNumber(auth, phoneNumber, verifier), OTP_TIMEOUT_MS);
  } catch (error) {
    throw new Error(toUrduMessage(error));
  }
}

export async function confirmOtp(confirmation: ConfirmationResult, code: string): Promise<User> {
  try {
    const result = await withTimeout(confirmation.confirm(code), OTP_TIMEOUT_MS);
    return result.user;
  } catch (error) {
    throw new Error(toUrduMessage(error));
  }
}

export async function signOutUser(): Promise<void> {
  if (!auth) return;
  try {
    await signOut(auth);
  } catch (error) {
    console.error('Sign out failed:', error);
  }
}

// Fires from local cached state first — never blocked on a network
// round-trip, which is what keeps app boot safe when Firebase is
// unreachable. If auth failed to init, reports signed-out once and
// hands back a no-op unsubscribe so callers don't need a null check.
export function subscribeToAuthState(callback: (user: User | null) => void): () => void {
  if (!auth) {
    callback(null);
    return () => {};
  }
  return onAuthStateChanged(auth, callback);
}
