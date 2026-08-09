import { AssistantReply, Job, Message, Profile, Step } from './types';
import {
  CITY_OPTIONS,
  CITY_OTHER_LABEL,
  EXPERIENCE_OPTIONS,
  SALARY_OPTIONS,
  SAMPLE_JOBS,
  WORK_CATEGORIES,
} from './jobs';

// -------------------------------------------------------------------
// The Mauqa assistant.
//
// Runs entirely on the phone with no network and no API key, so the
// wizard works on a 2G connection and costs nothing to run. It's the
// offline fallback for onboarding — chatService.ts falls back here on
// any network failure, and index.tsx switches to the real AI chat
// (chat.ts) once the wizard finishes and the profile is confirmed.
// -------------------------------------------------------------------

let counter = 0;
const id = () => `m${Date.now()}_${counter++}`;

const text = (sender: 'ai' | 'user', value: string): Message => ({
  id: id(),
  kind: 'text',
  sender,
  text: value,
});

export const emptyProfile: Profile = {
  name: '',
  work: '',
  experience: '',
  city: '',
  area: '',
  salary: '',
};

export const WORK_CHIPS = Object.keys(WORK_CATEGORIES);
const EXPERIENCE_CHIPS = EXPERIENCE_OPTIONS.map((option) => option.label);
const CITY_CHIPS = [...CITY_OPTIONS.map((option) => option.label), CITY_OTHER_LABEL];
const SALARY_CHIPS = SALARY_OPTIONS.map((option) => option.label);
const CONFIRM_CHIPS = ['جی ہاں، درست ہے', 'نہیں، دوبارہ'];
const BROWSE_CHIPS = ['اور کام دکھائیں', 'نئی پروفائل بنائیں'];

// "پورا <city>" only makes sense once we know the city — built fresh
// each time we enter the 'area' step rather than a fixed list.
function areaChips(city: string): string[] {
  return ['میرے قریب', `پورا ${city || 'شہر'}`, 'کہیں بھی'];
}

export function greeting(): AssistantReply {
  return {
    messages: [
      text('ai', 'السلام علیکم! 🙋‍♂️'),
      text('ai', 'میں آپ کا روزگار ساتھی ہوں۔ میرا نام موقع ہے۔'),
      text('ai', 'سب سے پہلے اپنا نام بتائیں۔'),
    ],
    quickReplies: [],
    nextStep: 'name',
    profile: { ...emptyProfile },
  };
}

// Ranks SAMPLE_JOBS for the offline demo. This is its own simplified local
// scoring, independent of the backend's real algorithm in
// backend/app/services/matching.py — different weights, and no city/salary
// range comparison against the profile at all. `distanceKm` is a fixed
// number baked into each sample job in jobs.ts, not a real distance from
// the worker's actual location. Only ever called with SAMPLE_JOBS below,
// where every field is populated — the ?? fallbacks are just to satisfy
// Job's general shape (real backend job cards don't carry all of these).
function scoreJob(job: Job, profile: Profile): number {
  const categories = WORK_CATEGORIES[profile.work] ?? [];
  const categoryScore = categories.includes(job.category ?? '') ? 55 : 0;

  const distanceScore = Math.max(0, 25 - (job.distanceKm ?? 0) * 3);

  const wantsMonthly = job.salaryType === 'monthly';
  const salaryScore = wantsMonthly ? 12 : 8;

  const ratingScore = ((job.employerRating ?? 0) / 5) * 8;

  return Math.round(categoryScore + distanceScore + salaryScore + ratingScore);
}

export function matchJobs(profile: Profile, limit = 3): Job[] {
  return [...SAMPLE_JOBS]
    .map((job) => ({ job, score: scoreJob(job, profile) }))
    .filter((row) => row.score >= 40)
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map((row) => row.job);
}

