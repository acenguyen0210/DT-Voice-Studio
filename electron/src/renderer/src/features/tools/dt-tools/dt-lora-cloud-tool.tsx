import { useEffect, useId, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  CheckCircle2Icon,
  CloudIcon,
  CpuIcon,
  LoaderCircleIcon,
  PlayIcon,
  PlusIcon,
  SquareIcon,
  Trash2Icon,
  WifiIcon,
  XCircleIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Badge } from '@/components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { PipelineFailure } from '@/components/pipeline-failure';
import { describeError } from '@/lib/api/client';
import {
  cancelDtLoraJob,
  createDtCustomModel,
  deleteDtCustomModel,
  fetchDtCloudSettings,
  fetchDtCustomModels,
  fetchDtLoraStatus,
  saveDtCloudSettings,
  startDtLoraJob,
  testDtCloudConnection,
  type DtCloudTestResult,
} from '@/lib/dt-api';
import { DtSelect } from './dt-select';

const CUSTOM_MODELS_KEY = ['dt-custom-models'] as const;
const LORA_STATUS_KEY = ['dt-lora-status'] as const;
const CLOUD_SETTINGS_KEY = ['dt-cloud-settings'] as const;

export function DtLoraCloudTool() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const baseId = useId();
  const [error, setError] = useState<string | null>(null);

  // Custom models state
  const [modelName, setModelName] = useState('');
  const [modelSource, setModelSource] = useState('');
  const [sourceType, setSourceType] = useState<'local' | 'huggingface'>('local');
  const [modelBackend, setModelBackend] = useState<'auto' | 'cpu' | 'gpu'>('auto');
  const [hfToken, setHfToken] = useState('');
  const [addingModel, setAddingModel] = useState(false);

  // LoRA training state
  const [runName, setRunName] = useState('vieneu-custom-v1');
  const [dataPath, setDataPath] = useState('');
  const [epochs, setEpochs] = useState('8');
  const [rank, setRank] = useState('16');
  const [alpha, setAlpha] = useState('32');
  const [lr, setLr] = useState('0.0002');
  const [loraTarget, setLoraTarget] = useState<'backbone' | 'all'>('backbone');
  const [mergeAdapter, setMergeAdapter] = useState(true);
  const [gradCheckpoint, setGradCheckpoint] = useState(true);
  const [startingLora, setStartingLora] = useState(false);
  const [cancellingLora, setCancellingLora] = useState(false);

  // Cloud v4 state
  const [cloudKey, setCloudKey] = useState('');
  const [cloudBaseUrl, setCloudBaseUrl] = useState('');
  const [cloudModel, setCloudModel] = useState('vieneu-v4');
  const [savingCloud, setSavingCloud] = useState(false);
  const [testingCloud, setTestingCloud] = useState(false);
  const [cloudTest, setCloudTest] = useState<DtCloudTestResult | null>(null);

  const customModelsQuery = useQuery({
    queryKey: CUSTOM_MODELS_KEY,
    queryFn: ({ signal }) => fetchDtCustomModels(signal),
    retry: false,
  });

  const loraQuery = useQuery({
    queryKey: LORA_STATUS_KEY,
    queryFn: ({ signal }) => fetchDtLoraStatus(signal),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.job?.state === 'running' ? 2500 : false,
  });

  const cloudQuery = useQuery({
    queryKey: CLOUD_SETTINGS_KEY,
    queryFn: ({ signal }) => fetchDtCloudSettings(signal),
    retry: false,
  });

  useEffect(() => {
    if (!cloudQuery.data) return;
    setCloudBaseUrl(cloudQuery.data.base_url || '');
    setCloudModel(cloudQuery.data.model || 'vieneu-v4');
  }, [cloudQuery.data]);

  const customModels = customModelsQuery.data ?? [];
  const loraStatus = loraQuery.data;
  const loraRunning = loraStatus?.job?.state === 'running';

  const handleAddModel = async () => {
    if (!modelName.trim() || !modelSource.trim()) return;
    setAddingModel(true);
    setError(null);
    try {
      await createDtCustomModel({
        name: modelName.trim(),
        source: modelSource.trim(),
        source_type: sourceType,
        backend: modelBackend,
        ...(hfToken.trim() ? { hf_token: hfToken.trim() } : {}),
      });
      setModelName('');
      setModelSource('');
      setHfToken('');
      await queryClient.invalidateQueries({ queryKey: CUSTOM_MODELS_KEY });
      toast.success(t('dt.models.added'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setAddingModel(false);
    }
  };

  const handleDeleteModel = async (slug: string) => {
    setError(null);
    try {
      await deleteDtCustomModel(slug);
      await queryClient.invalidateQueries({ queryKey: CUSTOM_MODELS_KEY });
      toast.success(t('dt.models.deleted'));
    } catch (err) {
      setError(describeError(err));
    }
  };

  const handleStartLora = async () => {
    if (!runName.trim() || !dataPath.trim()) return;
    setStartingLora(true);
    setError(null);
    try {
      await startDtLoraJob({
        run_name: runName.trim(),
        data_path: dataPath.trim(),
        epochs: Math.max(0.5, Math.min(50, Number.parseFloat(epochs) || 3)),
        rank: Math.max(4, Math.min(128, Number.parseInt(rank, 10) || 16)),
        alpha: Math.max(4, Math.min(256, Number.parseInt(alpha, 10) || 32)),
        lr: Number.parseFloat(lr) || 0.0002,
        target: loraTarget,
        merge: mergeAdapter,
        grad_checkpoint: gradCheckpoint,
      });
      await queryClient.invalidateQueries({ queryKey: LORA_STATUS_KEY });
      toast.success(t('dt.lora.started'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setStartingLora(false);
    }
  };

  const handleCancelLora = async () => {
    setCancellingLora(true);
    setError(null);
    try {
      await cancelDtLoraJob();
      await queryClient.invalidateQueries({ queryKey: LORA_STATUS_KEY });
      toast.success(t('dt.lora.cancelled'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setCancellingLora(false);
    }
  };

  const handleSaveCloud = async () => {
    setSavingCloud(true);
    setError(null);
    try {
      await saveDtCloudSettings({
        ...(cloudKey.trim() ? { api_key: cloudKey.trim() } : {}),
        base_url: cloudBaseUrl.trim(),
        model: cloudModel.trim(),
      });
      setCloudKey('');
      await queryClient.invalidateQueries({ queryKey: CLOUD_SETTINGS_KEY });
      toast.success(t('dt.cloud.saved'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSavingCloud(false);
    }
  };

  const handleTestCloud = async () => {
    setTestingCloud(true);
    setError(null);
    setCloudTest(null);
    try {
      const res = await testDtCloudConnection();
      setCloudTest(res);
      if (res.ok) toast.success(t('dt.cloud.test_ok'));
      else toast.error(res.detail || t('dt.cloud.test_failed'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setTestingCloud(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5">
      {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

      <Tabs defaultValue="custom" className="space-y-4">
        <TabsList>
          <TabsTrigger value="custom">
            <CpuIcon />
            {t('dt.models.tab_custom')} ({customModels.length})
          </TabsTrigger>
          <TabsTrigger value="lora">{t('dt.models.tab_lora')}</TabsTrigger>
          <TabsTrigger value="cloud">
            <CloudIcon />
            {t('dt.models.tab_cloud')}
          </TabsTrigger>
        </TabsList>

        {/* Custom VieNeu / LoRA Models */}
        <TabsContent value="custom" className="space-y-4">
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="space-y-1">
              <h2 className="text-base font-semibold">{t('dt.models.custom_heading')}</h2>
              <p className="text-sm text-muted-foreground">{t('dt.models.custom_desc')}</p>
            </div>

            <div className="grid gap-3 @min-[36rem]:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-mname`}>{t('dt.models.name_label')}</Label>
                <Input
                  id={`${baseId}-mname`}
                  value={modelName}
                  onChange={(e) => setModelName(e.target.value)}
                  placeholder="VieNeu-LoRA-MyVoice"
                  disabled={addingModel}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{t('dt.models.source_type')}</Label>
                <DtSelect
                  value={sourceType}
                  onChange={(v) => setSourceType(v as 'local' | 'huggingface')}
                  ariaLabel={t('dt.models.source_type')}
                  options={[
                    { value: 'local', label: t('dt.models.source_local') },
                    { value: 'huggingface', label: 'Hugging Face' },
                  ]}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-msrc`}>{t('dt.models.source_label')}</Label>
                <Input
                  id={`${baseId}-msrc`}
                  value={modelSource}
                  onChange={(e) => setModelSource(e.target.value)}
                  placeholder={
                    sourceType === 'local'
                      ? 'C:\\models\\vieneu-lora-merged'
                      : 'org/vieneu-custom-model'
                  }
                  disabled={addingModel}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{t('dt.models.backend_label')}</Label>
                <DtSelect
                  value={modelBackend}
                  onChange={(v) => setModelBackend(v as 'auto' | 'cpu' | 'gpu')}
                  ariaLabel={t('dt.models.backend_label')}
                  options={[
                    { value: 'auto', label: t('dt.models.backend_auto') },
                    { value: 'cpu', label: 'CPU' },
                    { value: 'gpu', label: 'GPU (CUDA)' },
                  ]}
                />
              </div>
              {sourceType === 'huggingface' && (
                <div className="space-y-1.5 @min-[36rem]:col-span-2">
                  <Label htmlFor={`${baseId}-hftoken`}>{t('dt.models.hf_token')}</Label>
                  <Input
                    id={`${baseId}-hftoken`}
                    type="password"
                    value={hfToken}
                    onChange={(e) => setHfToken(e.target.value)}
                    placeholder="hf_..."
                    disabled={addingModel}
                  />
                </div>
              )}
            </div>

            <Button
              type="button"
              disabled={addingModel || !modelName.trim() || !modelSource.trim()}
              onClick={() => void handleAddModel()}
            >
              {addingModel ? <LoaderCircleIcon className="animate-spin" /> : <PlusIcon />}
              {t('dt.models.add_button')}
            </Button>

            <div className="divide-y divide-border/50 rounded-xl border border-border/60">
              {customModels.length === 0 ? (
                <p className="p-4 text-center text-sm text-muted-foreground">
                  {t('dt.models.empty')}
                </p>
              ) : (
                customModels.map((item) => {
                  const key = item.slug || item.id || item.name;
                  return (
                    <div
                      key={key}
                      className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-medium">{item.name}</span>
                          <Badge variant="outline">{item.source_type}</Badge>
                          <Badge variant="secondary">{item.backend}</Badge>
                        </div>
                        <p className="truncate font-mono text-xs text-muted-foreground">
                          {item.source}
                        </p>
                      </div>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        aria-label={t('common.delete')}
                        onClick={() => void handleDeleteModel(key)}
                      >
                        <Trash2Icon />
                      </Button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </TabsContent>

        {/* LoRA Fine-Tuning Studio */}
        <TabsContent value="lora" className="space-y-4">
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <h2 className="text-base font-semibold">{t('dt.lora.heading')}</h2>
                <p className="text-sm text-muted-foreground">{t('dt.lora.desc')}</p>
              </div>
              {loraStatus && (
                <div className="flex flex-wrap gap-1.5">
                  <Badge variant={loraStatus.has_nvidia_gpu ? 'secondary' : 'outline'}>
                    {loraStatus.has_nvidia_gpu ? <CheckCircle2Icon /> : <XCircleIcon />}
                    GPU
                  </Badge>
                  <Badge variant={loraStatus.has_torch ? 'secondary' : 'outline'}>
                    {loraStatus.has_torch ? <CheckCircle2Icon /> : <XCircleIcon />}
                    PyTorch
                  </Badge>
                  <Badge variant={loraStatus.has_peft ? 'secondary' : 'outline'}>
                    {loraStatus.has_peft ? <CheckCircle2Icon /> : <XCircleIcon />}
                    PEFT
                  </Badge>
                </div>
              )}
            </div>

            <div className="grid gap-3 @min-[36rem]:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-run`}>{t('dt.lora.run_name')}</Label>
                <Input
                  id={`${baseId}-run`}
                  value={runName}
                  onChange={(e) => setRunName(e.target.value)}
                  disabled={loraRunning}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-data`}>{t('dt.lora.dataset_path')}</Label>
                <Input
                  id={`${baseId}-data`}
                  value={dataPath}
                  onChange={(e) => setDataPath(e.target.value)}
                  placeholder="C:\\datasets\\my_voice\\dataset.parquet"
                  disabled={loraRunning}
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-epochs`}>{t('dt.lora.epochs')}</Label>
                  <Input
                    id={`${baseId}-epochs`}
                    type="number"
                    min="0.5"
                    max="50"
                    step="0.5"
                    value={epochs}
                    onChange={(e) => setEpochs(e.target.value)}
                    disabled={loraRunning}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-lr`}>{t('dt.lora.learning_rate')}</Label>
                  <Input
                    id={`${baseId}-lr`}
                    value={lr}
                    onChange={(e) => setLr(e.target.value)}
                    disabled={loraRunning}
                  />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-rank`}>{t('dt.lora.rank')}</Label>
                  <Input
                    id={`${baseId}-rank`}
                    type="number"
                    min="4"
                    max="128"
                    value={rank}
                    onChange={(e) => setRank(e.target.value)}
                    disabled={loraRunning}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-alpha`}>{t('dt.lora.alpha')}</Label>
                  <Input
                    id={`${baseId}-alpha`}
                    type="number"
                    min="4"
                    max="256"
                    value={alpha}
                    onChange={(e) => setAlpha(e.target.value)}
                    disabled={loraRunning}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>{t('dt.lora.target')}</Label>
                  <DtSelect
                    value={loraTarget}
                    onChange={(v) => setLoraTarget(v as 'backbone' | 'all')}
                    ariaLabel={t('dt.lora.target')}
                    disabled={loraRunning}
                    options={[
                      { value: 'backbone', label: t('dt.lora.target_backbone') },
                      { value: 'all', label: t('dt.lora.target_all') },
                    ]}
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-5">
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={mergeAdapter}
                  disabled={loraRunning}
                  onCheckedChange={setMergeAdapter}
                />
                <span>{t('dt.lora.auto_merge')}</span>
              </label>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={gradCheckpoint}
                  disabled={loraRunning}
                  onCheckedChange={setGradCheckpoint}
                />
                <span>{t('dt.lora.grad_checkpoint')}</span>
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                disabled={loraRunning || startingLora || !runName.trim() || !dataPath.trim()}
                onClick={() => void handleStartLora()}
              >
                {startingLora || loraRunning ? (
                  <LoaderCircleIcon className="animate-spin" />
                ) : (
                  <PlayIcon />
                )}
                {loraRunning ? t('dt.lora.running') : t('dt.lora.start_button')}
              </Button>
              {loraRunning && (
                <Button
                  type="button"
                  variant="destructive"
                  disabled={cancellingLora}
                  onClick={() => void handleCancelLora()}
                >
                  <SquareIcon />
                  {t('common.cancel')}
                </Button>
              )}
              {loraStatus?.job?.state && (
                <Badge variant="outline">
                  {t('dt.lora.job_state', { state: loraStatus.job.state })}
                </Badge>
              )}
            </div>

            {loraStatus?.job?.error && (
              <PipelineFailure fallback={loraStatus.job.error} />
            )}

            {loraStatus?.job?.logs && loraStatus.job.logs.length > 0 && (
              <pre className="max-h-52 overflow-auto rounded-xl border border-border/60 bg-muted/30 p-3 font-mono text-xs leading-5">
                {loraStatus.job.logs.slice(-60).join('\n')}
              </pre>
            )}

            {loraStatus?.runs && loraStatus.runs.length > 0 && (
              <div className="space-y-2 border-t border-border/50 pt-3">
                <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                  {t('dt.lora.runs_heading')}
                </h3>
                <div className="divide-y divide-border/50 rounded-xl border border-border/60">
                  {loraStatus.runs.map((run) => (
                    <div
                      key={run.run_name}
                      className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
                    >
                      <span className="font-medium">{run.run_name}</span>
                      <div className="flex items-center gap-1.5">
                        {run.has_adapter && <Badge variant="outline">{t('dt.lora.badge_adapter')}</Badge>}
                        {run.has_merged && <Badge variant="secondary">{t('dt.lora.badge_merged')}</Badge>}
                        {run.has_voice && <Badge variant="default">{t('dt.lora.badge_voice')}</Badge>}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </TabsContent>

        {/* Opt-in VieNeu Cloud v4 API */}
        <TabsContent value="cloud" className="space-y-4">
          <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <h2 className="text-base font-semibold">{t('dt.cloud.heading')}</h2>
                <p className="text-sm text-muted-foreground">{t('dt.cloud.desc')}</p>
              </div>
              {cloudQuery.data && (
                <Badge variant={cloudQuery.data.has_api_key ? 'secondary' : 'outline'}>
                  {cloudQuery.data.has_api_key
                    ? t('dt.cloud.configured')
                    : t('dt.cloud.not_configured')}
                </Badge>
              )}
            </div>

            <div className="grid gap-3 @min-[36rem]:grid-cols-2">
              <div className="space-y-1.5 @min-[36rem]:col-span-2">
                <Label htmlFor={`${baseId}-ckey`}>{t('dt.cloud.api_key')}</Label>
                <Input
                  id={`${baseId}-ckey`}
                  type="password"
                  value={cloudKey}
                  onChange={(e) => setCloudKey(e.target.value)}
                  placeholder={
                    cloudQuery.data?.has_api_key
                      ? cloudQuery.data.api_key_masked || '••••••••'
                      : t('dt.cloud.api_key_placeholder')
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-cbase`}>{t('dt.cloud.base_url')}</Label>
                <Input
                  id={`${baseId}-cbase`}
                  value={cloudBaseUrl}
                  onChange={(e) => setCloudBaseUrl(e.target.value)}
                  placeholder="https://api.vieneu.ai/v1"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-cmodel`}>{t('dt.cloud.model')}</Label>
                <Input
                  id={`${baseId}-cmodel`}
                  value={cloudModel}
                  onChange={(e) => setCloudModel(e.target.value)}
                  placeholder="vieneu-v4"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" disabled={savingCloud} onClick={() => void handleSaveCloud()}>
                {savingCloud ? <LoaderCircleIcon className="animate-spin" /> : null}
                {t('common.save')}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={testingCloud}
                onClick={() => void handleTestCloud()}
              >
                {testingCloud ? <LoaderCircleIcon className="animate-spin" /> : <WifiIcon />}
                {t('dt.cloud.test_button')}
              </Button>
            </div>

            {cloudTest && (
              <div className="rounded-xl border border-border/60 bg-muted/25 p-3 text-sm space-y-1">
                <div className="flex items-center gap-2 font-medium">
                  {cloudTest.ok ? (
                    <CheckCircle2Icon className="size-4 text-primary" />
                  ) : (
                    <XCircleIcon className="size-4 text-destructive" />
                  )}
                  <span>
                    {cloudTest.ok
                      ? t('dt.cloud.test_summary', {
                          model: cloudTest.model ?? cloudModel,
                          count: cloudTest.voice_count ?? 0,
                        })
                      : cloudTest.detail || t('dt.cloud.test_failed')}
                  </span>
                </div>
                {cloudTest.sample_voices && cloudTest.sample_voices.length > 0 && (
                  <p className="text-xs text-muted-foreground">
                    {cloudTest.sample_voices.join(', ')}
                  </p>
                )}
              </div>
            )}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
