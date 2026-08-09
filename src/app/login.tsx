import React, { useEffect, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { ConfirmationResult } from 'firebase/auth';

import { verifyOtp } from '../mauqa/api';
import { confirmOtp, sendOtp } from '../mauqa/auth';
import { saveSession } from '../mauqa/session';
import { colors, radius, spacing, TOUCH } from '../mauqa/theme';

// -------------------------------------------------------------------
// Reached two ways — both skippable, never forced: when a signed-out
// user taps اپلائی کریں on a job, or when the onboarding wizard
// finishes and wants to save the profile it just built. "Skip" always
// goes back to the chat exactly as they left it (router.back(), not a
// redirect); the caller is responsible for retrying whatever needed
// the login once (if ever) the user does sign in.
// -------------------------------------------------------------------

const COUNTRY_CODE = '+92';
const RESEND_SECONDS = 30;

// Reached both by tapping "skip" and after a successful OTP confirm.
// There's no guaranteed prior screen in history (e.g. a deep link straight
// into /login), so router.back() alone can fail with GO_BACK unhandled.
function goBackOrHome(router: ReturnType<typeof useRouter>) {
  if (router.canGoBack()) {
    router.back();
  } else {
    router.replace('/');
  }
}

type Step = 'phone' | 'otp';

const REASON_TEXT: Record<string, string> = {
  apply: 'درخواست بھیجنے کے لیے اپنا نمبر تصدیق کریں',
  profile: 'اپنا پروفائل محفوظ کرنے اور اصل نوکریاں تلاش کرنے کے لیے اپنا نمبر تصدیق کریں',
};

export default function LoginScreen() {
  const router = useRouter();
  const { reason } = useLocalSearchParams<{ reason?: string }>();
  const reasonText = REASON_TEXT[reason ?? 'apply'] ?? REASON_TEXT.apply;

  const [step, setStep] = useState<Step>('phone');
  const [phone, setPhone] = useState('');
  const [otp, setOtp] = useState('');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [confirmation, setConfirmation] = useState<ConfirmationResult | null>(null);
  const [resendIn, setResendIn] = useState(0);

  useEffect(() => {
    if (resendIn <= 0) return;
    const timer = setTimeout(() => setResendIn((seconds) => seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [resendIn]);

  const digits = phone.replace(/[^0-9]/g, '');

  async function handleSendOtp() {
    if (digits.length !== 10) {
      setError('براہ کرم درست ۱۰ ہندسوں کا موبائل نمبر درج کریں۔');
      return;
    }
    setError('');
    setSending(true);
    try {
      const result = await sendOtp(`${COUNTRY_CODE}${digits}`);
      setConfirmation(result);
      setStep('otp');
      setResendIn(RESEND_SECONDS);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  async function handleConfirmOtp() {
    if (!confirmation) return;
    if (otp.length !== 6) {
      setError('براہ کرم ۶ ہندسوں کا کوڈ درج کریں۔');
      return;
    }
    setError('');
    setSending(true);
    try {
      const user = await confirmOtp(confirmation, otp);
      try {
        const idToken = await user.getIdToken();
        const { accessToken, userId } = await verifyOtp(idToken);
        await saveSession({ accessToken, userId });
      } catch (backendError) {
        // Firebase login succeeded even if our backend didn't answer —
        // don't strand the user on this screen over a network hiccup.
        // Anything that needs a session later (save profile, apply)
        // will just prompt login again at that point.
        console.error('Backend session exchange failed:', backendError);
      }
      goBackOrHome(router);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  function changeNumber() {
    setStep('phone');
    setOtp('');
    setError('');
    setConfirmation(null);
    setResendIn(0);
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <StatusBar barStyle="dark-content" backgroundColor={colors.white} />

      <View style={styles.topRow}>
        <TouchableOpacity
          onPress={() => goBackOrHome(router)}
          accessibilityRole="button"
          accessibilityLabel="چیٹ پر واپس جائیں"
        >
          <Text style={styles.skip}>ابھی نہیں، چیٹ پر واپس جائیں</Text>
        </TouchableOpacity>
      </View>

      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={styles.body}>
          <Text style={styles.reason}>{reasonText}</Text>

          {step === 'phone' ? (
            <>
              <Text style={styles.label}>موبائل نمبر</Text>
              <View style={styles.phoneRow}>
                <View style={styles.prefix}>
                  <Text style={styles.prefixText}>{COUNTRY_CODE}</Text>
                </View>
                <TextInput
                  style={styles.phoneInput}
                  value={phone}
                  onChangeText={setPhone}
                  placeholder="3001234567"
                  placeholderTextColor={colors.muted}
                  keyboardType="number-pad"
                  maxLength={10}
                  textAlign="right"
                />
              </View>

              {error ? <Text style={styles.error}>{error}</Text> : null}

              <TouchableOpacity
                style={[styles.button, sending && styles.buttonDisabled]}
                onPress={handleSendOtp}
                disabled={sending}
                accessibilityRole="button"
              >
                <Text style={styles.buttonText}>{sending ? 'بھیجا جا رہا ہے…' : 'کوڈ بھیجیں'}</Text>
              </TouchableOpacity>
            </>
          ) : (
            <>
              <Text style={styles.label}>
                {COUNTRY_CODE}
                {digits} پر بھیجا گیا ۶ ہندسوں کا کوڈ درج کریں
              </Text>
              <TextInput
                style={styles.otpInput}
                value={otp}
                onChangeText={(value) => setOtp(value.replace(/[^0-9]/g, ''))}
                placeholder="------"
                placeholderTextColor={colors.muted}
                keyboardType="number-pad"
                maxLength={6}
                textAlign="right"
              />

              {error ? <Text style={styles.error}>{error}</Text> : null}

              <TouchableOpacity
                style={[styles.button, sending && styles.buttonDisabled]}
                onPress={handleConfirmOtp}
                disabled={sending}
                accessibilityRole="button"
              >
                <Text style={styles.buttonText}>{sending ? 'تصدیق ہو رہی ہے…' : 'تصدیق کریں'}</Text>
              </TouchableOpacity>

              <View style={styles.secondaryRow}>
                <TouchableOpacity onPress={changeNumber} accessibilityRole="button">
                  <Text style={styles.secondaryLink}>نمبر تبدیل کریں</Text>
                </TouchableOpacity>

                <TouchableOpacity
                  onPress={handleSendOtp}
                  disabled={resendIn > 0 || sending}
                  accessibilityRole="button"
                >
                  <Text style={[styles.secondaryLink, resendIn > 0 && styles.secondaryLinkDisabled]}>
                    {resendIn > 0 ? `دوبارہ کوڈ بھیجیں (${resendIn})` : 'دوبارہ کوڈ بھیجیں'}
                  </Text>
                </TouchableOpacity>
              </View>
            </>
          )}
        </View>
      </KeyboardAvoidingView>

      {/* Anchor for auth.ts's invisible RecaptchaVerifier — web only, harmless on native. */}
      <View nativeID="recaptcha-container" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.white },
  flex: { flex: 1 },
  topRow: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
  },
  skip: { color: colors.muted, fontSize: 14 },
  body: { paddingHorizontal: spacing.lg, paddingTop: spacing.md },
  reason: {
    color: colors.ink,
    fontSize: 18,
    fontWeight: '700',
    textAlign: 'right',
    marginBottom: spacing.xl,
  },
  label: {
    color: colors.ink,
    fontSize: 14,
    textAlign: 'right',
    marginBottom: spacing.sm,
  },
  phoneRow: {
    flexDirection: 'row-reverse',
    alignItems: 'center',
    gap: spacing.sm,
    marginBottom: spacing.md,
  },
  prefix: {
    height: TOUCH,
    paddingHorizontal: spacing.md,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    alignItems: 'center',
    justifyContent: 'center',
  },
  prefixText: { color: colors.ink, fontSize: 16 },
  phoneInput: {
    flex: 1,
    height: TOUCH,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    paddingHorizontal: spacing.lg,
    fontSize: 16,
    color: colors.ink,
  },
  otpInput: {
    height: TOUCH,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    paddingHorizontal: spacing.lg,
    fontSize: 20,
    letterSpacing: 4,
    color: colors.ink,
    marginBottom: spacing.md,
  },
  error: {
    color: colors.amber,
    fontSize: 13,
    textAlign: 'right',
    marginBottom: spacing.md,
  },
  button: {
    height: TOUCH,
    borderRadius: radius.pill,
    backgroundColor: colors.teal,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: colors.white, fontSize: 16, fontWeight: '700' },
  secondaryRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: spacing.lg,
  },
  secondaryLink: { color: colors.teal, fontSize: 13 },
  secondaryLinkDisabled: { color: colors.muted },
});
