import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useFocusEffect, useRouter } from 'expo-router';

import ChatBubble from '../mauqa/components/ChatBubble';
import JobCard from '../mauqa/components/JobCard';
import ProfileCard from '../mauqa/components/ProfileCard';
import QuickReplies from '../mauqa/components/QuickReplies';
import { emptyProfile, textMessage } from '../mauqa/assistant';
import { applyToJob } from '../mauqa/api';
import {
  applied as appliedMessages,
  greeting,
  isOnline,
  respond,
  sendChatMessage,
} from '../mauqa/chatService';
import { syncProfile } from '../mauqa/profileSync';
import { getSession } from '../mauqa/session';
import { colors, radius, spacing, TOUCH } from '../mauqa/theme';
import { Job, Message, Profile, Step } from '../mauqa/types';

const STATUS_ONLINE = 'آن لائن'; // آن لائن
const STATUS_OFFLINE = 'آف لائن'; // آف لائن

function realAppliedMessages(job: Job, result: { score: number | null; reason: string | null }): Message[] {
  const scoreLine =
    result.score !== null
      ? `📊 اس کام کے لیے آپ کا میچ اسکور ${result.score}% ہے۔${result.reason ? ` ${result.reason}` : ''}`
      : '📊 آپ کی درخواست کا جائزہ لیا جا رہا ہے۔';
  return [
    textMessage('ai', `✅ ${job.titleUrdu} کے لیے آپ کی درخواست بھیج دی گئی!`),
    textMessage('ai', scoreLine),
    textMessage('ai', 'آجر کا جواب جلد آئے گا۔'),
  ];
}

