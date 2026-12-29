import { expect, it } from 'vitest';
import type { Profile } from '@/lib/api/types';
import { foldVietnamese, profileMatchesQuery } from './profile-search';

const profile = {
  name: 'Scarlet',
  description: 'Warm narrator, French, studio mic',
  instruct: 'female',
  ref_text: 'hello there',
} as Profile;

it('finds a saved voice by its description (#4701)', () => {
  expect(profileMatchesQuery(profile, '  studio MIC ')).toBe(true);
});

it('still searches name, style and transcript, and matches everything when empty', () => {
  expect(profileMatchesQuery(profile, 'scar')).toBe(true);
  expect(profileMatchesQuery(profile, 'female')).toBe(true);
  expect(profileMatchesQuery(profile, 'hello')).toBe(true);
  expect(profileMatchesQuery(profile, '')).toBe(true);
  expect(profileMatchesQuery({ ...profile, description: null }, 'narrator')).toBe(false);
});

it('matches Vietnamese names and language without diacritics', () => {
  expect(foldVietnamese('Hải Đăng · Xuân Vĩnh · Tiếng Việt')).toBe(
    'hai dang · xuan vinh · tieng viet',
  );
  const viProfile = {
    name: 'Hải Đăng',
    language: 'Vietnamese',
    description: 'Giọng nam miền Bắc',
  } as Profile;
  expect(profileMatchesQuery(viProfile, 'vi')).toBe(true);
  expect(profileMatchesQuery(viProfile, 'hai dang')).toBe(true);
  expect(profileMatchesQuery(viProfile, 'mien bac')).toBe(true);
});
