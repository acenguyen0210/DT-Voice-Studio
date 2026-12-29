import { app, BrowserWindow, ipcMain } from 'electron';
import type { UpdateInfo } from 'electron-updater';
import { assertTrustedMainFrame } from './trusted-ipc';
import type { UpdateErrorKind, UpdateReleaseInfo, UpdateState } from '../preload/index.d';
import { isLiveWindow, sendToLiveWindow } from './window-safety';
import { CURRENT_DISTRIBUTION } from './distribution';
import type { DistributionTarget } from '../../../config/distributions.mjs';
import type { ReleaseAssets } from './github-asset-provider';

export type UpdateChannel = 'stable' | 'beta';

export interface UpdateFeed {
  url: string;
  channel: string;
  tag?: string;
  assets?: ReleaseAssets;
}

const RELEASE_TAG = /^v(\d+)\.(\d+)\.(\d+)(?:-beta\.(\d+))?$/;

function feedChannelName(
  platform: NodeJS.Platform = process.platform,
  arch: string = process.arch,
  distribution: DistributionTarget = CURRENT_DISTRIBUTION,
  channel: UpdateChannel = 'stable',
): string {
  const prefix =
    distribution === 'microsoft-store' ? 'electron-microsoft-store-stable' : `electron-${channel}`;
  return `${prefix}-${platform}-${arch}`;
}

export function feedManifestName(
  platform: NodeJS.Platform = process.platform,
  arch: string = process.arch,
  distribution: DistributionTarget = CURRENT_DISTRIBUTION,
  channel: UpdateChannel = 'stable',
): string {
  const suffix = platform === 'darwin' ? '-mac' : platform === 'linux' ? '-linux' : '';
  return `${feedChannelName(platform, arch, distribution, channel)}${suffix}.yml`;
}

function releaseRank(tag: string): number[] | null {
  const match = RELEASE_TAG.exec(tag);
  if (!match) return null;
  return [
    Number(match[1]),
    Number(match[2]),
    Number(match[3]),
    match[4] === undefined ? Number.MAX_SAFE_INTEGER : Number(match[4]),
  ];
}

export async function resolveBetaFeed(
  _platform: NodeJS.Platform = process.platform,
  _arch: string = process.arch,
  _fetcher: typeof fetch = fetch,
): Promise<Required<UpdateFeed>> {
  throw new Error('Automatic updates are disabled in DT Voice Studio.');
}

export async function resolveLatestRelease(
  _fetcher: typeof fetch = fetch,
): Promise<{ tag: string; assets: ReleaseAssets }> {
  throw new Error('Automatic updates are disabled in DT Voice Studio.');
}

export function readSavedUpdateChannel(_userData?: string): UpdateChannel {
  return 'stable';
}

export function installsOnQuit(
  platform: NodeJS.Platform = process.platform,
  appImage: string | undefined = process.env.APPIMAGE,
): boolean {
  return platform === 'darwin' || platform === 'win32' || (platform === 'linux' && !!appImage);
}

export function compareAppVersions(left: string, right: string): number {
  const a = releaseRank(`v${left.replace(/^v/, '')}`);
  const b = releaseRank(`v${right.replace(/^v/, '')}`);
  if (!a || !b) return left === right ? 0 : -1;
  for (let index = 0; index < a.length; index += 1) {
    if (a[index] !== b[index]) return a[index] < b[index] ? -1 : 1;
  }
  return 0;
}

const VERIFY_FAILURE =
  /sha-?512|sha-?256|checksum|signature|not signed|signed by|code ?sign|verif|integrity/i;

function errorText(error: unknown): string {
  const parts: string[] = [];
  for (let current = error, depth = 0; current && depth < 4; depth += 1) {
    const message = (current as { message?: unknown }).message;
    parts.push(typeof message === 'string' ? message : String(current));
    current = (current as { cause?: unknown }).cause;
  }
  return parts.join(' ');
}

export function classifyUpdateError(
  error: unknown,
  phase: 'check' | 'download' | 'install',
): UpdateErrorKind {
  if (phase !== 'check' && VERIFY_FAILURE.test(errorText(error))) return 'verify';
  return phase;
}

export async function resolveUpdateFeedUrl(
  _distribution: DistributionTarget,
  _platform: NodeJS.Platform = process.platform,
  _arch: string = process.arch,
  _fetcher: typeof fetch = fetch,
): Promise<string> {
  return '';
}

export const UPDATE_CHANNELS = {
  getState: 'updates:getState',
  check: 'updates:check',
  download: 'updates:download',
  dismiss: 'updates:dismiss',
  later: 'updates:later',
  setAutoDownload: 'updates:setAutoDownload',
  install: 'updates:install',
  listReleases: 'updates:listReleases',
  setChannel: 'updates:setChannel',
  state: 'updates:state',
} as const;

/** Remote release feed polling is disabled in DT Voice Studio. */
export async function listDesktopReleases(
  _fetcher: typeof fetch = fetch,
): Promise<UpdateReleaseInfo[]> {
  return [];
}

const UPDATE_PAYLOAD_EXTENSION: Partial<Record<NodeJS.Platform, string>> = {
  darwin: '.zip',
  win32: '.exe',
};

