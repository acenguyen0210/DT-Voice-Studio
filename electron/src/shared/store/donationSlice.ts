/**
 * Donation prompt slice is permanently opted out in DT Voice Studio.
 * Exports are retained so persisted Zustand store hydration never breaks.
 */
import type { StateCreator } from 'zustand';

export const COOLDOWN_DAYS = [7, 14, 30, 75] as const;
export const GRACE_SUCCESSES = 3;

type MilestoneId = 'first-clone' | 'tenth-dub' | 'sustained-30d';

export interface DonationState {
  successCount: number;
  dubCount: number;
  firstSuccessAt: number | null;
  lastShownAt: number | null;
  shownCount: number;
  firedMilestones: MilestoneId[];
  optedOut: boolean;
  shownThisSession: boolean;
}

interface DonationDecision {
  show: boolean;
  reason: string;
  milestone: MilestoneId | null;
}

export interface DonationSlice extends DonationState {
  recordDonationSuccess: (kind: DonationSuccessKind, now?: number) => DonationDecision;
  markDonationShown: (milestone?: MilestoneId | null, now?: number) => void;
  optOutOfDonation: () => void;
  resetDonationSession: () => void;
}

type DonationSuccessKind = 'clone' | 'dub' | 'longform' | 'generic';

export const INITIAL_DONATION: DonationState = {
  successCount: 0,
  dubCount: 0,
  firstSuccessAt: null,
  lastShownAt: null,
  shownCount: 0,
  firedMilestones: [],
  optedOut: true,
  shownThisSession: true,
};

export function donationBlockReason(_s: DonationState, _now: number): string | null {
  return 'opted-out';
}

export const createDonationSlice: StateCreator<DonationSlice, [], [], DonationSlice> = (
  set,
) => ({
  ...INITIAL_DONATION,

  recordDonationSuccess: () => ({ show: false, reason: 'opted-out', milestone: null }),

  markDonationShown: () => set({ shownThisSession: true, optedOut: true }),

  optOutOfDonation: () => set({ optedOut: true }),

  resetDonationSession: () => set({ optedOut: true, shownThisSession: true }),
});
