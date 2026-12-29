/**
 * Cloud account endpoints are disabled in DT Voice Studio (local-first desktop build).
 * Type exports and helper signatures stay intact for safe compile-time compatibility.
 */
import { ACCOUNT_CONFIG } from '../../../../config/account-config.mjs';
export type CloudEnvName = 'prod' | 'dev' | 'local';

export interface CloudEnvironment {
  name: CloudEnvName;
  issuer: string;
  accountApi: string;
  syncApi: string;
  dashboard: string;
  signedInPage: string;
  clientId: string;
}

const ENVIRONMENTS = ACCOUNT_CONFIG.environments;

export function resolveCloudEnvironment(opts: {
  packaged: boolean;
  requested?: string;
  clientId?: string;
}): CloudEnvironment {
  const requested = opts.requested as CloudEnvName | undefined;
  const name: CloudEnvName = opts.packaged
    ? 'prod'
    : requested && Object.hasOwn(ENVIRONMENTS, requested)
      ? requested
      : 'prod';
  const { ...endpoints } = ENVIRONMENTS[name];
  return {
    name,
    issuer: endpoints.issuer,
    accountApi: endpoints.accountApi,
    syncApi: endpoints.syncApi,
    dashboard: endpoints.dashboard,
    signedInPage: '',
    clientId: '',
  };
}

/** No cloud origins are permitted in DT Voice Studio. */
export function cloudOrigins(_env?: CloudEnvironment): Set<string> {
  return new Set();
}

/** Dashboard links are disabled in DT Voice Studio. */
export function dashboardLinks(_env?: CloudEnvironment): {
  profile: string;
  plan: string;
  deletion: string;
  proDownload: string;
} {
  return {
    profile: '',
    plan: '',
    deletion: '',
    proDownload: '',
  };
}

/** Cloud accounts are permanently disabled in DT Voice Studio. */
export function cloudAccountsAvailable(_env?: CloudEnvironment): boolean {
  return false;
}
