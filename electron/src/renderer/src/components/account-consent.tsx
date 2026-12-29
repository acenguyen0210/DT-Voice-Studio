import { useEffect } from 'react';

// Cloud account onboarding is permanently disabled in DT Voice Studio.
export function AccountConsent({
  onRequirementChange,
}: {
  onRequirementChange?: (required: boolean) => void;
} = {}) {
  useEffect(() => {
    onRequirementChange?.(false);
  }, [onRequirementChange]);
  return null;
}
