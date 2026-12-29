import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import '@/i18n';
import { DtVietnameseControls } from './dt-vietnamese-controls';

const setCloneSetting = vi.fn();
const saveDtOptions = vi.fn();

vi.mock('@/lib/store/clone-settings', () => ({
  cloneSettingsStore: { state: { text: '' } },
  setCloneSetting: (...args: unknown[]) => setCloneSetting(...args),
}));

vi.mock('@/lib/dt-api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/dt-api')>();
  return {
    ...actual,
    fetchDtEngines: vi.fn().mockResolvedValue({
      active_engine: 'vieneu-v3-turbo',
      engines: [
        { id: 'vieneu-v3-turbo', name: 'VieNeu v3 Turbo', available: true, voices_count: 25 },
        { id: 'vieneu-v3-nano', name: 'VieNeu v3 Nano', available: true, voices_count: 11 },
      ],
    }),
    fetchDtVoices: vi.fn().mockResolvedValue({
      default_voice: 'hai_dang',
      voices: [
        { id: 'hai_dang', name: 'Hải Đăng', region: 'North', engine: 'vieneu-v3-turbo' },
        { id: 'minh_anh', name: 'Minh Anh', region: 'South', engine: 'vieneu-v3-turbo' },
      ],
    }),
    fetchDtOptions: vi.fn().mockResolvedValue({
      math_mode: false,
      content_guard: false,
      denoise_output: false,
      active_voice_id: 'hai_dang',
      nano_steps: 10,
      nano_cfg: 2.0,
      nano_sway: -1.0,
    }),
    fetchDtSfx: vi.fn().mockResolvedValue({
      styles: actual.DT_FALLBACK_STYLES,
      sfx: [
        {
          id: 'whoosh',
          label: 'Whoosh',
          tag: '[sfx:whoosh]',
          builtin: true,
          preview_url: '/api/dt/sfx/whoosh/preview',
        },
      ],
    }),
    saveDtOptions: (...args: unknown[]) => saveDtOptions(...args),
  };
});

function renderControls() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <DtVietnameseControls />
    </QueryClientProvider>,
  );
}

describe('DtVietnameseControls', () => {
  beforeEach(() => {
    setCloneSetting.mockClear();
    saveDtOptions.mockReset();
    saveDtOptions.mockImplementation(async (patch: Record<string, unknown>) => ({
      math_mode: false,
      content_guard: false,
      denoise_output: false,
      active_voice_id: 'hai_dang',
      nano_steps: 10,
      nano_cfg: 2.0,
      nano_sway: -1.0,
      ...patch,
    }));
  });

  it('persists LaTeX math_mode toggle through PUT /api/dt/options', async () => {
    renderControls();
    const mathSwitch = await screen.findByRole('switch', { name: /LaTeX Math/i });
    fireEvent.click(mathSwitch);
    await waitFor(() => {
      expect(saveDtOptions).toHaveBeenCalledWith({ math_mode: true });
    });
  });

  it('opens the expression & SFX popover and inserts a Vietnamese tag into the script', async () => {
    renderControls();
    fireEvent.click(await screen.findByRole('button', { name: /Expressions & SFX/i }));
    const laughBtn = await screen.findByRole('button', { name: '[cười]' });
    fireEvent.click(laughBtn);
    expect(setCloneSetting).toHaveBeenCalledWith('text', '[cười] ');
  });
});
