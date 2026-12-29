import { afterEach, describe, expect, it, vi } from 'vitest';
import type { QueryClient } from '@tanstack/react-query';
import { apiJson } from '@/lib/api/client';
import type { EnginesResponse } from '@/lib/api/types';
import { findDubLanguageMismatch, switchDubTtsEngine } from './dub-engine-compat';

vi.mock('@/lib/api/client', async (load) => ({
  ...(await load<typeof import('@/lib/api/client')>()),
  apiJson: vi.fn(),
}));

afterEach(() => {
  vi.mocked(apiJson).mockReset();
});

function makeEngines(overrides: Partial<EnginesResponse['tts']> = {}): EnginesResponse {
  return {
    tts: {
      active: 'vieneu-v3-turbo',
      env_override: null,
      backends: [
        {
          id: 'vieneu-v3-turbo',
          display_name: 'VieNeu-TTS v3 Turbo (Tiếng Việt 48kHz)',
          available: true,
          reason: null,
          supports_cloning: true,
          routing_status: 'accelerated',
          supported_language_names: ['english', 'vietnamese'],
        },
        {
          id: 'vieneu-v3-d3',
          display_name: 'VieNeu-TTS v3 Turbo d3 (Tiếng Việt)',
          available: true,
          reason: null,
          supports_cloning: true,
          routing_status: 'accelerated',
          supported_language_names: null,
        },
        {
          id: 'omnivoice',
          display_name: 'OmniVoice (k2-fsa/OmniVoice, 600+ languages)',
          available: true,
          reason: null,
          supports_cloning: true,
          routing_status: 'accelerated',
          capabilities: { jobs: ['voice_cloning', 'expressive', 'cpu'] },
          supported_language_names: null,
        },
      ],
      ...overrides,
    },
    asr: { active: null, backends: [] },
    llm: { active: null, backends: [] },
  };
}

describe('findDubLanguageMismatch', () => {
  it('detects unsupported dub language on VieNeu-TTS v3 Turbo and suggests OmniVoice (never another VieNeu engine)', () => {
    const mismatch = findDubLanguageMismatch(makeEngines(), [
      { lang: 'Chinese (Simplified)', code: 'cmn-Hans' },
    ]);
    expect(mismatch).toEqual({
      engineId: 'vieneu-v3-turbo',
      engineName: 'VieNeu-TTS v3 Turbo',
      unsupportedLanguage: 'Chinese (Simplified)',
      fallbackEngine: { id: 'omnivoice', name: 'OmniVoice' },
    });
  });

  it('returns null when the active engine supports the target language', () => {
    expect(
      findDubLanguageMismatch(makeEngines(), [{ lang: 'Vietnamese', code: 'vi' }]),
    ).toBeNull();
    expect(findDubLanguageMismatch(makeEngines(), [{ lang: 'English', code: 'en' }])).toBeNull();
  });

  it('detects per-segment target_lang overrides that the active engine cannot speak', () => {
    const mismatch = findDubLanguageMismatch(
      makeEngines(),
      [{ lang: 'Vietnamese', code: 'vi' }],
      [{ text: '你好世界', start: 0, end: 2, target_lang: 'cmn-Hans' }],
    );
    expect(mismatch?.unsupportedLanguage).toBe('cmn-Hans');
    expect(mismatch?.fallbackEngine?.id).toBe('omnivoice');
  });

  it('omits one-click fallback when env_override is set or fallback license is unaccepted', () => {
    const envBlocked = findDubLanguageMismatch(makeEngines({ env_override: 'vieneu-v3-turbo' }), [
      { lang: 'Chinese (Simplified)', code: 'cmn-Hans' },
    ]);
    expect(envBlocked?.fallbackEngine).toBeNull();

    const base = makeEngines();
    const unaccepted = findDubLanguageMismatch(
      {
        ...base,
        tts: {
          ...base.tts,
          backends: base.tts.backends.map((b) =>
            b.id === 'omnivoice' ? { ...b, license_required: true, license_accepted: false } : b,
          ),
        },
      },
      [{ lang: 'Chinese (Simplified)', code: 'cmn-Hans' }],
    );
    expect(unaccepted?.fallbackEngine).toBeNull();

    const noCloneJob = findDubLanguageMismatch(
      {
        ...base,
        tts: {
          ...base.tts,
          backends: base.tts.backends.map((b) =>
            b.id === 'omnivoice' ? { ...b, capabilities: { jobs: ['expressive', 'cpu'] } } : b,
          ),
        },
      },
      [{ lang: 'Chinese (Simplified)', code: 'cmn-Hans' }],
    );
    expect(noCloneJob?.fallbackEngine).toBeNull();
  });
});

describe('switchDubTtsEngine', () => {
  it('calls POST /engines/select and refreshes engine queries', async () => {
    vi.mocked(apiJson).mockResolvedValueOnce({ family: 'tts', active: 'omnivoice' });
    const invalidateQueries = vi.fn().mockResolvedValue(undefined);
    const refetchQueries = vi.fn().mockResolvedValue(undefined);
    await switchDubTtsEngine(
      { invalidateQueries, refetchQueries } as unknown as QueryClient,
      'omnivoice',
    );
    expect(apiJson).toHaveBeenCalledWith('/engines/select', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ family: 'tts', backend_id: 'omnivoice' }),
    });
    expect(invalidateQueries).toHaveBeenCalledTimes(3);
    expect(refetchQueries).toHaveBeenCalledWith({ queryKey: ['engines'] });
  });
});
