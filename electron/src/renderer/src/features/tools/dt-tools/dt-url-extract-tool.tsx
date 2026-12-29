import { useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  BookOpenIcon,
  CheckIcon,
  CopyIcon,
  GlobeIcon,
  LoaderCircleIcon,
  MicIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { PipelineFailure } from '@/components/pipeline-failure';
import { describeError } from '@/lib/api/client';
import { extractDtUrl } from '@/lib/dt-api';
import { setCloneSetting } from '@/lib/store/clone-settings';
import { blankLongformDraft, replaceLongformDraft } from '@/features/longform/longform-session';
import { runRendererTask } from '@/lib/global-error-recovery';

export function DtUrlExtractTool() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const urlId = useId();

  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [truncated, setTruncated] = useState(false);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    },
    [],
  );

  const handleExtract = async () => {
    if (!url.trim() || busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setError(null);
    try {
      const res = await extractDtUrl(url.trim(), controller.signal);
      if (!controller.signal.aborted) {
        setTitle(res.title ?? '');
        setText(res.text ?? '');
        setTruncated(Boolean(res.truncated));
        toast.success(t('dt.url.extract_success'));
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(describeError(err));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!text.trim()) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      toast.success(t('dt.url.copied'));
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error(t('dt.common.copy_failed'));
    }
  };

  const handleSendToTts = () => {
    if (!text.trim()) return;
    setCloneSetting('text', text.trim());
    toast.success(t('dt.url.sent_to_tts'));
    runRendererTask('Open TTS studio with extracted article', () => navigate({ to: '/clone' }));
  };

  const handleSendToStories = () => {
    if (!text.trim()) return;
    const paragraphs = text
      .trim()
      .split(/\n{2,}/)
      .map((chunk) => chunk.trim())
      .filter(Boolean);
    const lines = (paragraphs.length ? paragraphs : [text.trim()]).map((paragraph, idx) => ({
      id: `url-line-${Date.now()}-${idx}`,
      text: paragraph,
      profileId: null,
    }));
    const draft = {
      ...blankLongformDraft(),
      title: title.trim() || t('dt.url.default_story_title'),
      script: text.trim(),
      lines,
    };
    const ok = replaceLongformDraft('stories', draft);
    if (!ok) {
      toast.error(t('dt.url.stories_busy'));
      return;
    }
    toast.success(t('dt.url.sent_to_stories'));
    runRendererTask('Open Stories with extracted article', () => navigate({ to: '/stories' }));
  };

  return (
    <form
      className="mx-auto w-full max-w-3xl studio-panel space-y-5 p-4 @min-[36rem]:p-6"
      onSubmit={(e) => {
        e.preventDefault();
        void handleExtract();
      }}
    >
      <div className="space-y-1">
        <h2 className="text-base font-semibold">{t('dt.url.heading')}</h2>
        <p className="text-sm text-muted-foreground">{t('dt.url.desc')}</p>
      </div>

      <div className="space-y-2">
        <Label htmlFor={urlId}>{t('dt.url.input_label')}</Label>
        <div className="flex flex-wrap gap-2">
          <Input
            id={urlId}
            type="url"
            className="min-w-0 flex-1"
            value={url}
            disabled={busy}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/article"
          />
          <Button type="submit" disabled={busy || !url.trim()}>
            {busy ? <LoaderCircleIcon className="animate-spin" /> : <GlobeIcon />}
            {busy ? t('common.loading') : t('dt.url.extract_button')}
          </Button>
        </div>
      </div>

      {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

      {text && (
        <div className="space-y-3 border-t border-border/60 pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0 flex-1">
              {title && <h3 className="truncate text-sm font-semibold">{title}</h3>}
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <Badge variant="outline">
                  {t('dt.url.char_count', { count: text.length })}
                </Badge>
                {truncated && <Badge variant="secondary">{t('dt.url.truncated')}</Badge>}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button type="button" variant="outline" size="sm" onClick={() => void handleCopy()}>
                {copied ? <CheckIcon /> : <CopyIcon />}
                {t('dt.url.copy')}
              </Button>
              <Button type="button" size="sm" onClick={handleSendToTts}>
                <MicIcon />
                {t('dt.url.send_tts')}
              </Button>
              <Button type="button" variant="secondary" size="sm" onClick={handleSendToStories}>
                <BookOpenIcon />
                {t('dt.url.send_stories')}
              </Button>
            </div>
          </div>

          <Textarea
            rows={12}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-label={t('dt.url.extracted_text')}
          />
        </div>
      )}
    </form>
  );
}
