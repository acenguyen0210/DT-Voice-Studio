/**
 * Frontend analytics are permanently disabled in DT Voice Studio (local-first).
 * Export signatures are retained as zero-network no-ops so callers remain type-safe.
 */

export function analyticsAvailable(): boolean {
  return false;
}

export type AnalyticsSender = (body: {
  event: string;
  props: Record<string, unknown>;
  screen?: string;
}) => Promise<unknown>;

export const ANALYTICS_EXCEPTION_STAGES = [
  'renderer:uncaught',
  'renderer:rejection',
  'renderer:react-boundary',
  'renderer:task',
] as const;

export type AnalyticsExceptionStage = (typeof ANALYTICS_EXCEPTION_STAGES)[number];

export function setAnalyticsSender(_next: AnalyticsSender | null): void {
  // No-op.
}

export function sanitizeProps(_props?: Record<string, unknown>): Record<string, unknown> {
  return {};
}

export async function enableAnalytics(): Promise<void> {
  // No-op.
}

export function disableAnalytics(): void {
  // No-op.
}

export function capture(_event: string, _props?: Record<string, unknown>): void {
  // No-op.
}

export function capturePageview(_screen: string): void {
  // No-op.
}

export function captureException(_error: unknown, _stage: AnalyticsExceptionStage): void {
  // No-op.
}

export async function initAnalyticsFromConsent(
  _fetchState: () => Promise<{ opted_in?: boolean; available?: boolean }>,
): Promise<boolean> {
  return false;
}
