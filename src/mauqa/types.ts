export type Sender = 'ai' | 'user';

// Local sample jobs (jobs.ts) populate every field. Real job cards from
// the backend — chat's search_jobs results today, /jobs/recommended
// later — carry a smaller, varying subset (see api.ts's toJobCardMessage):
// no raw salary numbers (salaryLabel comes pre-rendered from the
// backend instead) and, until the backend adds it, no employer rating.
export type Job = {
  id: string;
  titleUrdu: string;
  titleEnglish?: string;
  category?: string;
  area?: string;
  city: string;
  salaryLabel: string;
  salaryMin?: number;
  salaryMax?: number;
  salaryType?: 'monthly' | 'daily' | 'per_task' | 'hourly';
  employerRating?: number;
  employerReviewCount?: number;
  distanceKm?: number;
  matchScore?: number;
  matchReason?: string;
  // 'sample' jobs (jobs.ts) apply locally, no network call, no login
  // needed. 'backend' jobs (chat's search_jobs results) apply for real —
  // see index.tsx's apply().
  source: 'sample' | 'backend';
};

export type Profile = {
  name: string;
  work: string;
  experience: string;
  city: string;
  area: string;
  salary: string;
};

// A message is either plain text, the profile summary card,
// or a job card. The chat screen renders each kind differently.
export type Message =
  | { id: string; kind: 'text'; sender: Sender; text: string }
  | { id: string; kind: 'profile'; sender: 'ai'; profile: Profile }
  | { id: string; kind: 'job'; sender: 'ai'; job: Job };

export type Step =
  | 'name'
  | 'work'
  | 'experience'
  | 'city'
  | 'area'
  | 'salary'
  | 'confirm'
  | 'browsing';

export type AssistantReply = {
  messages: Message[];
  quickReplies: string[];
  nextStep: Step;
  profile: Profile;
};
