export type Sender = 'ai' | 'user';

export type Job = {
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
