/**
 * Donation goal data is neutralized in DT Voice Studio (offline no-op stub).
 */

export interface DonationProgress {
  raised: number;
  goal: number;
  currency: string;
  sponsorCount: number;
  updated: string;
}

export const BUNDLED_PROGRESS: DonationProgress = {
  raised: 0,
  goal: 0,
  currency: 'USD',
  sponsorCount: 0,
  updated: '',
};

export function normalizeProgress(raw: unknown): DonationProgress | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  const raised = Number(r.raised);
  const goal = Number(r.goal);
  if (!Number.isFinite(raised) || !Number.isFinite(goal) || goal <= 0) return null;
  const sponsorCount = Number(r.sponsorCount);
  return {
    raised: Math.max(0, raised),
    goal,
    currency: typeof r.currency === 'string' && r.currency ? r.currency : 'USD',
    sponsorCount: Number.isFinite(sponsorCount) ? Math.max(0, Math.round(sponsorCount)) : 0,
    updated: typeof r.updated === 'string' ? r.updated : '',
  };
}

export function progressPct(p: Pick<DonationProgress, 'raised' | 'goal'>): number {
  if (!(p.goal > 0)) return 0;
  return Math.max(0, Math.min(1, p.raised / p.goal));
}

export function isGoalMet(p: Pick<DonationProgress, 'raised' | 'goal'>): boolean {
  return p.goal > 0 && p.raised >= p.goal;
}

export async function loadDonationProgress(
  _fetcher: typeof fetch = fetch,
): Promise<DonationProgress> {
  return BUNDLED_PROGRESS;
}

export function formatMoney(amount: number, currency: string) {
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: currency || 'USD',
      maximumFractionDigits: amount % 1 === 0 ? 0 : 2,
    }).format(amount);
  } catch {
    return `$${Math.round(amount)}`;
  }
}
