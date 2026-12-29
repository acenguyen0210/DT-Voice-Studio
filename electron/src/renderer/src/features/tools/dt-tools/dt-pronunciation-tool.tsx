import { useId, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  DownloadIcon,
  FlaskConicalIcon,
  LoaderCircleIcon,
  PlusIcon,
  SearchIcon,
  Trash2Icon,
  UploadIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Badge } from '@/components/ui/badge';
import { PipelineFailure } from '@/components/pipeline-failure';
import { describeError } from '@/lib/api/client';
import {
  deleteDtIpa,
  deleteDtPronunciation,
  exportDtPronunciation,
  fetchDtIpa,
  fetchDtPronunciation,
  importDtPronunciation,
  saveDtIpa,
  saveDtPronunciation,
  testDtPronunciation,
  triggerBlobDownload,
  type DtPronunciationTestResult,
} from '@/lib/dt-api';

const PRONUNCIATION_KEY = ['dt-pronunciation'] as const;
const IPA_KEY = ['dt-ipa'] as const;

export function DtPronunciationTool() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const baseId = useId();
  const importRef = useRef<HTMLInputElement>(null);

  // Pronunciation dictionary state
  const [word, setWord] = useState('');
  const [reading, setReading] = useState('');
  const [matchCase, setMatchCase] = useState(false);
  const [filter, setFilter] = useState('');
  const [savingWord, setSavingWord] = useState(false);
  const [importing, setImporting] = useState(false);
  const [exporting, setExporting] = useState(false);

  // Live test state
  const [testText, setTestText] = useState('');
  const [testMathMode, setTestMathMode] = useState(true);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<DtPronunciationTestResult | null>(null);

  // IPA state
  const [ipaWord, setIpaWord] = useState('');
  const [ipaPhoneme, setIpaPhoneme] = useState('');
  const [savingIpa, setSavingIpa] = useState(false);

  const [error, setError] = useState<string | null>(null);

  const pronQuery = useQuery({
    queryKey: PRONUNCIATION_KEY,
    queryFn: ({ signal }) => fetchDtPronunciation(signal),
    retry: false,
  });

  const ipaQuery = useQuery({
    queryKey: IPA_KEY,
    queryFn: ({ signal }) => fetchDtIpa(signal),
    retry: false,
  });

  const entries = pronQuery.data?.entries ?? [];
  const filteredEntries = filter.trim()
    ? entries.filter(
        (e) =>
          e.word.toLowerCase().includes(filter.trim().toLowerCase()) ||
          e.reading.toLowerCase().includes(filter.trim().toLowerCase()),
      )
    : entries;

  const ipaEntries = ipaQuery.data?.entries ?? [];

  const handleAddWord = async () => {
    if (!word.trim() || !reading.trim()) return;
    setSavingWord(true);
    setError(null);
    try {
      await saveDtPronunciation({
        word: word.trim(),
        reading: reading.trim(),
        match_case: matchCase,
      });
      setWord('');
      setReading('');
      await queryClient.invalidateQueries({ queryKey: PRONUNCIATION_KEY });
      toast.success(t('dt.pronunciation.saved'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSavingWord(false);
    }
  };

  const handleDeleteWord = async (target: string) => {
    setError(null);
    try {
      await deleteDtPronunciation(target);
      await queryClient.invalidateQueries({ queryKey: PRONUNCIATION_KEY });
      toast.success(t('dt.pronunciation.deleted'));
    } catch (err) {
      setError(describeError(err));
    }
  };

  const handleTest = async () => {
    if (!testText.trim()) return;
    setTesting(true);
    setError(null);
    try {
      const res = await testDtPronunciation(testText, testMathMode);
      setTestResult(res);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setTesting(false);
    }
  };

  const handleExport = async (format: 'csv' | 'xlsx') => {
    setExporting(true);
    setError(null);
    try {
      const { blob, filename } = await exportDtPronunciation(format);
      triggerBlobDownload(blob, filename);
      toast.success(t('dt.pronunciation.exported'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setExporting(false);
    }
  };

  const handleImport = async (file: File) => {
    setImporting(true);
    setError(null);
    try {
      const res = await importDtPronunciation(file);
      await queryClient.invalidateQueries({ queryKey: PRONUNCIATION_KEY });
      toast.success(
        t('dt.pronunciation.imported', { count: res.imported ?? res.entries?.length ?? 0 }),
      );
    } catch (err) {
      setError(describeError(err));
    } finally {
      setImporting(false);
    }
  };

  const handleAddIpa = async () => {
    if (!ipaWord.trim() || !ipaPhoneme.trim()) return;
    setSavingIpa(true);
    setError(null);
    try {
      await saveDtIpa({ word: ipaWord.trim(), phoneme: ipaPhoneme.trim() });
      setIpaWord('');
      setIpaPhoneme('');
      await queryClient.invalidateQueries({ queryKey: IPA_KEY });
      toast.success(t('dt.pronunciation.ipa_saved'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSavingIpa(false);
    }
  };

  const handleDeleteIpa = async (target: string) => {
    setError(null);
    try {
      await deleteDtIpa(target);
      await queryClient.invalidateQueries({ queryKey: IPA_KEY });
      toast.success(t('dt.pronunciation.deleted'));
    } catch (err) {
      setError(describeError(err));
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5">
      {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

      <Tabs defaultValue="words" className="space-y-4">
        <TabsList>
          <TabsTrigger value="words">
            {t('dt.pronunciation.tab_words')} ({entries.length})
          </TabsTrigger>
          <TabsTrigger value="ipa">
            {t('dt.pronunciation.tab_ipa')} ({ipaEntries.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="words" className="space-y-5">
          {/* Add Word Card */}
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h2 className="text-base font-semibold">{t('dt.pronunciation.words_heading')}</h2>
                <p className="text-sm text-muted-foreground">{t('dt.pronunciation.words_desc')}</p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  ref={importRef}
                  type="file"
                  accept=".csv,.xlsx,.xls"
                  className="sr-only"
                  aria-label={t('dt.pronunciation.import_file')}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = '';
                    if (file) void handleImport(file);
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={importing}
                  onClick={() => importRef.current?.click()}
                >
                  {importing ? <LoaderCircleIcon className="animate-spin" /> : <UploadIcon />}
                  {t('dt.pronunciation.import')}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={exporting}
                  onClick={() => void handleExport('csv')}
                >
                  <DownloadIcon />
                  CSV
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={exporting}
                  onClick={() => void handleExport('xlsx')}
                >
                  <DownloadIcon />
                  XLSX
                </Button>
              </div>
            </div>

            <div className="grid gap-3 @min-[36rem]:grid-cols-[1fr_1fr_auto] items-end">
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-word`}>{t('dt.pronunciation.word_label')}</Label>
                <Input
                  id={`${baseId}-word`}
                  value={word}
                  onChange={(e) => setWord(e.target.value)}
                  placeholder="VieNeu, API, EVN..."
                  disabled={savingWord}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-reading`}>{t('dt.pronunciation.reading_label')}</Label>
                <Input
                  id={`${baseId}-reading`}
                  value={reading}
                  onChange={(e) => setReading(e.target.value)}
                  placeholder={t('dt.pronunciation.reading_placeholder')}
                  disabled={savingWord}
                />
              </div>
              <Button
                type="button"
                disabled={savingWord || !word.trim() || !reading.trim()}
                onClick={() => void handleAddWord()}
              >
                {savingWord ? <LoaderCircleIcon className="animate-spin" /> : <PlusIcon />}
                {t('dt.pronunciation.add_rule')}
              </Button>
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-muted-foreground">
              <Switch checked={matchCase} onCheckedChange={setMatchCase} size="sm" />
              <span>{t('dt.pronunciation.match_case')}</span>
            </label>

            <div className="relative">
              <SearchIcon className="pointer-events-none absolute start-2.5 top-2.5 size-4 text-muted-foreground" />
              <Input
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder={t('common.search')}
                className="ps-8"
              />
            </div>

            <div className="max-h-64 divide-y divide-border/50 overflow-y-auto rounded-xl border border-border/60">
              {filteredEntries.length === 0 ? (
                <p className="p-4 text-center text-sm text-muted-foreground">
                  {t('dt.pronunciation.empty')}
                </p>
              ) : (
                filteredEntries.map((entry) => (
                  <div
                    key={`${entry.word}-${entry.match_case ? 'cs' : 'ci'}`}
                    className="flex items-center justify-between gap-3 px-3 py-2 text-sm"
                  >
                    <div className="min-w-0 flex-1">
                      <span className="font-medium">{entry.word}</span>
                      <span className="mx-2 text-muted-foreground">→</span>
                      <span className="text-muted-foreground">{entry.reading}</span>
                      {entry.match_case && (
                        <Badge variant="outline" className="ms-2">
                          Aa
                        </Badge>
                      )}
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-xs"
                      aria-label={t('common.delete')}
                      onClick={() => void handleDeleteWord(entry.word)}
                    >
                      <Trash2Icon />
                    </Button>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Live Test with math_mode */}
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">{t('dt.pronunciation.test_heading')}</h3>
              <label className="flex items-center gap-2 text-xs">
                <Switch checked={testMathMode} onCheckedChange={setTestMathMode} size="sm" />
                <span>{t('dt.options.math_mode')}</span>
              </label>
            </div>
            <Textarea
              rows={3}
              value={testText}
              onChange={(e) => setTestText(e.target.value)}
              placeholder={t('dt.pronunciation.test_placeholder')}
            />
            <Button
              type="button"
              disabled={testing || !testText.trim()}
              onClick={() => void handleTest()}
            >
              {testing ? <LoaderCircleIcon className="animate-spin" /> : <FlaskConicalIcon />}
              {t('dt.pronunciation.test_button')}
            </Button>

            {testResult && (
              <div className="space-y-2 rounded-xl border border-border/60 bg-muted/25 p-3 text-sm">
                <div>
                  <span className="text-xs font-medium text-muted-foreground">
                    {t('dt.pronunciation.test_output')}
                  </span>
                  <p className="mt-1 whitespace-pre-wrap">
                    {testResult.output ?? testResult.result ?? testResult.text ?? ''}
                  </p>
                </div>
                {testResult.phonemes && (
                  <div className="border-t border-border/50 pt-2">
                    <span className="text-xs font-medium text-muted-foreground">
                      {t('dt.pronunciation.test_phonemes')}
                    </span>
                    <p className="mt-1 font-mono text-xs text-muted-foreground whitespace-pre-wrap">
                      {testResult.phonemes}
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        </TabsContent>

        <TabsContent value="ipa" className="space-y-4">
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="space-y-1">
              <h2 className="text-base font-semibold">{t('dt.pronunciation.ipa_heading')}</h2>
              <p className="text-sm text-muted-foreground">{t('dt.pronunciation.ipa_desc')}</p>
            </div>

            <div className="grid gap-3 @min-[36rem]:grid-cols-[1fr_1fr_auto] items-end">
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-ipaword`}>{t('dt.pronunciation.word_label')}</Label>
                <Input
                  id={`${baseId}-ipaword`}
                  value={ipaWord}
                  onChange={(e) => setIpaWord(e.target.value)}
                  placeholder={t('dt.pronunciation.ipa_word_placeholder')}
                  disabled={savingIpa}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-ipaphoneme`}>{t('dt.pronunciation.ipa_label')}</Label>
                <Input
                  id={`${baseId}-ipaphoneme`}
                  value={ipaPhoneme}
                  onChange={(e) => setIpaPhoneme(e.target.value)}
                  placeholder="ŋwiən4, haː2 noj6"
                  disabled={savingIpa}
                />
              </div>
              <Button
                type="button"
                disabled={savingIpa || !ipaWord.trim() || !ipaPhoneme.trim()}
                onClick={() => void handleAddIpa()}
              >
                {savingIpa ? <LoaderCircleIcon className="animate-spin" /> : <PlusIcon />}
                {t('dt.pronunciation.add_rule')}
              </Button>
            </div>

            <div className="max-h-72 divide-y divide-border/50 overflow-y-auto rounded-xl border border-border/60">
              {ipaEntries.length === 0 ? (
                <p className="p-4 text-center text-sm text-muted-foreground">
                  {t('dt.pronunciation.ipa_empty')}
                </p>
              ) : (
                ipaEntries.map((entry) => (
                  <div
                    key={entry.word}
                    className="flex items-center justify-between gap-3 px-3 py-2 text-sm"
                  >
                    <div className="min-w-0 flex-1">
                      <span className="font-medium">{entry.word}</span>
                      <span className="mx-2 text-muted-foreground">→</span>
                      <code className="rounded bg-muted px-1.5 py-0.5 text-xs">
                        {entry.phoneme}
                      </code>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-xs"
                      aria-label={t('common.delete')}
                      onClick={() => void handleDeleteIpa(entry.word)}
                    >
                      <Trash2Icon />
                    </Button>
                  </div>
                ))
              )}
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
