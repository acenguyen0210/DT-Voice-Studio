import { ipcMain, type BrowserWindow } from 'electron';
import { assertTrustedMainFrame } from '../ipc';
import { setBackendOnlyEnv } from '../backend';
import type { AccountPublicState } from '../../preload/index.d';
import { ACCOUNT_CHANNELS } from './account-ipc';

interface StartOptions {
  getMainWindow: () => BrowserWindow | null;
  isRemoteBackend: () => boolean;
  notifyBackend?: (path: '/api/cloud-sync/start' | '/api/cloud-sync/stop') => Promise<void>;
}

const BRIDGE_ENV_OFF = {
  VOICESTUDIO_ACCOUNT_BRIDGE_URL: undefined,
  VOICESTUDIO_ACCOUNT_BRIDGE_TOKEN: undefined,
};

const DISABLED_ACCOUNT_STATE: AccountPublicState = Object.freeze({
  available: false,
  accountEnabled: false,
  syncEnabled: false,
  prompted: true,
  remembered: false,
  signedIn: false,
  signingIn: false,
  notice: null,
  accountId: null,
  profile: null,
  profileError: null,
  plan: null,
  links: null,
});

/**
 * Cloud accounts, OAuth loopback, and VoiceStudio Cloud sync are disabled in DT Voice Studio.
 * Register safe disabled/signed-out IPC stubs so any renderer call resolves without crashing.
 */
export async function startAccount(opts: StartOptions): Promise<() => void> {
  setBackendOnlyEnv(BRIDGE_ENV_OFF);

  function trusted(event: Electron.IpcMainInvokeEvent): void {
    assertTrustedMainFrame(event, opts.getMainWindow());
  }

  const disabledSnapshot = (): AccountPublicState => ({ ...DISABLED_ACCOUNT_STATE });

  ipcMain.handle(ACCOUNT_CHANNELS.get, (event) => {
    trusted(event);
    return disabledSnapshot();
  });
  ipcMain.handle(ACCOUNT_CHANNELS.refresh, (event) => {
    trusted(event);
    return disabledSnapshot();
  });
  ipcMain.handle(ACCOUNT_CHANNELS.signIn, (event) => {
    trusted(event);
  });
  ipcMain.handle(ACCOUNT_CHANNELS.cancelSignIn, (event) => {
    trusted(event);
  });
  ipcMain.handle(ACCOUNT_CHANNELS.signOut, (event) => {
    trusted(event);
  });
  ipcMain.handle(ACCOUNT_CHANNELS.setSwitches, (event) => {
    trusted(event);
    return disabledSnapshot();
  });
  ipcMain.handle(ACCOUNT_CHANNELS.updateProfile, (event) => {
    trusted(event);
    return disabledSnapshot();
  });

  return () => {
    for (const channel of Object.values(ACCOUNT_CHANNELS)) {
      if (channel !== ACCOUNT_CHANNELS.state) ipcMain.removeHandler(channel);
    }
    setBackendOnlyEnv(BRIDGE_ENV_OFF);
  };
}