// The whole onboarding conversation, one step at a time.
export function respond(step: Step, input: string, profile: Profile): AssistantReply {
  const next: Profile = { ...profile };

  switch (step) {
    case 'name': {
      next.name = input.trim();
      return {
        messages: [
          text('ai', `${next.name} صاحب، آپ سے مل کر خوشی ہوئی! 😊`),
          text('ai', 'اب بتائیں، آپ کس طرح کا کام کرتے ہیں؟'),
        ],
        quickReplies: WORK_CHIPS,
        nextStep: 'work',
        profile: next,
      };
    }

    case 'work': {
      next.work = input;
      return {
        messages: [
          text('ai', 'بہت خوب! اس کام کی کافی مانگ ہے۔'),
          text('ai', 'آپ کے پاس کتنا تجربہ ہے؟'),
        ],
        quickReplies: EXPERIENCE_CHIPS,
        nextStep: 'experience',
        profile: next,
      };
    }

    case 'experience': {
      next.experience = input;
      return {
        messages: [
          text('ai', 'اچھا تجربہ ہے! 👍'),
          text('ai', 'آپ کس شہر میں ہیں؟'),
        ],
        quickReplies: CITY_CHIPS,
        nextStep: 'city',
        profile: next,
      };
    }

    case 'city': {
      if (input === CITY_OTHER_LABEL) {
        // Don't advance — the next message they send is taken as the
        // literal city name, not another chip pick.
        return {
          messages: [text('ai', 'ٹھیک ہے، اپنے شہر کا نام لکھیں۔')],
          quickReplies: [],
          nextStep: 'city',
          profile: next,
        };
      }
      next.city = input.trim();
      return {
        messages: [
          text('ai', `${next.city} میں کام تلاش کریں گے۔`),
          text('ai', 'آپ کس علاقے میں کام کرنا چاہتے ہیں؟'),
        ],
        quickReplies: areaChips(next.city),
        nextStep: 'area',
        profile: next,
      };
    }

    case 'area': {
      next.area = input;
      return {
        messages: [
          text('ai', 'ٹھیک ہے۔ ایک آخری سوال — آپ کتنی تنخواہ چاہتے ہیں؟'),
        ],
        quickReplies: SALARY_CHIPS,
        nextStep: 'salary',
        profile: next,
      };
    }

    case 'salary': {
      next.salary = input;
      return {
        messages: [
          text('ai', `شکریہ ${next.name} صاحب! 🎉 آپ کی پروفائل تیار ہے:`),
          { id: id(), kind: 'profile', sender: 'ai', profile: next },
          text('ai', 'کیا یہ معلومات درست ہیں؟'),
        ],
        quickReplies: CONFIRM_CHIPS,
        nextStep: 'confirm',
        profile: next,
      };
    }

    case 'confirm': {
      if (input.startsWith('نہیں')) {
        return {
          messages: [text('ai', 'کوئی بات نہیں — دوبارہ شروع کرتے ہیں۔ اپنا نام بتائیں۔')],
          quickReplies: [],
          nextStep: 'name',
          profile: { ...emptyProfile },
        };
      }
      const matches = matchJobs(next);
      const cards: Message[] = matches.map((job) => ({
        id: id(),
        kind: 'job',
        sender: 'ai',
        job,
      }));
      return {
        messages: [
          text('ai', 'مبارک ہو! پروفائل مکمل ہو گئی۔ 🚀'),
          // SAMPLE_JOBS (jobs.ts) are all hardcoded to Lahore — name the
          // city explicitly rather than claiming "your area", which would
          // be false for a worker in any other city.
          text('ai', `🎯 لاہور میں ${matches.length} نمونہ کام ملے:`),
          ...cards,
          text('ai', 'کسی کام پر اپلائی کرنے کے لیے اس کا بٹن دبائیں۔'),
        ],
        quickReplies: BROWSE_CHIPS,
        nextStep: 'browsing',
        profile: next,
      };
    }

    case 'browsing':
    default: {
      if (input.startsWith('نئی')) {
        return greeting();
      }
      const more = matchJobs(next, 6);
      const cards: Message[] = more.map((job) => ({
        id: id(),
        kind: 'job',
        sender: 'ai',
        job,
      }));
      return {
        messages: [text('ai', 'یہ رہے مزید کام:'), ...cards],
        quickReplies: BROWSE_CHIPS,
        nextStep: 'browsing',
        profile: next,
      };
    }
  }
}

// Only ever called for sample jobs (job.source !== 'backend') — index.tsx
// routes 'backend' jobs through the real apply flow instead (api.ts's
// applyToJob). No application is actually sent here, so this must never
// claim one was — see JobCard's "نمونہ کام" badge for the matching UI
// signal.
export function applied(job: Job, _profile: Profile): Message[] {
  return [
    text('ai', `یہ ایک نمونہ کام ہے — "${job.titleUrdu}" کے لیے کوئی درخواست نہیں بھیجی گئی۔`),
    text('ai', 'حقیقی نوکریاں دیکھنے کے لیے بات چیت جاری رکھیں۔'),
  ];
}

export { text as textMessage };
