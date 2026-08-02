import { AssistantReply, Job, Message, Profile, Step } from './types';
import { SAMPLE_JOBS, WORK_CATEGORIES } from './jobs';

// -------------------------------------------------------------------
// The Mauqa assistant.
//
// Right now this runs entirely on the phone with no network and no API
// key, so the app works on a 2G connection and costs nothing to demo.
// The step names and reply shape match the backend in ../mauqa-backend,
// so swapping to the real AI later means changing one function call in
// App.tsx, not rewriting the screen.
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
  area: '',
  salary: '',
};

export const WORK_CHIPS = Object.keys(WORK_CATEGORIES);
const EXPERIENCE_CHIPS = ['۱ سال سے کم', '۱-۳ سال', '۳-۵ سال', '۵+ سال'];
const AREA_CHIPS = ['میرے قریب', 'پورا لاہور', 'کہیں بھی'];
const SALARY_CHIPS = ['۲۰,۰۰۰ سے کم', '۲۰-۴۰ ہزار', '۴۰-۶۰ ہزار', '۶۰ ہزار سے زیادہ'];
const CONFIRM_CHIPS = ['جی ہاں، درست ہے', 'نہیں، دوبارہ'];
const BROWSE_CHIPS = ['اور کام دکھائیں', 'نئی پروفائل بنائیں'];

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

// Scores a job against the profile: category match, distance, and salary fit.
// Same weighting the backend uses, kept deliberately simple and readable.
function scoreJob(job: Job, profile: Profile): number {
  const categories = WORK_CATEGORIES[profile.work] ?? [];
  const categoryScore = categories.includes(job.category) ? 55 : 0;

  const distanceScore = Math.max(0, 25 - job.distanceKm * 3);

  const wantsMonthly = job.salaryType === 'monthly';
  const salaryScore = wantsMonthly ? 12 : 8;

  const ratingScore = (job.employerRating / 5) * 8;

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
          text('ai', 'آپ کس علاقے میں کام کرنا چاہتے ہیں؟'),
        ],
        quickReplies: AREA_CHIPS,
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
          text('ai', `🎯 آپ کے علاقے میں ${matches.length} کام مل گئے:`),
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

export function applied(job: Job, profile: Profile): Message[] {
  const score = Math.min(96, scoreJob(job, profile) + 25);
  return [
    text('ai', '✅ آپ کی درخواست بھیج دی گئی!'),
    text('ai', `📊 اس کام کے لیے آپ کا میچ اسکور ${score}% ہے۔ اچھا موقع ہے!`),
    text('ai', 'آجر کا جواب ۲۴ سے ۴۸ گھنٹے میں آ جائے گا۔ میں فوراً اطلاع دوں گا۔'),
  ];
}

export { text as textMessage };
