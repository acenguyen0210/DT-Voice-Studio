import type { Profile } from '@/lib/api/types';

/** Fold Vietnamese diacritics and case so "vi", "hai dang", "xuan vinh" match naturally. */
export function foldVietnamese(text: string): string {
  return (text || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase();
}

/** Whether a saved voice matches the library search: name, language, the user's own
 *  description (#4701), Style and transcript, case- and diacritic-insensitively. */
export function profileMatchesQuery(profile: Profile, query: string): boolean {
  const normalized = foldVietnamese(query.trim());
  if (!normalized) return true;
  return foldVietnamese(
    [profile.name, profile.language, profile.description, profile.instruct, profile.ref_text]
      .filter(Boolean)
      .join(' '),
  ).includes(normalized);
}