export function updatePayloadExtension(
  platform: NodeJS.Platform = process.platform,
  appImage: string | undefined = process.env.APPIMAGE,
): string | undefined {
  return platform === 'linux'
    ? appImage
      ? '.AppImage'
      : '.deb'
    : UPDATE_PAYLOAD_EXTENSION[platform];
}

export function releaseSize(
  info: Pick<UpdateInfo, 'files' | 'path'>,
  platform: NodeJS.Platform = process.platform,
  appImage: string | undefined = process.env.APPIMAGE,
): number | undefined {
  const files = info.files ?? [];
  const extension = updatePayloadExtension(platform, appImage);
  const payload =
    (extension && files.find((file) => file.url.endsWith(extension))) ||
    files.find((file) => file.url === info.path) ||
    files[0];
  return payload?.size && payload.size > 0 ? payload.size : undefined;
}

export const UPDATE_RETRY_DELAYS_MS: readonly number[] = [2_000, 6_000];
export const UPDATE_STALL_TIMEOUT_MS = 45_000;

export function isTransientUpdateError(_error: unknown): boolean {
  return false;
}

/**
 * Offline desktop updater stub: disables all upstream debpalash/VoiceStudio
 * network checks while keeping the renderer IPC contract completely intact.
 */
export class DesktopUpdater {
  private listeners = new Set<(state: UpdateState) => void>();
  private state: UpdateState;

  constructor(
    _distribution: DistributionTarget = CURRENT_DISTRIBUTION,
    _feedFetcher: typeof fetch = fetch,
    _retryDelaysMs: readonly number[] = UPDATE_RETRY_DELAYS_MS,
    _stallTimeoutMs: number = UPDATE_STALL_TIMEOUT_MS,
  ) {
    this.state = {
      status: 'unsupported',
      currentVersion: __APP_VERSION__,
      progress: 0,
      unsupportedReason: app.isPackaged ? 'no-update-config' : 'development',
    };
  }

  snapshot(): UpdateState {
    return { ...this.state };
  }

  subscribe(listener: (state: UpdateState) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  async check(_quiet = false): Promise<UpdateState> {
    return this.snapshot();
  }

  async download(_options: { quiet?: boolean } = {}): Promise<UpdateState> {
    return this.snapshot();
  }

  async checkInBackground(): Promise<boolean> {
    return true;
  }

  dismiss(): UpdateState {
    return this.snapshot();
  }

  later(): UpdateState {
    return this.snapshot();
  }

  setAutoDownload(_enabled: boolean): UpdateState {
    return this.snapshot();
  }

  prepareForQuit(_install = true): void {
    // Auto-updates are disabled.
  }

  setChannel(_channel: UpdateChannel): UpdateState {
    return this.snapshot();
  }

  get installingUpdate(): boolean {
    return false;
  }

  install(): void {
    // Auto-updates are disabled.
  }
}

export function registerUpdateIpc(
  updater: DesktopUpdater,
  getMainWindow: () => BrowserWindow | null,
  _beforeInstall: () => Promise<void>,
): () => void {
  const trusted = (event: Electron.IpcMainInvokeEvent) =>
    assertTrustedMainFrame(event, getMainWindow(), 'Untrusted update request');
  ipcMain.handle(UPDATE_CHANNELS.getState, (event) => {
    trusted(event);
    return updater.snapshot();
  });
  ipcMain.handle(UPDATE_CHANNELS.check, (event) => {
    trusted(event);
    return updater.check();
  });
  ipcMain.handle(UPDATE_CHANNELS.download, (event) => {
    trusted(event);
    return updater.download();
  });
  ipcMain.handle(UPDATE_CHANNELS.dismiss, (event) => {
    trusted(event);
    return updater.dismiss();
  });
  ipcMain.handle(UPDATE_CHANNELS.later, (event) => {
    trusted(event);
    return updater.later();
  });
  ipcMain.handle(UPDATE_CHANNELS.setAutoDownload, (event, enabled: unknown) => {
    trusted(event);
    if (typeof enabled !== 'boolean') throw new Error('Invalid automatic download setting');
    return updater.setAutoDownload(enabled);
  });
  ipcMain.handle(UPDATE_CHANNELS.install, (event) => {
    trusted(event);
  });
  ipcMain.handle(UPDATE_CHANNELS.setChannel, (event, channel: unknown) => {
    trusted(event);
    if (channel !== 'stable' && channel !== 'beta') throw new Error('Unknown update channel');
    return updater.setChannel(channel);
  });
  ipcMain.handle(UPDATE_CHANNELS.listReleases, (event) => {
    trusted(event);
    return listDesktopReleases();
  });
  const unsubscribe = updater.subscribe((state) => {
    sendToLiveWindow(getMainWindow(), UPDATE_CHANNELS.state, state);
  });
  let disposed = false;
  return () => {
    if (disposed) return;
    disposed = true;
    unsubscribe();
    const removeHandlers = () => {
      Object.values(UPDATE_CHANNELS)
        .filter((channel) => channel !== UPDATE_CHANNELS.state)
        .forEach((channel) => ipcMain.removeHandler(channel));
    };
    if (isLiveWindow(getMainWindow())) app.once('will-quit', removeHandlers);
    else removeHandlers();
  };
}
