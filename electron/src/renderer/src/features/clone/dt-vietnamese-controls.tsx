import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  ChevronDownIcon,
  PlayIcon,
  ShieldCheckIcon,
  SigmaIcon,
  SparklesIcon,
  SquareIcon,
  WandSparklesIcon,
} from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Badge } from '@/components/ui/badge';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/popover';
import { describeError } from '@/lib/api/client';
import {
  DEFAULT_DT_OPTIONS,
  DT_FALLBACK_STYLES,
  DT_NATIVE_EMOTIONS,
  DT_PAUSE_TAGS,
  dtSfxPreviewUrl,
  fetchDtEngines,
  fetchDtOptions,
  fetchDtSfx,
  fetchDtVoices,
  saveDtOptions,
  setDtActiveEngine,
  type DtOptions,
  type DtSfxItem,
} from '@/lib/dt-api';
import { queryKeys } from '@/lib/query';
import {
  cloneSettingsStore,
  patchCloneSettings,
  setCloneSetting,
} from '@/lib/store/clone-settings';
import { clearReference } from '@/lib/store/reference';
import { DtSelect } from '@/features/tools/dt-tools/dt-select';
import { cn } from '@/lib/utils';

const DT_OPTIONS_KEY = ['dt-options'] as const;
const DT_ENGINES_KEY = ['dt-engines'] as const;
const DT_SFX_KEY = ['dt-sfx'] as const;

const VOICE_ENGINE_FILTERS = [
  { value: 'vieneu-v3-turbo', labelKey: 'dt.panel.engine_turbo' },
  { value: 'vieneu-v3-nano', labelKey: 'dt.panel.engine_nano' },
  { value: 'bambu-breeze', labelKey: 'dt.panel.engine_bambu' },
  { value: 'zerotts', labelKey: 'dt.panel.engine_zerotts' },
] as const;

export function insertIntoCloneScript(tag: string) {
  const field = document.querySelector<HTMLTextAreaElement>('[data-clone-script]');
  if (!field) {
    const current = cloneSettingsStore.state.text;
    const spacer = current && !/\s$/.test(current) ? ' ' : '';
    setCloneSetting('text', `${current}${spacer}${tag} `);
    return;
  }
  const before = field.value;
  const start = field.selectionStart ?? before.length;
  const end = field.selectionEnd ?? before.length;
  const prefix = start > 0 && !/\s/.test(before[start - 1] ?? '') ? ' ' : '';
  const suffix = end < before.length && !/\s/.test(before[end] ?? '') ? ' ' : ' ';
  const snippet = `${prefix}${tag}${suffix}`;
  const after = before.slice(0, start) + snippet + before.slice(end);
  field.focus();
  field.setSelectionRange(start, end);
  const native =
    typeof document.execCommand === 'function' &&
    document.execCommand('insertText', false, snippet);
  if (!native) {
    setCloneSetting('text', after);
    requestAnimationFrame(() => {
      field.focus();
      const caret = start + snippet.length;
      field.setSelectionRange(caret, caret);
    });
  } else {
    setCloneSetting('text', field.value);
  }
}