export default function ChatScreen() {
  const router = useRouter();

  const [messages, setMessages] = useState<Message[]>([]);
  const [quickReplies, setQuickReplies] = useState<string[]>([]);
  const [step, setStep] = useState<Step>('name');
  // 'wizard' = the scripted onboarding flow (assistant.ts locally, or the
  // dead step-wizard backend contract — see api.ts's note). 'chat' = the
  // real free-form AI, entered once onboarding confirms.
  const [mode, setMode] = useState<'wizard' | 'chat'>('wizard');
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [draft, setDraft] = useState('');
  const [appliedIds, setAppliedIds] = useState<string[]>([]);
  const [thinking, setThinking] = useState(false);
  const [online, setOnline] = useState(true);
  // The wizard finished but there was no session yet to save it with —
  // retried on every focus (see useFocusEffect below) so it goes
  // through as soon as a login happens, from this prompt or any other.
  const [pendingProfileSync, setPendingProfileSync] = useState(false);
  // Same idea for a real (backend-sourced) job the user tried to apply
  // to before logging in.
  const [pendingApplyJob, setPendingApplyJob] = useState<Job | null>(null);

  const scrollRef = useRef<ScrollView>(null);
  // useFocusEffect's callback closes over stale state otherwise —
  // this always has the latest profile to sync.
  const profileRef = useRef(profile);
  useEffect(() => {
    profileRef.current = profile;
  }, [profile]);

  // Opening greeting, once, when the screen mounts.
  useEffect(() => {
    (async () => {
      const first = await greeting();
      setMessages(first.messages);
      setQuickReplies(first.quickReplies);
      setStep(first.nextStep);
      setProfile(first.profile);
      setOnline(isOnline());
    })();
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 60);
    return () => clearTimeout(timer);
  }, [messages, thinking]);

  async function send(value: string) {
    const clean = value.trim();
    if (clean.length === 0 || thinking) return;

    setMessages((prev) => [...prev, textMessage('user', clean)]);
    setQuickReplies([]);
    setDraft('');
    setThinking(true);

    if (mode === 'chat') {
      const turn = await sendChatMessage(clean, profile);
      setMessages((prev) => [...prev, ...turn.messages]);
      setQuickReplies(turn.quickReplies);
      setOnline(isOnline());
      setThinking(false);
      return;
    }

    const reply = await respond(step, clean, profile);
    setMessages((prev) => [...prev, ...reply.messages]);
    setQuickReplies(reply.quickReplies);
    setStep(reply.nextStep);
    setProfile(reply.profile);
    setOnline(isOnline());
    setThinking(false);

    if (step === 'confirm' && reply.nextStep === 'browsing') {
      setMode('chat');
      trySyncProfile(reply.profile);
    }
  }

  // Saves the just-confirmed profile to the backend. Prompts login
  // (skippable, same as apply) if there's no session yet — the actual
  // save then happens on the useFocusEffect below, once they return.
  async function trySyncProfile(currentProfile: Profile) {
    const session = await getSession();
    if (!session) {
      setPendingProfileSync(true);
      router.push({ pathname: '/login', params: { reason: 'profile' } });
      return;
    }
    const ok = await syncProfile(session.userId, currentProfile);
    setPendingProfileSync(!ok);
  }

  const submitApplication = useCallback(async (job: Job) => {
    try {
      const result = await applyToJob(job.id);
      setAppliedIds((prev) => [...prev, job.id]);
      setMessages((prev) => [...prev, ...realAppliedMessages(job, result)]);
    } catch (error) {
      console.error('Apply failed:', error);
      setMessages((prev) => [
        ...prev,
        textMessage('ai', 'معذرت، درخواست بھیجنے میں مسئلہ ہوا۔ دوبارہ کوشش کریں۔'),
      ]);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      if (!pendingProfileSync && !pendingApplyJob) return;
      (async () => {
        const session = await getSession();
        if (!session) return; // still not logged in — nothing to do yet

        if (pendingProfileSync) {
          const ok = await syncProfile(session.userId, profileRef.current);
          setPendingProfileSync(!ok);
        }
        if (pendingApplyJob) {
          const job = pendingApplyJob;
          setPendingApplyJob(null);
          await submitApplication(job);
        }
      })();
    }, [pendingProfileSync, pendingApplyJob, submitApplication])
  );

  function apply(job: Job) {
    if (appliedIds.includes(job.id)) return;

    if (job.source !== 'backend') {
      // Sample/offline job — no real listing behind it, no network call,
      // and appliedMessages() below is honest that nothing was sent (see
      // JobCard's "نمونہ کام" badge for the matching visual signal).
      setAppliedIds((prev) => [...prev, job.id]);
      setMessages((prev) => [...prev, ...appliedMessages(job, profile)]);
      return;
    }

    (async () => {
      const session = await getSession();
      if (!session) {
        setPendingApplyJob(job);
        router.push({ pathname: '/login', params: { reason: 'apply' } });
        return;
      }
      await submitApplication(job);
    })();
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <StatusBar barStyle="light-content" backgroundColor={colors.teal} />

      <View style={styles.header}>
        <View>
          <Text style={styles.headerTitle}>
            Mauqa<Text style={styles.headerDot}>.ai</Text>
          </Text>
          <Text style={styles.headerSub}>روزگار ساتھی</Text>
        </View>
        <View style={[styles.online, !online && styles.offline]}>
          <Text style={styles.onlineText}>{online ? STATUS_ONLINE : STATUS_OFFLINE}</Text>
        </View>
      </View>

      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView
          ref={scrollRef}
          style={styles.flex}
          contentContainerStyle={styles.chat}
          keyboardShouldPersistTaps="handled"
        >
          {messages.map((message) => {
            if (message.kind === 'text') {
              return <ChatBubble key={message.id} sender={message.sender} text={message.text} />;
            }
            if (message.kind === 'profile') {
              return <ProfileCard key={message.id} profile={message.profile} />;
            }
            return (
              <JobCard
                key={message.id}
                job={message.job}
                applied={appliedIds.includes(message.job.id)}
                onApply={apply}
              />
            );
          })}

          {thinking ? <Text style={styles.thinking}>موقع لکھ رہا ہے…</Text> : null}
        </ScrollView>

        <QuickReplies options={quickReplies} onPick={send} />

        <View style={styles.composer}>
          <TouchableOpacity
            style={styles.mic}
            accessibilityRole="button"
            accessibilityLabel="بولیں"
            onPress={() =>
              setMessages((prev) => [
                ...prev,
                textMessage(
                  'ai',
                  '🎤 آواز کی سہولت جلد آ رہی ہے — فی الحال ٹائپ کریں یا بٹن دبائیں۔'
                ),
              ])
            }
          >
            <Text style={styles.micText}>🎤</Text>
          </TouchableOpacity>

          <TextInput
            style={styles.input}
            value={draft}
            onChangeText={setDraft}
            placeholder="یہاں لکھیں…"
            placeholderTextColor={colors.muted}
            textAlign="right"
            onSubmitEditing={() => send(draft)}
            returnKeyType="send"
          />

          <TouchableOpacity
            style={styles.send}
            onPress={() => send(draft)}
            accessibilityRole="button"
            accessibilityLabel="بھیجیں"
          >
            <Text style={styles.sendText}>➤</Text>
          </TouchableOpacity>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.white },
  flex: { flex: 1 },
  header: {
    backgroundColor: colors.teal,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  headerTitle: { color: colors.white, fontSize: 20, fontWeight: '700' },
  headerDot: { color: colors.amberLight, fontWeight: '400' },
  headerSub: { color: '#CFEAE7', fontSize: 13, marginTop: 2 },
  online: {
    backgroundColor: 'rgba(255,255,255,0.18)',
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs,
    borderRadius: radius.pill,
  },
  offline: {
    backgroundColor: 'rgba(255,255,255,0.08)',
  },
  onlineText: { color: colors.white, fontSize: 12 },
  chat: { padding: spacing.lg, paddingBottom: spacing.xl },
  thinking: {
    color: colors.muted,
    fontSize: 13,
    textAlign: 'right',
    marginTop: spacing.xs,
  },
  composer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.line,
    backgroundColor: colors.white,
  },
  input: {
    flex: 1,
    minHeight: TOUCH,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    paddingHorizontal: spacing.lg,
    fontSize: 16,
    color: colors.ink,
  },
  mic: {
    width: TOUCH,
    height: TOUCH,
    borderRadius: TOUCH / 2,
    backgroundColor: colors.amber,
    alignItems: 'center',
    justifyContent: 'center',
  },
  micText: { fontSize: 20 },
  send: {
    width: TOUCH,
    height: TOUCH,
    borderRadius: TOUCH / 2,
    backgroundColor: colors.teal,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sendText: { color: colors.white, fontSize: 18 },
});
