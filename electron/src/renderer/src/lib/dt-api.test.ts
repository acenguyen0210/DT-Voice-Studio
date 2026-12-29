import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  denoiseDtAudio,
  dtLectureImageUrl,
  dtLectureVideoUrl,
  dtSfxPreviewUrl,
  extractDtUrl,
  fetchDtEngines,
  fetchDtOptions,
  fetchDtVoices,
  saveDtOptions,
} from './dt-api';

vi.mock('@/lib/api/client', () => ({
  apiPath: (path: string) => `/api${path}`,
  apiJson: vi.fn(),
  apiFetch: vi.fn(),
}));

import { apiFetch, apiJson } from '@/lib/api/client';

const mockApiJson = vi.mocked(apiJson);
const mockApiFetch = vi.mocked(apiFetch);

afterEach(() => {
  mockApiJson.mockReset();
  mockApiFetch.mockReset();
});

describe('dt-api client', () => {
  it('calls /api/dt/engines and /api/dt/voices with query encoding', async () => {
    mockApiJson.mockResolvedValueOnce({ engines: [], active_engine: 'vieneu-v3-turbo' });
    await fetchDtEngines();
    expect(mockApiJson).toHaveBeenCalledWith('/api/dt/engines', { signal: undefined });

    mockApiJson.mockResolvedValueOnce({ voices: [], default_voice: 'hai_dang' });
    await fetchDtVoices('vieneu-v3-turbo');
    expect(mockApiJson).toHaveBeenCalledWith('/api/dt/voices?engine=vieneu-v3-turbo', {
      signal: undefined,
    });
  });

  it('fetches and saves /api/dt/options', async () => {
    mockApiJson.mockResolvedValueOnce({
      math_mode: true,
      content_guard: false,
      denoise_output: false,
      active_voice_id: 'hai_dang',
      nano_steps: 10,
      nano_cfg: 2.0,
      nano_sway: -1.0,
    });
    const opts = await fetchDtOptions();
    expect(opts.math_mode).toBe(true);

    mockApiJson.mockResolvedValueOnce({ ...opts, content_guard: true });
    await saveDtOptions({ content_guard: true });
    expect(mockApiJson).toHaveBeenLastCalledWith('/api/dt/options', {
      method: 'PUT',
      body: JSON.stringify({ content_guard: true }),
    });
  });

  it('extracts URL content via POST /api/dt/url/extract', async () => {
    mockApiJson.mockResolvedValueOnce({ title: 'Demo', text: 'Hello', chars: 5 });
    const result = await extractDtUrl('https://example.com/news');
    expect(result.title).toBe('Demo');
    expect(mockApiJson).toHaveBeenCalledWith('/api/dt/url/extract', {
      method: 'POST',
      body: JSON.stringify({ url: 'https://example.com/news' }),
      signal: undefined,
    });
  });

  it('uploads audio to POST /api/dt/denoise and parses headers', async () => {
    const fakeBlob = new Blob(['wav'], { type: 'audio/wav' });
    mockApiFetch.mockResolvedValueOnce({
      headers: new Headers({ 'X-Duration-Seconds': '3.5', 'X-Sample-Rate': '44100' }),
      blob: () => Promise.resolve(fakeBlob),
    } as unknown as Response);

    const file = new File(['abc'], 'noisy.wav', { type: 'audio/wav' });
    const result = await denoiseDtAudio(file);
    expect(result.sampleRate).toBe(44100);
    expect(result.durationSeconds).toBe(3.5);
    expect(result.blob).toBe(fakeBlob);
  });

  it('builds and normalizes media URLs through apiPath', () => {
    expect(dtSfxPreviewUrl('whoosh')).toBe('/api/api/dt/sfx/whoosh/preview');
    expect(dtSfxPreviewUrl('/api/sfx/ting/preview')).toBe('/api/api/dt/sfx/ting/preview');
    expect(dtSfxPreviewUrl('/api/dt/sfx/ting/preview')).toBe('/api/api/dt/sfx/ting/preview');
    expect(dtLectureVideoUrl('vid123')).toBe('/api/api/dt/lecture/videos/vid123');
    expect(dtLectureVideoUrl('/api/lecture/videos/vid123')).toBe('/api/api/dt/lecture/videos/vid123');
    expect(dtLectureImageUrl('img456')).toBe('/api/api/dt/lecture/images/img456');
    expect(dtLectureImageUrl('/api/lecture/images/img456')).toBe('/api/api/dt/lecture/images/img456');
  });
});
