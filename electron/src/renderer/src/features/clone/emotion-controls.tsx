// @ts-expect-error shared JSX component has no declaration file
import VoiceSelector from '@shared/components/VoiceSelector';
import { useProfiles } from '@/hooks/use-profiles';
import { CaramelControls } from './caramel-controls';
import { useEffect, useId, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { AudioLinesIcon, HeartPulseIcon, PlayIcon, RotateCcwIcon, SquareIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useEngines } from '@/hooks/use-engines';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/popover';
import { Button, buttonVariants } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { engineShortName, expressionCaps } from '@/lib/expression';
import {
  DT_FALLBACK_STYLES,
  DT_NATIVE_EMOTIONS,
  DT_PAUSE_TAGS,
  dtSfxPreviewUrl,
  fetchDtSfx,
  type DtSfxItem,
} from '@/lib/dt-api';
import { insertIntoCloneScript } from './dt-vietnamese-controls';
import { markExpressionTipSeen } from './expression-tip';
import {
  DEFAULT_CLONE_SETTINGS,
  patchCloneSettings,
  setCloneSetting,
  useCloneSettings,
  type CloneSettings,
} from '@/lib/store/clone-settings';
import { cn } from '@/lib/utils';

/** IndexTTS2's documented eight-value emotion order (do not reorder). */
const EMOTIONS = [
  'happy',
  'angry',
  'sad',
  'afraid',
  'disgusted',
  'melancholic',
  'surprised',
  'calm',
] as const;
type EmotionMode = CloneSettings['emotionMode'];

function DeliveryVoice({ disabled }: { disabled: boolean }) {
  const { t } = useTranslation();
  const { emotionProfileId } = useCloneSettings();
  const profiles = useProfiles();
  return (
    <VoiceSelector
      value={emotionProfileId}
      profiles={(profiles.data ?? []).filter(
        (p) => p.ref_audio_path || (p.is_locked && p.locked_audio_path),
      )}
      gallery={false}
      engineDefault={false}
      menuPortal
      disabled={disabled}
      ariaLabel={t('clone.reference_audio')}
      placeholder={t('convert.pick_voice')}
      onChange={(id: string) => setCloneSetting('emotionProfileId', id)}
    />
  );
}

/** Clear all expressive direction without modifying voice or audio quality. */
function resetEmotion() {
  patchCloneSettings({
    emotionMode: DEFAULT_CLONE_SETTINGS.emotionMode,
    emotionProfileId: '',
    emotionText: DEFAULT_CLONE_SETTINGS.emotionText,
    emotionAlpha: DEFAULT_CLONE_SETTINGS.emotionAlpha,
    emotionVector: [...DEFAULT_CLONE_SETTINGS.emotionVector],
  });
}

const DT_VIETNAMESE_ENGINES = new Set([
  'vieneu-v3-turbo',
  'vieneu-v3-d3',
  'vieneu-v3-nano',
  'bambu-breeze',
  'zerotts',
  'vieneu-cloud-v4',
]);

function DtEmotionPanel({
  disabled,
  direction,
  onChangeDirection,
  onInsert,
}: {
  disabled: boolean;
  direction: string;
  onChangeDirection: (next: string) => void;
  onInsert: (tag: string) => void;
}) {
  const { t } = useTranslation();
  const [playingSfxId, setPlayingSfxId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  useEffect(
    () => () => {
      audioRef.current?.pause();
      audioRef.current = null;
    },
    [],
  );
  const sfxQuery = useQuery({
    queryKey: ['dt-sfx'],
    queryFn: ({ signal }) => fetchDtSfx(signal),
    retry: false,
    staleTime: 60_000,
  });
  const styles = sfxQuery.data?.styles?.length ? sfxQuery.data.styles : DT_FALLBACK_STYLES;
  const sfxItems = sfxQuery.data?.sfx ?? [];
  const activeTag = direction.trim();

  const togglePreview = (item: DtSfxItem) => {
    if (playingSfxId === item.id) {
      audioRef.current?.pause();
      audioRef.current = null;
      setPlayingSfxId(null);
      return;
    }
    audioRef.current?.pause();
    const audio = new Audio(dtSfxPreviewUrl(item.preview_url || item.id));
    audioRef.current = audio;
    setPlayingSfxId(item.id);
    audio.onended = () => setPlayingSfxId((prev) => (prev === item.id ? null : prev));
    audio.onerror = () => setPlayingSfxId(null);
    void audio.play().catch(() => setPlayingSfxId(null));
  };

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
          {t('dt.panel.group_styles')}
        </p>
        <div className="flex flex-wrap gap-1.5">
          <Button
            type="button"
            size="xs"
            variant={!activeTag ? 'default' : 'outline'}
            disabled={disabled}
            onClick={() => onChangeDirection('')}
          >
            {t('cloneEmotion.off')}
          </Button>
          {styles.map((style) => {
            const selected = activeTag === style.tag;
            return (
              <Button
                key={style.id}
                type="button"
                size="xs"
                variant={selected ? 'default' : 'secondary'}
                disabled={disabled}
                aria-pressed={selected}
                onClick={() => onChangeDirection(selected ? '' : style.tag)}
              >
                {'labelKey' in style && typeof style.labelKey === 'string'
                  ? t(style.labelKey, { defaultValue: style.label })
                  : style.label}
              </Button>
            );
          })}
        </div>
      </div>

      <div className="space-y-1.5 border-t border-border/60 pt-2.5">
        <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
          {t('dt.panel.group_emotions_pauses')}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {DT_NATIVE_EMOTIONS.map((item) => (
            <Button
              key={item.id}
              type="button"
              size="xs"
              variant="outline"
              disabled={disabled}
              onClick={() => onInsert(item.tag)}
            >
              {t(item.labelKey)}
            </Button>
          ))}
          {DT_PAUSE_TAGS.map((pause) => (
            <Button
              key={pause.id}
              type="button"
              size="xs"
              variant="outline"
              disabled={disabled}
              onClick={() => onInsert(pause.tag)}
            >
              {pause.tag}
            </Button>
          ))}
        </div>
      </div>

      {sfxItems.length > 0 && (
        <div className="space-y-1.5 border-t border-border/60 pt-2.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
            {t('dt.panel.group_sfx')}
          </p>
          <div className="grid max-h-40 grid-cols-2 gap-1.5 overflow-y-auto pr-1">
            {sfxItems.map((item) => (
              <div
                key={item.id}
                className="flex min-w-0 items-center gap-1 rounded-md border border-border/60 bg-background/60 px-1.5 py-1"
              >
                <button
                  type="button"
                  aria-label={
                    playingSfxId === item.id
                      ? t('dt.sfx.stop_preview')
                      : t('dt.sfx.play_preview')
                  }
                  onClick={() => togglePreview(item)}
                  className="inline-flex size-5 shrink-0 items-center justify-center rounded hover:bg-muted"
                >
                  {playingSfxId === item.id ? (
                    <SquareIcon className="size-3" />
                  ) : (
                    <PlayIcon className="size-3" />
                  )}
                </button>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onInsert(item.tag)}
                  className="min-w-0 flex-1 truncate text-left text-xs hover:text-primary"
                >
                  {item.label}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * Per-take emotion for cloning (not Voice Design), always on the composer so
 * it can be found (#3422). The panel follows the engine: DT Vietnamese engines'
 * 10 styles + native emotions + SFX, IndexTTS2's graded controls, a written
 * direction where `instruct` steers delivery, otherwise an explanation.
 */
export function EmotionControls({ disabled = false }: { disabled?: boolean }) {
  const { t } = useTranslation();
  const { activeTts } = useEngines();
  const settings = useCloneSettings();
  const [open, setOpen] = useState(false);
  const id = useId();
  const caps = expressionCaps(activeTts);
  const isDtVietnamese = Boolean(activeTts?.id && DT_VIETNAMESE_ENGINES.has(activeTts.id));
  if (activeTts?.id === 'caramel-2' && caps.emotion === 'preset')
    return <CaramelControls disabled={disabled} />;
  const engine = engineShortName(activeTts) || t('engineSidebar.tts');
  const active = isDtVietnamese
    ? settings.direction.trim() !== ''
    : caps.emotion === 'graded'
      ? settings.emotionMode !== 'none'
      : caps.emotion === 'direction' && settings.direction.trim() !== '';

  const modes: { mode: EmotionMode; label: string }[] = [
    { mode: 'none', label: t('cloneEmotion.off') },
    { mode: 'text', label: t('cloneEmotion.text') },
    { mode: 'vector', label: t('cloneEmotion.vector') },
    { mode: 'audio', label: t('clone.reference_audio') },
  ];

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) markExpressionTipSeen();
      }}
    >
      <PopoverTrigger
        aria-label={t('cloneEmotion.title')}
        className={cn(
          buttonVariants({ variant: 'ghost', size: 'lg' }),
          'relative px-2.5 text-muted-foreground hover:text-foreground data-popup-open:bg-secondary data-popup-open:text-foreground',
        )}
      >
        <HeartPulseIcon aria-hidden="true" />
        <span className="hidden @min-[640px]/composer:inline">{t('cloneEmotion.title')}</span>
        {active && (
          <span
            className="absolute top-1 right-1 size-1.5 rounded-full bg-primary"
            aria-hidden="true"
          />
        )}
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        sideOffset={10}
        aria-labelledby={id}
        className="flex max-h-[min(560px,var(--available-height))] w-[min(420px,calc(100vw-32px))] flex-col p-0"
      >
        <header className="flex shrink-0 items-center justify-between px-4 pt-3 pb-2">
          <h3 id={id} className="text-sm font-semibold">
            {t('cloneEmotion.title')}
          </h3>
          {(isDtVietnamese || caps.emotion !== 'none') && (
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              disabled={disabled}
              aria-label={t('audiobook.reset')}
              onClick={() =>
                !isDtVietnamese && caps.emotion === 'graded'
                  ? resetEmotion()
                  : setCloneSetting('direction', '')
              }
            >
              <RotateCcwIcon aria-hidden="true" />
            </Button>
          )}
        </header>
        <div className="min-h-0 space-y-3 overflow-y-auto px-4 pb-4">
          {isDtVietnamese ? (
            <DtEmotionPanel
              disabled={disabled}
              direction={settings.direction}
              onChangeDirection={(next) => setCloneSetting('direction', next)}
              onInsert={(tag) => {
                insertIntoCloneScript(tag);
                setOpen(false);
              }}
            />
          ) : (
            <>
              {caps.emotion === 'direction' && (
            <div className="space-y-2">
              <label htmlFor={id + '-direction'} className="block text-xs font-medium">
                {t('expression.direction_label')}
              </label>
              <textarea
                id={id + '-direction'}
                className="min-h-20 w-full resize-y rounded-lg border border-input bg-background/60 p-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                maxLength={500}
                value={settings.direction}
                disabled={disabled}
                placeholder={t('expression.direction_ph')}
                aria-describedby={id + '-direction-help'}
                onChange={(event) => setCloneSetting('direction', event.target.value)}
              />
              <p id={id + '-direction-help'} className="text-xs text-muted-foreground">
                {t('expression.direction_help', { engine })}
              </p>
            </div>
          )}
          {caps.emotion === 'none' && (
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">
                {t('expression.unsupported', { engine })}
              </p>
              <Button
                variant="outline"
                size="sm"
                nativeButton={false}
                render={<Link to="/settings/models/$family" params={{ family: 'tts' }} />}
              >
                <AudioLinesIcon />
                {t('engineSidebar.tts')} · {t('modelSettings.models')}
              </Button>
            </div>
          )}
          {caps.emotion !== 'graded' && caps.tags.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {t('expression.tags_hint', { engine, example: caps.tags[0] })}
            </p>
          )}
          {caps.emotion === 'graded' && (
            <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted/40 p-1">
              {modes.map(({ mode, label }) => (
                <Button
                  key={mode}
                  type="button"
                  size="sm"
                  variant={settings.emotionMode === mode ? 'secondary' : 'ghost'}
                  disabled={disabled}
                  aria-pressed={settings.emotionMode === mode}
                  onClick={() => setCloneSetting('emotionMode', mode)}
                >
                  {label}
                </Button>
              ))}
            </div>
          )}
          {caps.emotion === 'graded' &&
            (settings.emotionMode === 'text' || settings.emotionMode === 'audio') && (
              <div className="space-y-3">
                {settings.emotionMode === 'audio' ? (
                  <DeliveryVoice disabled={disabled} />
                ) : (
                  <>
                    <label htmlFor={id + '-text'} className="block text-xs font-medium">
                      {t('audiobook.emotion_text')}
                    </label>
                    <textarea
                      id={id + '-text'}
                      className="min-h-20 w-full resize-y rounded-lg border border-input bg-background/60 p-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      maxLength={500}
                      value={settings.emotionText}
                      disabled={disabled}
                      placeholder={t('audiobook.emotion_text_ph')}
                      onChange={(event) => setCloneSetting('emotionText', event.target.value)}
                    />
                  </>
                )}
                <div className="space-y-2">
                  <div className="flex justify-between gap-2 text-xs">
                    <span id={id + '-strength'} className="font-medium">
                      {t('audiobook.emotion_alpha')}
                    </span>
                    <output className="tabular-nums">{settings.emotionAlpha.toFixed(2)}</output>
                  </div>
                  <Slider
                    thumbProps={{ 'aria-labelledby': id + '-strength' }}
                    min={0}
                    max={0.6}
                    step={0.05}
                    value={[settings.emotionAlpha]}
                    disabled={disabled}
                    onValueChange={(v) =>
                      setCloneSetting('emotionAlpha', Array.isArray(v) ? v[0] : v)
                    }
                  />
                </div>
              </div>
            )}
          {caps.emotion === 'graded' && settings.emotionMode === 'vector' && (
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">{t('audiobook.emotion_help')}</p>
              <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                {EMOTIONS.map((emotion, index) => (
                  <div key={emotion} className="space-y-1.5">
                    <div className="flex justify-between gap-2 text-xs">
                      <span id={id + '-' + emotion} className="font-medium">
                        {t('cloneEmotion.' + emotion)}
                      </span>
                      <output className="tabular-nums">
                        {(settings.emotionVector[index] ?? 0).toFixed(2)}
                      </output>
                    </div>
                    <Slider
                      thumbProps={{ 'aria-labelledby': id + '-' + emotion }}
                      min={0}
                      max={1}
                      step={0.05}
                      value={[settings.emotionVector[index] ?? 0]}
                      disabled={disabled}
                      onValueChange={(value) => {
                        const next = [...settings.emotionVector];
                        next[index] = Array.isArray(value) ? value[0] : value;
                        setCloneSetting('emotionVector', next);
                      }}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}
            </>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
