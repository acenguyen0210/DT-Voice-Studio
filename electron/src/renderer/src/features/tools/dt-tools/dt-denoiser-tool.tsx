import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  CheckCircle2Icon,
  DownloadIcon,
  LoaderCircleIcon,
  SparklesIcon,
  XCircleIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PipelineFailure } from '@/components/pipeline-failure';
import { WaveformPlayer } from '@/components/waveform-player';
import { describeError } from '@/lib/api/client';
import { revokeObjectUrl } from '@/lib/audio/object-url';
import {
  denoiseDtAudio,
  fetchDtDenoiseStatus,
  triggerBlobDownload,
} from '@/lib/dt-api';
import { MediaInput } from '../media-input';

export function DtDenoiserTool() {
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const [originalUrl, setOriginalUrl] = useState<string | null>(null);
  const [cleanedBlob, setCleanedBlob] = useState<Blob | null>(null);
  const [cleanedUrl, setCleanedUrl] = useState<string | null>(null);
  const [meta, setMeta] = useState<{ duration: number; sampleRate: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!file) {
      setOriginalUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setOriginalUrl(url);
    return () => revokeObjectUrl(url);
  }, [file]);

  useEffect(() => {
    if (!cleanedBlob) {
      setCleanedUrl(null);
      return;
    }
    const url = URL.createObjectURL(cleanedBlob);
    setCleanedUrl(url);
    return () => revokeObjectUrl(url);
  }, [cleanedBlob]);

  const statusQuery = useQuery({
    queryKey: ['dt-denoise-status'],
    queryFn: ({ signal }) => fetchDtDenoiseStatus(signal),
    retry: false,
  });

  const status = statusQuery.data;
  const ready = status ? (status.available ?? status.ready ?? false) : true;

  const handleDenoise = async () => {
    if (!file || busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setError(null);
    setCleanedBlob(null);
    setMeta(null);
    try {
      const res = await denoiseDtAudio(file, controller.signal);
      if (!controller.signal.aborted) {
        setCleanedBlob(res.blob);
        setMeta({ duration: res.durationSeconds, sampleRate: res.sampleRate });
        toast.success(t('dt.denoiser.done'));
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(describeError(err));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  };

  const downloadName = file
    ? `${file.name.replace(/\.[^.]+$/, '')}-denoised-44k.wav`
    : 'dt-denoised-44k.wav';

  return (
    <div className="mx-auto w-full max-w-3xl studio-panel space-y-5 p-4 @min-[36rem]:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{t('dt.denoiser.heading')}</h2>
          <p className="text-sm text-muted-foreground">{t('dt.denoiser.desc')}</p>
        </div>
        {status && (
          <Badge variant={ready ? 'secondary' : 'destructive'}>
            {ready ? <CheckCircle2Icon /> : <XCircleIcon />}
            {ready
              ? t('dt.denoiser.status_ready', { rate: status.sample_rate ?? 44100 })
              : t('dt.denoiser.status_unavailable')}
          </Badge>
        )}
      </div>

      {status && !ready && status.reason && (
        <PipelineFailure fallback={status.reason} />
      )}

      <MediaInput
        label={t('dt.denoiser.upload_label')}
        hint={t('dt.denoiser.upload_hint')}
        file={file}
        disabled={busy}
        onFile={(next) => {
          setFile(next);
          setCleanedBlob(null);
          setMeta(null);
          setError(null);
        }}
      />

      {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          disabled={!file || busy || !ready}
          onClick={() => void handleDenoise()}
        >
          {busy ? <LoaderCircleIcon className="animate-spin" /> : <SparklesIcon />}
          {busy ? t('dt.denoiser.processing') : t('dt.denoiser.run_button')}
        </Button>
        {busy && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              abortRef.current?.abort();
              setBusy(false);
            }}
          >
            {t('common.cancel')}
          </Button>
        )}
      </div>

      {(originalUrl || cleanedUrl) && (
        <div className="space-y-4 border-t border-border/60 pt-4">
          {originalUrl && (
            <section className="space-y-2" aria-label={t('dt.denoiser.before_label')}>
              <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                {t('dt.denoiser.before_label')}
              </h3>
              <WaveformPlayer src={originalUrl} source="dt-denoise-before" height={36} continueAs={false} />
            </section>
          )}
          {cleanedUrl && cleanedBlob && (
            <section className="space-y-2" aria-label={t('dt.denoiser.after_label')}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h3 className="text-xs font-medium uppercase tracking-wide text-primary">
                    {t('dt.denoiser.after_label')}
                  </h3>
                  {meta && (
                    <Badge variant="outline">
                      {meta.sampleRate} Hz
                      {meta.duration > 0 ? ` · ${meta.duration.toFixed(1)}s` : ''}
                    </Badge>
                  )}
                </div>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => triggerBlobDownload(cleanedBlob, downloadName)}
                >
                  <DownloadIcon />
                  {t('clone.download')}
                </Button>
              </div>
              <WaveformPlayer src={cleanedUrl} source="dt-denoise-after" height={40} continueAs={false} />
            </section>
          )}
        </div>
      )}
    </div>
  );
}
