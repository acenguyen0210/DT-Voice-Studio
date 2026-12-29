import { useEffect } from 'react';

// Analytics & Supermetry telemetry are permanently disabled in DT Voice Studio.
export function flushPendingAnalytics(): void {
  // No-op.
}

export async function sendAnalytics(_body?: unknown): Promise<void> {
  // No-op.
}

export function AnalyticsRuntime() {
  return null;
}

export function confirmSetupAnalytics(_analyticsDisabled?: boolean): void {
  // No-op.
}

export function SetupAnalyticsConsent(_props?: {
  analyticsDisabled?: boolean;
  preselectUnanswered?: boolean;
}) {
  return null;
}

export function AnalyticsConsent({
  onRequirementChange,
}: {
  onRequirementChange?: (required: boolean) => void;
  onDone?: (enabled: boolean) => void;
  compact?: boolean;
} = {}) {
  useEffect(() => {
    onRequirementChange?.(false);
  }, [onRequirementChange]);
  return null;
}

export function AnalyticsConsentBanner() {
  return null;
}
