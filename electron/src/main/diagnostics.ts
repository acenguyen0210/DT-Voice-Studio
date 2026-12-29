import { rm } from 'node:fs/promises';
import { join } from 'node:path';
import type { DiagnosticState } from '../preload/diagnostics';
import type { DiagnosticEvent, DiagnosticIdentity } from './diagnostics-schema';

interface Destination {
  site: string;
  host: string;
  appUrl: string;
}

export interface DiagnosticsOptions {
  directory: string;
  identity: DiagnosticIdentity;
  env?: NodeJS.ProcessEnv;
  destination?: Destination | null;
  appConfig?: unknown;
  onDeliveryResult?: (result: { reason: string; count: number }) => void;
  send?: typeof fetch;
  now?: () => number;
  automatic?: boolean;
  retryMs?: number;
}

/** Remote Supermetry diagnostics upload is permanently disabled in DT Voice Studio. */
export function diagnosticDestination(_env?: NodeJS.ProcessEnv): Destination | null {
  return null;
}

const DISABLED_STATE: DiagnosticState = Object.freeze({
  available: false,
  enabled: false,
  opted_in: false,
  grant_epoch: null,
  prompted: true,
  pending_count: 0,
  dropped_count: 0,
});

/**
 * Local-only no-op diagnostic reporter.
 * Never uploads reports, never sends session pings, and clears any legacy outbox files.
 */
export class DiagnosticReports {
  private readonly outbox: string;
  private readonly inbox: string;
  private readonly sessionPath: string;

  constructor(private readonly options: DiagnosticsOptions) {
    this.outbox = join(options.directory, 'outbox.json');
    this.inbox = join(options.directory, 'inbox');
    this.sessionPath = join(options.directory, 'session.json');
  }

  get directory(): string {
    return this.options.directory;
  }

  get enabled(): boolean {
    return false;
  }

  status(): DiagnosticState {
    return { ...DISABLED_STATE };
  }

  async initialize(): Promise<void> {
    await this.purgeLegacyFiles();
  }

  capture(_event: DiagnosticEvent, _expectedEpoch?: string): void {
    // Remote diagnostic capture is disabled; local error journal remains unaffected.
  }

  async setConsent(_enabled: boolean): Promise<DiagnosticState> {
    await this.purgeLegacyFiles();
    return this.status();
  }

  async flush(): Promise<void> {
    // No remote queue to flush.
  }

  async close(): Promise<void> {
    await this.purgeLegacyFiles();
  }

  endSession(): void {
    // No remote crash session marker is written.
  }

  private async purgeLegacyFiles(): Promise<void> {
    await Promise.all([
      rm(this.outbox, { force: true }).catch(() => {}),
      rm(this.inbox, { recursive: true, force: true }).catch(() => {}),
      rm(this.sessionPath, { force: true }).catch(() => {}),
    ]);
  }
}
