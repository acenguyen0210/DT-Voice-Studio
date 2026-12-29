import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { CheckIcon, SearchIcon, SparklesIcon } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { ProfileAvatar } from '@/components/profile-avatar';
import { describeError } from '@/lib/api/client';
import { queryKeys } from '@/lib/query';
import {
  fetchDtEngines,
  fetchDtVoices,
  saveDtOptions,
  setDtActiveEngine,
  type DtVoiceInfo,
} from '@/lib/dt-api';
import { useEngines } from '@/hooks/use-engines';
import { patchCloneSettings, useCloneSetting } from '@/lib/store/clone-settings';
import { clearReference } from '@/lib/store/reference';
import { foldVietnamese } from './profile-search';
import { cn } from '@/lib/utils';

const ENGINE_TABS = [
  { id: 'vieneu-v3-turbo', labelKey: 'dt.panel.engine_turbo', fallbackCount: 25 },
  { id: 'vieneu-v3-nano', labelKey: 'dt.panel.engine_nano', fallbackCount: 11 },
  { id: 'bambu-breeze', labelKey: 'dt.panel.engine_bambu', fallbackCount: 10 },
  { id: 'zerotts', labelKey: 'dt.panel.engine_zerotts', fallbackCount: 8 },
] as const;

type GenderFilter = 'all' | 'male' | 'female';

function normalizeGender(raw?: string | null): 'male' | 'female' | '' {
  const v = (raw ?? '').trim().toLowerCase();
  if (v === 'male' || v === 'nam' || v === 'm') return 'male';
  if (v === 'female' || v === 'nữ' || v === 'nu' || v === 'f') return 'female';
  return '';
}

