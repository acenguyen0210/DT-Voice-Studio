import { useEffect, useId, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  CheckIcon,
  CopyIcon,
  LoaderCircleIcon,
  PlayIcon,
  SquareIcon,
  Trash2Icon,
  UploadIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Badge } from '@/components/ui/badge';
import { PipelineFailure } from '@/components/pipeline-failure';
import { describeError } from '@/lib/api/client';
import {
  deleteDtSfx,
  DT_FALLBACK_STYLES,
  DT_NATIVE_EMOTIONS,
  DT_PAUSE_TAGS,
  dtSfxPreviewUrl,
  fetchDtSfx,
  uploadDtSfx,
  type DtSfxItem,
} from '@/lib/dt-api';

const DT_SFX_QUERY_KEY = ['dt-sfx'] as const;

export function DtSfxStylesTool() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const baseId = useId();

  const [copiedTag, setCopiedTag] = useState<string | null>(null);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [customName, setCustomName] = useState('');
  const [customFile, setCustomFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      audioRef.current?.pause();
      audioRef.current = null;
    };
  }, []);

  const sfxQuery = useQuery({
    queryKey: DT_SFX_QUERY_KEY,
    queryFn: ({ signal }) => fetchDtSfx(signal),
    retry: false,
  });

  const styles = sfxQuery.data?.styles?.length ? sfxQuery.data.styles : DT_FALLBACK_STYLES;
  const sfxList = sfxQuery.data?.sfx ?? [];
  const emotionStyles = styles.filter((s) => s.group !== 'space');
  const spaceStyles = styles.filter((s) => s.group === 'space');

  const copyTag = async (tag: string) => {
    try {
      await navigator.clipboard.writeText(tag);
      setCopiedTag(tag);
      toast.success(t('dt.sfx.copied_tag', { tag }));
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(
        () => setCopiedTag((prev) => (prev === tag ? null : prev)),
        1500,
      );
    } catch {
      toast.error(t('dt.common.copy_failed'));
    }
  };

  const togglePreview = (item: DtSfxItem) => {
    if (playingId === item.id) {
      audioRef.current?.pause();
      audioRef.current = null;
      setPlayingId(null);
      return;
    }
    audioRef.current?.pause();
    const audio = new Audio(dtSfxPreviewUrl(item.preview_url || item.id));
    audioRef.current = audio;
    setPlayingId(item.id);
    audio.onended = () => setPlayingId((prev) => (prev === item.id ? null : prev));
    audio.onerror = () => {
      setPlayingId((prev) => (prev === item.id ? null : prev));
      toast.error(t('dt.sfx.preview_failed'));
    };
    void audio.play().catch(() => {
      setPlayingId(null);
      toast.error(t('dt.sfx.preview_failed'));
    });
  };

  const handleUpload = async () => {
    if (!customFile || !customName.trim()) return;
    setUploading(true);
    setError(null);
    try {
      await uploadDtSfx(customFile, customName.trim());
      setCustomName('');
      setCustomFile(null);
      await queryClient.invalidateQueries({ queryKey: DT_SFX_QUERY_KEY });
      toast.success(t('dt.sfx.upload_success'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (item: DtSfxItem) => {
    setDeletingId(item.id);
    setError(null);
    try {
      if (playingId === item.id) {
        audioRef.current?.pause();
        setPlayingId(null);
      }
      await deleteDtSfx(item.id);
      await queryClient.invalidateQueries({ queryKey: DT_SFX_QUERY_KEY });
      toast.success(t('dt.sfx.delete_success'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5">
      {/* Native Emotions + Pauses */}
      <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{t('dt.sfx.emotions_heading')}</h2>
          <p className="text-sm text-muted-foreground">{t('dt.sfx.emotions_desc')}</p>
        </div>

        <div className="flex flex-wrap gap-2">
          {DT_NATIVE_EMOTIONS.map((item) => (
            <Button
              key={item.id}
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void copyTag(item.tag)}
            >
              {copiedTag === item.tag ? <CheckIcon /> : <CopyIcon />}
              <span>{t(item.labelKey)}</span>
              <code className="ms-1 rounded bg-muted px-1.5 py-0.5 text-xs">{item.tag}</code>
            </Button>
          ))}
          {DT_PAUSE_TAGS.map((pause) => (
            <Button
              key={pause.id}
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void copyTag(pause.tag)}
            >
              {copiedTag === pause.tag ? <CheckIcon /> : <CopyIcon />}
              <code>{pause.tag}</code>
            </Button>
          ))}
        </div>
      </div>

      {/* 10 Voice Styles */}
      <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{t('dt.sfx.styles_heading')}</h2>
          <p className="text-sm text-muted-foreground">{t('dt.sfx.styles_desc')}</p>
        </div>

        <div className="space-y-3">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {t('dt.sfx.group_emotion')}
          </p>
          <div className="grid gap-2 @min-[28rem]:grid-cols-2 @min-[42rem]:grid-cols-3">
            {emotionStyles.map((style) => (
              <button
                key={style.id}
                type="button"
                onClick={() => void copyTag(style.tag)}
                className="flex items-center justify-between gap-2 rounded-xl border border-border/70 bg-card/60 px-3 py-2.5 text-start text-sm transition-colors hover:border-primary/50 hover:bg-accent"
              >
                <span className="min-w-0">
                  <span className="block font-medium">
                    {'labelKey' in style && typeof style.labelKey === 'string'
                      ? t(style.labelKey, { defaultValue: style.label })
                      : style.label}
                  </span>
                  <code className="text-xs text-muted-foreground">{style.tag}</code>
                </span>
                {copiedTag === style.tag ? (
                  <CheckIcon className="size-4 shrink-0 text-primary" />
                ) : (
                  <CopyIcon className="size-4 shrink-0 text-muted-foreground" />
                )}
              </button>
            ))}
          </div>

          <p className="pt-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {t('dt.sfx.group_space')}
          </p>
          <div className="grid gap-2 @min-[28rem]:grid-cols-2 @min-[42rem]:grid-cols-3">
            {spaceStyles.map((style) => (
              <button
                key={style.id}
                type="button"
                onClick={() => void copyTag(style.tag)}
                className="flex items-center justify-between gap-2 rounded-xl border border-border/70 bg-card/60 px-3 py-2.5 text-start text-sm transition-colors hover:border-primary/50 hover:bg-accent"
              >
                <span className="min-w-0">
                  <span className="block font-medium">
                    {'labelKey' in style && typeof style.labelKey === 'string'
                      ? t(style.labelKey, { defaultValue: style.label })
                      : style.label}
                  </span>
                  <code className="text-xs text-muted-foreground">{style.tag}</code>
                </span>
                {copiedTag === style.tag ? (
                  <CheckIcon className="size-4 shrink-0 text-primary" />
                ) : (
                  <CopyIcon className="size-4 shrink-0 text-muted-foreground" />
                )}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Builtin & Custom SFX Library */}
      <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{t('dt.sfx.library_heading')}</h2>
          <p className="text-sm text-muted-foreground">{t('dt.sfx.library_desc')}</p>
        </div>

        {sfxQuery.isError && (
          <PipelineFailure
            fallback={describeError(sfxQuery.error)}
            action={
              <Button variant="outline" size="sm" onClick={() => void sfxQuery.refetch()}>
                {t('common.retry')}
              </Button>
            }
          />
        )}
        {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

        <div className="grid gap-2 @min-[34rem]:grid-cols-2">
          {sfxList.map((item) => (
            <div
              key={item.id}
              className="flex items-center gap-2 rounded-xl border border-border/70 bg-card/60 px-3 py-2.5"
            >
              <Button
                type="button"
                variant="secondary"
                size="icon-sm"
                aria-label={
                  playingId === item.id ? t('dt.sfx.stop_preview') : t('dt.sfx.play_preview')
                }
                onClick={() => togglePreview(item)}
              >
                {playingId === item.id ? <SquareIcon /> : <PlayIcon />}
              </Button>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium">{item.label}</span>
                  <Badge variant={item.builtin ? 'outline' : 'secondary'}>
                    {item.builtin ? t('dt.sfx.builtin') : t('dt.sfx.custom')}
                  </Badge>
                </div>
                <code className="text-xs text-muted-foreground">{item.tag}</code>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={t('dt.sfx.copy_tag')}
                title={t('dt.sfx.copy_tag')}
                onClick={() => void copyTag(item.tag)}
              >
                {copiedTag === item.tag ? <CheckIcon /> : <CopyIcon />}
              </Button>
              {!item.builtin && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  disabled={deletingId === item.id}
                  aria-label={t('common.delete')}
                  onClick={() => void handleDelete(item)}
                >
                  {deletingId === item.id ? (
                    <LoaderCircleIcon className="animate-spin" />
                  ) : (
                    <Trash2Icon />
                  )}
                </Button>
              )}
            </div>
          ))}
        </div>

        {/* Upload Custom SFX */}
        <div className="rounded-xl border border-dashed border-border bg-muted/20 p-4 space-y-3">
          <h3 className="text-sm font-semibold">{t('dt.sfx.upload_heading')}</h3>
          <div className="grid gap-3 @min-[36rem]:grid-cols-[1fr_1fr_auto] items-end">
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-sfx-name`}>{t('dt.sfx.upload_name')}</Label>
              <Input
                id={`${baseId}-sfx-name`}
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder={t('dt.sfx.upload_name_placeholder')}
                disabled={uploading}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t('dt.sfx.upload_file')}</Label>
              <input
                ref={fileRef}
                type="file"
                accept="audio/*,.wav,.mp3,.ogg,.flac,.m4a"
                className="sr-only"
                aria-label={t('dt.sfx.upload_file')}
                onChange={(e) => {
                  const file = e.target.files?.[0] ?? null;
                  e.target.value = '';
                  setCustomFile(file);
                  if (file && !customName.trim()) {
                    setCustomName(file.name.replace(/\.[^.]+$/, ''));
                  }
                }}
              />
              <Button
                type="button"
                variant="outline"
                className="w-full justify-start truncate"
                disabled={uploading}
                onClick={() => fileRef.current?.click()}
              >
                <UploadIcon />
                <span className="truncate">
                  {customFile ? customFile.name : t('dt.sfx.choose_audio')}
                </span>
              </Button>
            </div>
            <Button
              type="button"
              disabled={uploading || !customFile || !customName.trim()}
              onClick={() => void handleUpload()}
            >
              {uploading ? <LoaderCircleIcon className="animate-spin" /> : <UploadIcon />}
              {t('dt.sfx.upload_button')}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
