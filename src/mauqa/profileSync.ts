import { updateProfile } from './api';
import { CITY_OPTIONS, EXPERIENCE_OPTIONS, SALARY_OPTIONS, WORK_CATEGORIES } from './jobs';
import { Profile } from './types';

// -------------------------------------------------------------------
// Maps the onboarding wizard's free-text Urdu answers (Profile) onto
// the backend's structured User fields, and pushes them via
// PATCH /users/{id}.
//
// Best-effort: a failure here never blocks the UI — the profile just
// stays local until the next successful sync (index.tsx retries this
// on every screen focus once a login has happened, see its
// useFocusEffect).
// -------------------------------------------------------------------

function mapCity(label: string): string {
  const known = CITY_OPTIONS.find((option) => option.label === label);
  // Not one of the five known chips — they typed it via "other" (see
  // assistant.ts's CITY_OTHER_LABEL handling). Sent as-is; there's no
  // Urdu-to-English city transliteration table yet, so a city typed in
  // Urdu script may not match backend listings stored in English.
  return known ? known.city : label;
}

function mapExperienceYears(label: string): number | undefined {
  return EXPERIENCE_OPTIONS.find((option) => option.label === label)?.years;
}

function mapSalary(label: string): { min: number; max: number | null } | undefined {
  const known = SALARY_OPTIONS.find((option) => option.label === label);
  return known ? { min: known.min, max: known.max } : undefined;
}

function mapSkills(work: string): { name: string; name_urdu: string }[] {
  const categories = WORK_CATEGORIES[work];
  const name = categories?.[0] ?? work;
  return [{ name, name_urdu: work }];
}

export function mapProfileToPatch(profile: Profile): Record<string, unknown> {
  const patch: Record<string, unknown> = {};

  // Always Urdu — this app is Urdu-first and the wizard's name prompt
  // is in Urdu, so porting chatbot.py's script-detection heuristic to
  // decide name_urdu vs name_english isn't worth it yet.
  if (profile.name) patch.name_urdu = profile.name;
  if (profile.work) patch.skills = mapSkills(profile.work);
  if (profile.city) patch.location_city = mapCity(profile.city);

  const years = mapExperienceYears(profile.experience);
  if (years !== undefined) patch.experience_years = years;

  const salary = mapSalary(profile.salary);
  if (salary) {
    patch.expected_salary_min = salary.min;
    if (salary.max !== null) patch.expected_salary_max = salary.max;
  }

  return patch;
}

export async function syncProfile(userId: string, profile: Profile): Promise<boolean> {
  try {
    await updateProfile(userId, mapProfileToPatch(profile));
    return true;
  } catch (error) {
    console.error('Profile sync failed:', error);
    return false;
  }
}