export function DtVietnameseControls({ disabled = false }: { disabled?: boolean }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const [selectedEngine, setSelectedEngine] = useState<string>('vieneu-v3-turbo');
  const userPickedEngineRef = useRef(false);
  const [options, setOptions] = useState<DtOptions>(DEFAULT_DT_OPTIONS);
  const [savingOption, setSavingOption] = useState(false);
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [playingSfxId, setPlayingSfxId] = useState<string | null>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    return () => {
      previewAudioRef.current?.pause();
      previewAudioRef.current = null;
    };
  }, []);

  const enginesQuery = useQuery({
    queryKey: DT_ENGINES_KEY,
    queryFn: ({ signal }) => fetchDtEngines(signal),
    retry: false,
    staleTime: 30_000,
  });

  const optionsQuery = useQuery({
    queryKey: DT_OPTIONS_KEY,
    queryFn: ({ signal }) => fetchDtOptions(signal),
    retry: false,
    staleTime: 10_000,
  });

  const voicesQuery = useQuery({
    queryKey: ['dt-voices', selectedEngine],
    queryFn: ({ signal }) => fetchDtVoices(selectedEngine, signal),
    retry: false,
    staleTime: 30_000,
  });

  const sfxQuery = useQuery({
    queryKey: DT_SFX_KEY,
    queryFn: ({ signal }) => fetchDtSfx(signal),
    retry: false,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (userPickedEngineRef.current) return;
    const active = enginesQuery.data?.active_engine;
    if (!active) return;
    const mapped = active === 'vieneu-v3-d3' ? 'vieneu-v3-turbo' : active;
    if (VOICE_ENGINE_FILTERS.some((item) => item.value === mapped)) {
      setSelectedEngine(mapped);
    }
  }, [enginesQuery.data?.active_engine]);

  useEffect(() => {
    if (optionsQuery.data) {
      setOptions({ ...DEFAULT_DT_OPTIONS, ...optionsQuery.data });
    }
  }, [optionsQuery.data]);

  const voices = voicesQuery.data?.voices ?? [];
  const activeVoiceId =
    options.active_voice_id && voices.some((v) => v.id === options.active_voice_id)
      ? options.active_voice_id
      : (voicesQuery.data?.default_voice ?? voices[0]?.id ?? '');

  const styles = sfxQuery.data?.styles?.length ? sfxQuery.data.styles : DT_FALLBACK_STYLES;
  const sfxItems = sfxQuery.data?.sfx ?? [];

  const updateOption = async (patch: Partial<DtOptions>) => {
    const previous = options;
    const optimistic = { ...options, ...patch };
    setOptions(optimistic);
    if (patch.active_voice_id !== undefined) {
      clearReference();
      patchCloneSettings({
        selectedProfileId: null,
        blendProfileId: '',
        presetVoice: patch.active_voice_id,
      });
    }
    setSavingOption(true);
    try {
      if (
        patch.active_voice_id !== undefined &&
        enginesQuery.data?.active_engine !== selectedEngine &&
        !(
          selectedEngine === 'vieneu-v3-turbo' &&
          enginesQuery.data?.active_engine === 'vieneu-v3-d3'
        )
      ) {
        await setDtActiveEngine(selectedEngine);
        await queryClient.invalidateQueries({ queryKey: queryKeys.engines });
      }
      const saved = await saveDtOptions(patch);
      setOptions({ ...DEFAULT_DT_OPTIONS, ...saved });
      queryClient.setQueryData(DT_OPTIONS_KEY, saved);
    } catch (err) {
      setOptions(previous);
      toast.error(describeError(err));
    } finally {
      setSavingOption(false);
    }
  };

  const toggleSfxPreview = (item: DtSfxItem) => {
    if (playingSfxId === item.id) {
      previewAudioRef.current?.pause();
      previewAudioRef.current = null;
      setPlayingSfxId(null);
      return;
    }
    previewAudioRef.current?.pause();
    const audio = new Audio(dtSfxPreviewUrl(item.preview_url || item.id));
    previewAudioRef.current = audio;
    setPlayingSfxId(item.id);
    audio.onended = () => setPlayingSfxId((prev) => (prev === item.id ? null : prev));
    audio.onerror = () => setPlayingSfxId(null);
    void audio.play().catch(() => setPlayingSfxId(null));
  };

  const handleInsertTag = (tag: string) => {
    insertIntoCloneScript(tag);
    setPopoverOpen(false);
  };

  const engineOptions = VOICE_ENGINE_FILTERS.map((item) => {
    const info = enginesQuery.data?.engines?.find((e) => e.id === item.value);
    const countSuffix = info?.voices_count ? ` (${info.voices_count})` : '';
    return {
      value: item.value,
      label: `${t(item.labelKey)}${countSuffix}`,
    };
  });

  const voiceOptions = voices.map((v) => ({
    value: v.id,
    label: v.region ? `${v.name} · ${v.region}` : v.name,
    searchText: `${v.name} ${v.region ?? ''} ${v.gender ?? ''} ${selectedEngine} vi viet tieng viet vietnamese vieneu dt`,
  }));

  return (
    <section
      aria-label={t('dt.panel.title')}
      className="flex flex-wrap items-center gap-2 rounded-2xl border border-border/60 bg-card/45 px-3 py-2"
    >
      <Badge variant="secondary" className="shrink-0">
        {t('dt.panel.badge')}
      </Badge>

      <div className="w-40 min-w-0 shrink-0">
        <DtSelect
          size="sm"
          value={selectedEngine}
          onChange={(nextEngine) => {
            userPickedEngineRef.current = true;
            setSelectedEngine(nextEngine);
          }}
          options={engineOptions}
          ariaLabel={t('dt.panel.engine_select')}
          disabled={disabled}
          buttonClassName="h-7 rounded-md border border-border/70 bg-background px-2 py-1 text-xs"
        />
      </div>

      <div className="w-48 min-w-0 flex-1 max-w-64">
        <DtSelect
          size="sm"
          value={activeVoiceId}
          onChange={(nextVoice) => void updateOption({ active_voice_id: nextVoice })}
          options={voiceOptions}
          placeholder={t('dt.panel.voice_placeholder')}
          ariaLabel={t('dt.panel.voice_select')}
          disabled={disabled || savingOption || !voiceOptions.length}
          recentsKey="dt.clone.recent-voices"
          buttonClassName="h-7 rounded-md border border-border/70 bg-background px-2 py-1 text-xs"
        />
      </div>

      <Popover open={popoverOpen} onOpenChange={setPopoverOpen}>
        <PopoverTrigger
          disabled={disabled}
          aria-label={t('dt.panel.insert_expression')}
          className={cn(
            buttonVariants({ variant: 'outline', size: 'xs' }),
            'h-7 shrink-0 gap-1 px-2 text-xs',
          )}
        >
          <SparklesIcon className="size-3.5 text-primary" aria-hidden="true" />
          <span>{t('dt.panel.insert_expression')}</span>
          <ChevronDownIcon className="size-3 opacity-70" aria-hidden="true" />
        </PopoverTrigger>
        <PopoverContent
          side="bottom"
          align="start"
          sideOffset={8}
          aria-label={t('dt.panel.insert_expression')}
          className="w-[min(420px,calc(100vw-24px))] max-h-[min(440px,var(--available-height))] overflow-y-auto p-3 space-y-3"
        >
          <div className="space-y-1.5">
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
              {t('dt.panel.group_emotions_pauses')}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {DT_NATIVE_EMOTIONS.map((item) => (
                <Button
                  key={item.id}
                  type="button"
                  variant="secondary"
                  size="xs"
                  onClick={() => handleInsertTag(item.tag)}
                >
                  {item.tag}
                </Button>
              ))}
              {DT_PAUSE_TAGS.map((pause) => (
                <Button
                  key={pause.id}
                  type="button"
                  variant="outline"
                  size="xs"
                  onClick={() => handleInsertTag(pause.tag)}
                >
                  {pause.tag}
                </Button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5 border-t border-border/50 pt-2">
            <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
              {t('dt.panel.group_styles')}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {styles.map((style) => (
                <Button
                  key={style.id}
                  type="button"
                  variant="ghost"
                  size="xs"
                  className="border border-border/60"
                  onClick={() => handleInsertTag(style.tag)}
                >
                  {style.tag}
                </Button>
              ))}
            </div>
          </div>

          {sfxItems.length > 0 && (
            <div className="space-y-1.5 border-t border-border/50 pt-2">
              <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                {t('dt.panel.group_sfx')}
              </p>
              <div className="grid grid-cols-2 gap-1.5">
                {sfxItems.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-1 rounded-md border border-border/60 bg-card/60 px-1.5 py-1"
                  >
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-start text-xs hover:text-primary"
                      title={item.tag}
                      onClick={() => handleInsertTag(item.tag)}
                    >
                      {item.label}
                    </button>
                    <button
                      type="button"
                      className="grid size-5 shrink-0 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
                      aria-label={
                        playingSfxId === item.id
                          ? t('dt.sfx.stop_preview')
                          : t('dt.sfx.play_preview')
                      }
                      onClick={() => toggleSfxPreview(item)}
                    >
                      {playingSfxId === item.id ? (
                        <SquareIcon className="size-2.5" />
                      ) : (
                        <PlayIcon className="size-2.5" />
                      )}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </PopoverContent>
      </Popover>

      <div className="ms-auto flex flex-wrap items-center gap-3">
        <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <SigmaIcon className="size-3.5" aria-hidden="true" />
          <span>{t('dt.options.math_mode_short')}</span>
          <Switch
            size="sm"
            checked={options.math_mode}
            disabled={disabled || savingOption}
            onCheckedChange={(checked) => void updateOption({ math_mode: checked })}
          />
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <ShieldCheckIcon className="size-3.5" aria-hidden="true" />
          <span>{t('dt.options.content_guard')}</span>
          <Switch
            size="sm"
            checked={options.content_guard}
            disabled={disabled || savingOption}
            onCheckedChange={(checked) => void updateOption({ content_guard: checked })}
          />
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <WandSparklesIcon className="size-3.5" aria-hidden="true" />
          <span>{t('dt.options.denoise_output')}</span>
          <Switch
            size="sm"
            checked={options.denoise_output}
            disabled={disabled || savingOption}
            onCheckedChange={(checked) => void updateOption({ denoise_output: checked })}
          />
        </label>
      </div>
    </section>
  );
}
