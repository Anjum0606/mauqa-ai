import { Job } from './types';

type RawSampleJob = {
  id: string;
  titleUrdu: string;
  titleEnglish: string;
  category: string;
  area: string;
  city: string;
  salaryMin: number;
  salaryMax: number;
  salaryType: 'monthly' | 'daily' | 'per_task';
  employerRating: number;
  distanceKm: number;
};

function formatSalaryLabel(min: number, max: number, type: RawSampleJob['salaryType']): string {
  const range = `${min.toLocaleString('en-PK')}–${max.toLocaleString('en-PK')}`;
  const unit = type === 'monthly' ? 'ماہانہ' : type === 'daily' ? 'یومیہ' : 'فی کام';
  return `${range} روپے · ${unit}`;
}

// Sample jobs for the demo — used by the wizard's local, offline path
// (assistant.ts) and as the offline fallback for chat mode. Real jobs
// come from the backend (chat's search_jobs results, /jobs/recommended)
// with a leaner shape — see types.ts's Job comment.
const RAW_SAMPLE_JOBS: RawSampleJob[] = [
  {
    id: 'j1',
    titleUrdu: 'اسکول وین ڈرائیور',
    titleEnglish: 'School van driver',
    category: 'driver',
    area: 'گلبرگ',
    city: 'لاہور',
    salaryMin: 35000,
    salaryMax: 40000,
    salaryType: 'monthly',
    employerRating: 4.5,
    distanceKm: 2.4,
  },
  {
    id: 'j2',
    titleUrdu: 'پرسنل ڈرائیور',
    titleEnglish: 'Personal driver',
    category: 'driver',
    area: 'ڈی ایچ اے فیز ۵',
    city: 'لاہور',
    salaryMin: 40000,
    salaryMax: 45000,
    salaryType: 'monthly',
    employerRating: 4.2,
    distanceKm: 5.1,
  },
  {
    id: 'j3',
    titleUrdu: 'ڈیلیوری رائیڈر',
    titleEnglish: 'Delivery rider',
    category: 'driver',
    area: 'جوہر ٹاؤن',
    city: 'لاہور',
    salaryMin: 30000,
    salaryMax: 38000,
    salaryType: 'monthly',
    employerRating: 4.0,
    distanceKm: 3.2,
  },
  {
    id: 'j4',
    titleUrdu: 'الیکٹریشن',
    titleEnglish: 'Electrician',
    category: 'electrician',
    area: 'ماڈل ٹاؤن',
    city: 'لاہور',
    salaryMin: 2000,
    salaryMax: 3000,
    salaryType: 'per_task',
    employerRating: 4.6,
    distanceKm: 1.8,
  },
  {
    id: 'j5',
    titleUrdu: 'پلمبر',
    titleEnglish: 'Plumber',
    category: 'plumber',
    area: 'گارڈن ٹاؤن',
    city: 'لاہور',
    salaryMin: 1500,
    salaryMax: 2500,
    salaryType: 'per_task',
    employerRating: 4.3,
    distanceKm: 3.9,
  },
  {
    id: 'j6',
    titleUrdu: 'دیہاڑی مزدور',
    titleEnglish: 'Daily wage labourer',
    category: 'labour',
    area: 'شاہدرہ',
    city: 'لاہور',
    salaryMin: 1000,
    salaryMax: 1400,
    salaryType: 'daily',
    employerRating: 3.9,
    distanceKm: 6.5,
  },
  {
    id: 'j7',
    titleUrdu: 'دکان ہیلپر',
    titleEnglish: 'Shop helper',
    category: 'helper',
    area: 'اچھرہ',
    city: 'لاہور',
    salaryMin: 22000,
    salaryMax: 26000,
    salaryType: 'monthly',
    employerRating: 4.1,
    distanceKm: 1.2,
  },
  {
    id: 'j8',
    titleUrdu: 'گھر سے سلائی کا کام',
    titleEnglish: 'Home-based stitching',
    category: 'home',
    area: 'ٹاؤن شپ',
    city: 'لاہور',
    salaryMin: 18000,
    salaryMax: 25000,
    salaryType: 'monthly',
    employerRating: 4.4,
    distanceKm: 4.4,
  },
];

export const SAMPLE_JOBS: Job[] = RAW_SAMPLE_JOBS.map((job) => ({
  ...job,
  source: 'sample',
  salaryLabel: formatSalaryLabel(job.salaryMin, job.salaryMax, job.salaryType),
}));

// Maps the quick-reply chip a user taps to the job categories we search.
export const WORK_CATEGORIES: Record<string, string[]> = {
  'ڈرائیونگ': ['driver'],
  'مزدوری': ['labour', 'helper'],
  'پلمبر / الیکٹریشن': ['plumber', 'electrician'],
  'گھر سے کام': ['home'],
  'کوئی بھی کام': ['driver', 'labour', 'helper', 'plumber', 'electrician', 'home'],
};

// -------------------------------------------------------------------
// Wizard chip <-> backend value tables. assistant.ts uses the `label`
// side to render quick replies and drive the local step machine;
// profileSync.ts uses the other side to build the PATCH /users body
// once a step completes. Kept together here so the two never drift.
// -------------------------------------------------------------------

// Backend job_listings.location_city is stored in English (see
// backend/scripts/seed_test_jobs.py) — the Urdu label is what the
// worker sees and what Profile.city stores; `city` is only used when
// building the backend patch.
export const CITY_OPTIONS: { label: string; city: string }[] = [
  { label: 'لاہور', city: 'Lahore' },
  { label: 'کراچی', city: 'Karachi' },
  { label: 'اسلام آباد', city: 'Islamabad' },
  { label: 'فیصل آباد', city: 'Faisalabad' },
  { label: 'ملتان', city: 'Multan' },
];
// Picking this chip doesn't set a city yet — it prompts the user to
// type their own, which the wizard then takes verbatim (see
// assistant.ts's 'city' step).
export const CITY_OTHER_LABEL = 'کوئی اور شہر';

export const EXPERIENCE_OPTIONS: { label: string; years: number }[] = [
  { label: '۱ سال سے کم', years: 0 },
  { label: '۱-۳ سال', years: 2 },
  { label: '۳-۵ سال', years: 4 },
  { label: '۵+ سال', years: 6 },
];

export const SALARY_OPTIONS: { label: string; min: number; max: number | null }[] = [
  { label: '۲۰,۰۰۰ سے کم', min: 0, max: 20000 },
  { label: '۲۰-۴۰ ہزار', min: 20000, max: 40000 },
  { label: '۴۰-۶۰ ہزار', min: 40000, max: 60000 },
  { label: '۶۰ ہزار سے زیادہ', min: 60000, max: null },
];