export function DtPresetVoicesLibrary({
  onSelectVoice,
  compact = false,
  externalQuery,
}: {
  onSelectVoice?: (voice: DtVoiceInfo, engineId: string) => void;
  compact?: boolean;
  externalQuery?: string;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { activeTts } = useEngines();
  const selectedProfileId = useCloneSetting('selectedProfileId');
  const currentPresetVoice = useCloneSetting('presetVoice');

  const initialEngine =
    activeTts?.id && ENGINE_TABS.some((tab) => tab.id === activeTts.id)
      ? activeTts.id
      : 'vieneu-v3-turbo';
  const [engineId, setEngineId] = useState<string>(initialEngine);
  const [gender, setGender] = useState<GenderFilter>('all');
  const [localQuery, setLocalQuery] = useState('');
  const [busyVoiceId, setBusyVoiceId] = useState<string | null>(null);
  const effectiveQuery = externalQuery !== undefined ? externalQuery : localQuery;

  const enginesQuery = useQuery({
    queryKey: ['dt-engines'],
    queryFn: ({ signal }) => fetchDtEngines(signal),
    retry: false,
    staleTime: 30_000,
  });

  const voicesQuery = useQuery({
    queryKey: ['dt-voices', engineId],
    queryFn: ({ signal }) => fetchDtVoices(engineId, signal),
    retry: false,
    staleTime: 30_000,
  });

  const voices = voicesQuery.data?.voices ?? [];
  const filteredVoices = useMemo(() => {
    const q = foldVietnamese(effectiveQuery.trim());
    return voices.filter((voice) => {
      if (gender !== 'all' && normalizeGender(voice.gender) !== gender) return false;
      if (!q) return true;
      const gNorm = normalizeGender(voice.gender);
      const genderWords = gNorm === 'male' ? 'nam male' : gNorm === 'female' ? 'nu female' : '';
      const hay = foldVietnamese(
        `${voice.name} ${voice.region ?? ''} ${voice.gender ?? ''} ${genderWords} ${engineId} vi viet tieng viet vietnamese vieneu dt`,
      );
      return hay.includes(q);
    });
  }, [voices, gender, effectiveQuery, engineId]);

  const activePresetMatches = (voice: DtVoiceInfo) => {
    if (selectedProfileId) return false;
    const activeEngine = activeTts?.id === 'vieneu-v3-d3' ? 'vieneu-v3-turbo' : activeTts?.id;
    if (activeEngine && activeEngine !== engineId) return false;
    const effective = currentPresetVoice || voicesQuery.data?.default_voice;
    return effective === voice.id;
  };

  const handleChoose = async (voice: DtVoiceInfo) => {
    setBusyVoiceId(voice.id);
    try {
      const targetEngine =
        engineId === 'vieneu-v3-turbo' && activeTts?.id === 'vieneu-v3-d3'
          ? 'vieneu-v3-d3'
          : engineId;
      if (activeTts?.id !== targetEngine) {
        await setDtActiveEngine(targetEngine);
        await queryClient.invalidateQueries({ queryKey: queryKeys.engines });
      }
      clearReference();
      patchCloneSettings({
        selectedProfileId: null,
        blendProfileId: '',
        presetVoice: voice.id,
      });
      const saved = await saveDtOptions({ active_voice_id: voice.id });
      queryClient.setQueryData(['dt-options'], saved);
      onSelectVoice?.(voice, targetEngine);
    } catch (err) {
      toast.error(describeError(err));
    } finally {
      setBusyVoiceId(null);
    }
  };

  return (
    <section
      data-slot="dt-preset-voices-library"
      className={cn(
        'space-y-3 rounded-2xl border border-border/70 bg-card/40 p-4',
        compact && 'p-3.5',
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <div className="me-auto flex items-center gap-2">
          <SparklesIcon className="size-4 text-primary" />
          <h3 className="text-base font-semibold tracking-tight">{t('dt.voicesLib.title')}</h3>
          <Badge variant="secondary">{filteredVoices.length}</Badge>
        </div>
        {externalQuery === undefined && (
          <div className="relative w-full sm:w-52">
            <SearchIcon className="pointer-events-none absolute start-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={localQuery}
              onChange={(event) => setLocalQuery(event.target.value)}
              aria-label={t('dt.voicesLib.search')}
              placeholder={t('dt.voicesLib.search')}
              className="h-8 ps-8 text-xs"
            />
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-muted/40 p-1 ring-1 ring-inset ring-border/50">
          {ENGINE_TABS.map((tab) => {
            const count =
              enginesQuery.data?.engines?.find((e) => e.id === tab.id)?.voices_count ??
              tab.fallbackCount;
            const selected = engineId === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                aria-pressed={selected}
                onClick={() => setEngineId(tab.id)}
                className={cn(
                  'h-7 rounded-md px-2.5 text-xs font-medium transition-colors',
                  selected
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {t(tab.labelKey)} ({count})
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-0.5 rounded-lg bg-muted/40 p-0.5 ring-1 ring-inset ring-border/50">
          {(['all', 'male', 'female'] as const).map((g) => (
            <button
              key={g}
              type="button"
              aria-pressed={gender === g}
              onClick={() => setGender(g)}
              className={cn(
                'h-7 rounded-md px-2.5 text-xs font-medium transition-colors',
                gender === g
                  ? 'bg-background text-foreground shadow-sm'
                  : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {t(`dt.voicesLib.gender_${g}`)}
            </button>
          ))}
        </div>
      </div>

      {voicesQuery.isPending ? (
        <p className="py-4 text-center text-xs text-muted-foreground">{t('preferences.loading')}</p>
      ) : filteredVoices.length === 0 ? (
        <p className="py-4 text-center text-xs text-muted-foreground">
          {t('preferences.no_matches')}
        </p>
      ) : (
        <div
          className={cn(
            'grid studio-scrollbar gap-2 overflow-y-auto pr-1',
            compact ? 'max-h-72 grid-cols-1 sm:grid-cols-2' : 'max-h-[26rem] grid-cols-1 sm:grid-cols-2 lg:grid-cols-3',
          )}
        >
          {filteredVoices.map((voice) => {
            const current = activePresetMatches(voice);
            const gNorm = normalizeGender(voice.gender);
            const meta = [
              gNorm === 'male'
                ? t('dt.voicesLib.gender_male')
                : gNorm === 'female'
                  ? t('dt.voicesLib.gender_female')
                  : voice.gender,
              voice.region,
            ]
              .filter(Boolean)
              .join(' · ');

            return (
              <button
                key={`${engineId}:${voice.id}`}
                type="button"
                disabled={busyVoiceId !== null}
                aria-current={current || undefined}
                onClick={() => void handleChoose(voice)}
                className={cn(
                  'group flex min-w-0 items-center gap-2.5 rounded-xl border px-3 py-2 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 focus-visible:ring-2 focus-visible:ring-ring',
                  current ? 'border-primary/65 bg-primary/8' : 'border-border/65 bg-background/60',
                )}
              >
                <ProfileAvatar name={voice.name} className="size-8 shrink-0 text-xs" />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5">
                    <span className="truncate text-sm font-semibold">{voice.name}</span>
                    {current && <CheckIcon className="size-3.5 shrink-0 text-primary" />}
                  </span>
                  {meta && <span className="block truncate text-xs text-muted-foreground">{meta}</span>}
                </span>
                <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary group-hover:bg-primary group-hover:text-primary-foreground">
                  {busyVoiceId === voice.id ? '…' : t('dt.voicesLib.use_voice')}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
