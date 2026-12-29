import { apiFetch, apiJson, apiPath } from '@/lib/api/client';
import { revokeObjectUrl } from '@/lib/audio/object-url';

// ---------------------------------------------------------------------------
// Types — matched to backend/api/routers/dt_studio.py (/api/dt/*)
// ---------------------------------------------------------------------------

export interface DtEngineInfo {
  id: string;
  name: string;
  available: boolean;
  reason?: string | null;
  sample_rate?: number;
  voices_count?: number;
  loaded?: boolean;
}

export interface DtEnginesResponse {
  engines: DtEngineInfo[];
  active_engine: string | null;
}

export interface DtVoiceInfo {
  id: string;
  name: string;
  gender?: string | null;
  region?: string | null;
  engine: string;
  custom?: boolean;
}

export interface DtVoicesResponse {
  voices: DtVoiceInfo[];
  default_voice?: string | null;
}

export interface DtOptions {
  math_mode: boolean;
  content_guard: boolean;
  denoise_output: boolean;
  active_voice_id: string;
  nano_steps: number;
  nano_cfg: number;
  nano_sway: number;
}

export const DEFAULT_DT_OPTIONS: DtOptions = {
  math_mode: false,
  content_guard: false,
  denoise_output: false,
  active_voice_id: '',
  nano_steps: 10,
  nano_cfg: 2.0,
  nano_sway: -1.0,
};

export interface DtSfxItem {
  id: string;
  label: string;
  tag: string;
  category?: string;
  builtin: boolean;
  preview_url: string;
}

export interface DtVoiceStyle {
  id: string;
  tag: string;
  label: string;
  group: 'emotion' | 'space' | string;
}

export interface DtSfxResponse {
  sfx: DtSfxItem[];
  styles: DtVoiceStyle[];
}

export interface DtPronunciationEntry {
  word: string;
  reading: string;
  match_case?: boolean;
}

export interface DtPronunciationResponse {
  entries: DtPronunciationEntry[];
  defaults?: DtPronunciationEntry[];
  path?: string;
}

export interface DtPronunciationTestResult {
  input?: string;
  output?: string;
  result?: string;
  text?: string;
  original?: string;
  phonemes?: string;
  math_applied?: boolean;
  math_output?: string;
  math_text?: string;
  changed?: boolean;
}

export interface DtIpaEntry {
  word: string;
  phoneme: string;
}

export interface DtIpaResponse {
  entries: DtIpaEntry[];
  path?: string;
}

export interface DtUrlExtractResult {
  title: string | null;
  text: string;
  chars?: number;
  char_count?: number;
  truncated?: boolean;
}

export interface DtDenoiseStatus {
  available: boolean;
  ready?: boolean;
  sample_rate?: number;
  model?: string;
  reason?: string | null;
}

export interface DtDenoiseResult {
  blob: Blob;
  durationSeconds: number;
  sampleRate: number;
}

export type DtLectureTheme =
  | 'teal_studio'
  | 'tech_dark'
  | 'chalkboard'
  | 'academic_light'
  | 'midnight';
export type DtLectureAspect = '16:9' | '9:16';
export type DtLectureProvider = 'offline' | 'openai' | 'gemini';
export type DtLectureAmbience = 'none' | 'rain' | 'brown_noise' | 'ocean';
export type DtLectureLayout = 'slide' | 'full_image' | 'split' | 'quote';
export type DtLectureMotion = 'zoom_in' | 'zoom_out' | 'pan_left' | 'pan_right' | 'static';
export type DtLectureTransition = 'fade' | 'fadeblack' | 'slideleft' | 'wipeleft' | 'none';
export type DtLectureScriptStyle = 'hybrid' | 'full_image' | 'slide';

export interface DtLectureSlide {
  index: number;
  title: string;
  text: string;
  bullets?: string[];
  formula?: string;
  layout?: DtLectureLayout;
  motion?: DtLectureMotion;
  image_id?: string | null;
  image_prompt?: string;
  show_title_overlay?: boolean;
}

export interface DtLectureAiSettings {
  provider: DtLectureProvider;
  api_key_masked?: string;
  has_api_key?: boolean;
  base_url?: string;
  text_model?: string;
  image_model?: string;
}

export interface DtLectureSlideTiming {
  index: number;
  title: string;
  start: number;
  end: number;
}

export interface DtLectureVideoResult {
  video_id: string;
  video_url: string;
  srt_url?: string;
  download_filename?: string;
  duration_seconds?: number;
  elapsed_seconds?: number;
  srt?: string;
  slide_timings?: DtLectureSlideTiming[];
}

export interface DtLectureJobStatus {
  job_id: string;
  status: 'running' | 'done' | 'error' | 'cancelled';
  stage: string;
  percent: number;
  current_slide: number;
  total_slides: number;
  message: string;
  result?: DtLectureVideoResult | null;
  error?: string | null;
}

export interface DtLectureHistoryItem {
  video_id: string;
  title: string;
  download_filename: string;
  duration_seconds: number;
  slide_count: number;
  aspect_ratio: DtLectureAspect;
  theme: DtLectureTheme;
  created_at: number;
  video_url: string;
  srt_url?: string | null;
}

export interface DtLectureArtBatchItem {
  index: number;
  ok: boolean;
  skipped?: boolean;
  image_id?: string;
  image_url?: string;
  preview_url?: string;
  error?: string;
}

export interface DtLectureVideoPayload {
  title: string;
  slides: DtLectureSlide[];
  theme: DtLectureTheme;
  aspect_ratio: DtLectureAspect;
  transition?: DtLectureTransition;
  transition_duration?: number;
  engine_id?: string | null;
  voice_id?: string | null;
  speed?: number;
  temperature?: number;
  slide_pause?: number;
  math_mode?: boolean;
  burn_subtitles?: boolean;
  ambience?: DtLectureAmbience;
  bgm_id?: string | null;
  bgm_volume?: number;
  bgm_ducking?: boolean;
}

export interface DtLoraMetric {
  step: number;
  audio: number;
  acc_cb0: number;
}

export interface DtLoraJob {
  state: 'idle' | 'running' | 'done' | 'error' | 'cancelled' | string;
  task?: string | null;
  run_name?: string | null;
  output_dir?: string | null;
  error?: string | null;
  started_at?: number | null;
  finished_at?: number | null;
  logs?: string[];
  metrics?: DtLoraMetric[];
}

export interface DtLoraRun {
  run_name: string;
  path?: string;
  adapter_dir?: string;
  merged_dir?: string;
  has_adapter?: boolean;
  has_merged?: boolean;
  has_voice?: boolean;
}

export interface DtLoraStatus {
  finetune_ready?: boolean;
  has_nvidia_gpu?: boolean;
  has_torch?: boolean;
  has_peft?: boolean;
  has_pyarrow?: boolean;
  lora_root?: string;
  python_executable?: string;
  job: DtLoraJob;
  runs?: DtLoraRun[];
}

export interface DtLoraStartPayload {
  run_name: string;
  data_path: string;
  epochs: number;
  rank: number;
  alpha: number;
  lr: number;
  target: 'backbone' | 'all';
  merge: boolean;
  grad_checkpoint: boolean;
}

export interface DtCloudSettings {
  has_api_key: boolean;
  api_key_masked?: string;
  base_url: string;
  model: string;
}

export interface DtCloudTestResult {
  ok: boolean;
  model?: string;
  voice_count?: number;
  sample_voices?: string[];
  detail?: string;
}

export interface DtCustomModel {
  id?: string;
  slug?: string;
  name: string;
  source: string;
  source_type: 'local' | 'huggingface';
  backend: 'auto' | 'cpu' | 'gpu';
  has_token?: boolean;
}

// ---------------------------------------------------------------------------
// Static Vietnamese expression & style fallbacks (also served by /api/dt/sfx)
// ---------------------------------------------------------------------------

export const DT_NATIVE_EMOTIONS = [
  { id: 'cuoi', tag: '[cười]', labelKey: 'dt.expressions.laugh' },
  { id: 'tho_dai', tag: '[thở dài]', labelKey: 'dt.expressions.sigh' },
  { id: 'hang_giong', tag: '[hắng giọng]', labelKey: 'dt.expressions.clear_throat' },
] as const;

export const DT_PAUSE_TAGS = [
  { id: 'pause_05', tag: '[nghỉ 0.5s]', seconds: '0.5s' },
  { id: 'pause_1', tag: '[nghỉ 1s]', seconds: '1s' },
  { id: 'pause_2', tag: '[nghỉ 2s]', seconds: '2s' },
] as const;

export const DT_FALLBACK_STYLES: Array<DtVoiceStyle & { labelKey: string }> = [
  { id: 'vui_ve', tag: '[vui vẻ]', label: 'Vui vẻ', labelKey: 'dt.sfx.style_vui_ve', group: 'emotion' },
  { id: 'hao_hung', tag: '[hào hứng]', label: 'Hào hứng', labelKey: 'dt.sfx.style_hao_hung', group: 'emotion' },
  { id: 'buon', tag: '[buồn]', label: 'Buồn', labelKey: 'dt.sfx.style_buon', group: 'emotion' },
  { id: 'tram_am', tag: '[trầm ấm]', label: 'Trầm ấm', labelKey: 'dt.sfx.style_tram_am', group: 'emotion' },
  { id: 'thi_tham', tag: '[thì thầm]', label: 'Thì thầm', labelKey: 'dt.sfx.style_thi_tham', group: 'emotion' },
  { id: 'nhan_manh', tag: '[nhấn mạnh]', label: 'Nhấn mạnh', labelKey: 'dt.sfx.style_nhan_manh', group: 'emotion' },
  { id: 'khan_truong', tag: '[khẩn trương]', label: 'Khẩn trương', labelKey: 'dt.sfx.style_khan_truong', group: 'emotion' },
  { id: 'dien_thoai', tag: '[điện thoại]', label: 'Điện thoại', labelKey: 'dt.sfx.style_dien_thoai', group: 'space' },
  { id: 'loa_phat_thanh', tag: '[loa phát thanh]', label: 'Loa phát thanh', labelKey: 'dt.sfx.style_loa_phat_thanh', group: 'space' },
  { id: 'vang_phong', tag: '[vang phòng]', label: 'Vang phòng', labelKey: 'dt.sfx.style_vang_phong', group: 'space' },
];

export const DT_ENGINE_ORDER = [
  'vieneu-v3-turbo',
  'vieneu-v3-d3',
  'vieneu-v3-nano',
  'bambu-breeze',
  'zerotts',
  'vieneu-cloud-v4',
] as const;

// ---------------------------------------------------------------------------
// Engines, Voices, Options
// ---------------------------------------------------------------------------

export function fetchDtEngines(signal?: AbortSignal): Promise<DtEnginesResponse> {
  return apiJson<DtEnginesResponse>('/api/dt/engines', { signal });
}

export function setDtActiveEngine(engineId: string): Promise<{ active_engine: string | null }> {
  return apiJson<{ active_engine: string | null }>('/api/dt/engines/active', {
    method: 'PUT',
    body: JSON.stringify({ engine_id: engineId }),
  });
}

export function fetchDtVoices(engine?: string, signal?: AbortSignal): Promise<DtVoicesResponse> {
  const qs = engine ? `?engine=${encodeURIComponent(engine)}` : '';
  return apiJson<DtVoicesResponse>(`/api/dt/voices${qs}`, { signal });
}

export function fetchDtOptions(signal?: AbortSignal): Promise<DtOptions> {
  return apiJson<DtOptions>('/api/dt/options', { signal });
}

export function saveDtOptions(patch: Partial<DtOptions>): Promise<DtOptions> {
  return apiJson<DtOptions>('/api/dt/options', {
    method: 'PUT',
    body: JSON.stringify(patch),
  });
}

// ---------------------------------------------------------------------------
// SFX & Voice Styles
// ---------------------------------------------------------------------------

export function fetchDtSfx(signal?: AbortSignal): Promise<DtSfxResponse> {
  return apiJson<DtSfxResponse>('/api/dt/sfx', { signal });
}

export function dtSfxPreviewUrl(sfxIdOrUrl: string): string {
  if (sfxIdOrUrl.startsWith('/')) {
    const normalized = sfxIdOrUrl.startsWith('/api/sfx/')
      ? sfxIdOrUrl.replace('/api/sfx/', '/api/dt/sfx/')
      : sfxIdOrUrl;
    return apiPath(normalized);
  }
  return apiPath(`/api/dt/sfx/${encodeURIComponent(sfxIdOrUrl)}/preview`);
}

export async function uploadDtSfx(file: File, name: string): Promise<DtSfxItem> {
  const body = new FormData();
  body.append('file', file, file.name);
  body.append('name', name);
  const res = await apiJson<DtSfxItem | { sfx: DtSfxItem }>('/api/dt/sfx/upload', {
    method: 'POST',
    body,
  });
  return 'sfx' in res ? res.sfx : res;
}

export async function deleteDtSfx(id: string): Promise<void> {
  await apiFetch(`/api/dt/sfx/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Pronunciation Dictionary & IPA (sea-g2p)
// ---------------------------------------------------------------------------

export function fetchDtPronunciation(signal?: AbortSignal): Promise<DtPronunciationResponse> {
  return apiJson<DtPronunciationResponse>('/api/dt/pronunciation', { signal });
}

export function saveDtPronunciation(
  entry: DtPronunciationEntry,
): Promise<DtPronunciationResponse> {
  return apiJson<DtPronunciationResponse>('/api/dt/pronunciation', {
    method: 'POST',
    body: JSON.stringify(entry),
  });
}

export async function deleteDtPronunciation(word: string): Promise<void> {
  await apiFetch(`/api/dt/pronunciation/${encodeURIComponent(word)}`, { method: 'DELETE' });
}

export function testDtPronunciation(
  text: string,
  mathMode: boolean,
  signal?: AbortSignal,
): Promise<DtPronunciationTestResult> {
  return apiJson<DtPronunciationTestResult>('/api/dt/pronunciation/test', {
    method: 'POST',
    body: JSON.stringify({ text, math_mode: mathMode }),
    signal,
  });
}

export async function exportDtPronunciation(
  format: 'csv' | 'xlsx' = 'csv',
): Promise<{ blob: Blob; filename: string }> {
  const res = await apiFetch(`/api/dt/pronunciation/export?format=${encodeURIComponent(format)}`);
  const cd = res.headers.get('Content-Disposition') ?? '';
  const match = /filename="?([^";]+)"?/i.exec(cd);
  const filename = match?.[1] || `dt-pronunciation.${format}`;
  return { blob: await res.blob(), filename };
}

export function importDtPronunciation(
  file: File,
): Promise<DtPronunciationResponse & { imported?: number }> {
  const body = new FormData();
  body.append('file', file, file.name);
  return apiJson<DtPronunciationResponse & { imported?: number }>('/api/dt/pronunciation/import', {
    method: 'POST',
    body,
  });
}

export function fetchDtIpa(signal?: AbortSignal): Promise<DtIpaResponse> {
  return apiJson<DtIpaResponse>('/api/dt/ipa', { signal });
}

export function saveDtIpa(entry: DtIpaEntry): Promise<DtIpaResponse> {
  return apiJson<DtIpaResponse>('/api/dt/ipa', {
    method: 'POST',
    body: JSON.stringify(entry),
  });
}

export async function deleteDtIpa(word: string): Promise<void> {
  await apiFetch(`/api/dt/ipa/${encodeURIComponent(word)}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// URL Extract (trafilatura)
// ---------------------------------------------------------------------------

export function extractDtUrl(url: string, signal?: AbortSignal): Promise<DtUrlExtractResult> {
  return apiJson<DtUrlExtractResult>('/api/dt/url/extract', {
    method: 'POST',
    body: JSON.stringify({ url }),
    signal,
  });
}

// ---------------------------------------------------------------------------
// ONNX Audio Denoiser (44.1 kHz)
// ---------------------------------------------------------------------------

export function fetchDtDenoiseStatus(signal?: AbortSignal): Promise<DtDenoiseStatus> {
  return apiJson<DtDenoiseStatus>('/api/dt/denoise/status', { signal });
}

export async function denoiseDtAudio(
  file: File,
  signal?: AbortSignal,
): Promise<DtDenoiseResult> {
  const body = new FormData();
  body.append('file', file, file.name);
  const res = await apiFetch('/api/dt/denoise', {
    method: 'POST',
    body,
    signal,
  });
  const durationSeconds = Number.parseFloat(res.headers.get('X-Duration-Seconds') || '0') || 0;
  const sampleRate = Number.parseInt(res.headers.get('X-Sample-Rate') || '44100', 10) || 44100;
  return { blob: await res.blob(), durationSeconds, sampleRate };
}

// ---------------------------------------------------------------------------
// AI Lecture Video (MP4)
// ---------------------------------------------------------------------------

export function fetchDtLectureAiSettings(signal?: AbortSignal): Promise<DtLectureAiSettings> {
  return apiJson<DtLectureAiSettings>('/api/dt/lecture/ai-settings', { signal });
}

export function saveDtLectureAiSettings(payload: {
  provider: DtLectureProvider;
  api_key?: string;
  base_url?: string;
  text_model?: string;
  image_model?: string;
}): Promise<DtLectureAiSettings> {
  return apiJson<DtLectureAiSettings>('/api/dt/lecture/ai-settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function planDtLectureSlides(
  payload: {
    topic: string;
    slide_count: number;
    audience?: string;
    use_ai: boolean;
  },
  signal?: AbortSignal,
): Promise<{ slides: DtLectureSlide[]; source?: string }> {
  return apiJson<{ slides: DtLectureSlide[]; source?: string }>('/api/dt/lecture/ai-plan', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  });
}

export function splitDtLectureScript(
  payload: {
    script: string;
    target_scenes?: number | null;
    default_style: DtLectureScriptStyle;
    use_ai: boolean;
  },
  signal?: AbortSignal,
): Promise<{ slides: DtLectureSlide[]; source?: string }> {
  return apiJson<{ slides: DtLectureSlide[]; source?: string }>('/api/dt/lecture/script-to-scenes', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  });
}

export function renderDtLectureSlide(
  payload: {
    slide: DtLectureSlide;
    slide_num: number;
    total_slides: number;
    lecture_title: string;
    theme: DtLectureTheme;
    aspect_ratio: DtLectureAspect;
    generate_ai_art?: boolean;
  },
  signal?: AbortSignal,
): Promise<{ preview_id: string; preview_url: string; illustration_id?: string | null }> {
  return apiJson<{ preview_id: string; preview_url: string; illustration_id?: string | null }>(
    '/api/dt/lecture/slides/render-image',
    {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export function generateDtLectureSlidesArt(
  payload: {
    lecture_title: string;
    slides: DtLectureSlide[];
    theme: DtLectureTheme;
    aspect_ratio: DtLectureAspect;
    overwrite_existing?: boolean;
  },
  signal?: AbortSignal,
): Promise<{ results: DtLectureArtBatchItem[]; generated: number }> {
  return apiJson<{ results: DtLectureArtBatchItem[]; generated: number }>(
    '/api/dt/lecture/slides/generate-art',
    {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export function previewDtLectureSlideAudio(
  payload: {
    text: string;
    engine_id?: string | null;
    voice_id?: string | null;
    speed?: number;
    temperature?: number;
    math_mode?: boolean;
  },
  signal?: AbortSignal,
): Promise<{ preview_id: string; audio_url: string; duration_seconds: number }> {
  return apiJson<{ preview_id: string; audio_url: string; duration_seconds: number }>(
    '/api/dt/lecture/slides/preview-audio',
    {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export function uploadDtLectureSlideImage(
  file: File,
  signal?: AbortSignal,
): Promise<{ image_id: string; image_url: string }> {
  const body = new FormData();
  body.append('file', file, file.name);
  return apiJson<{ image_id: string; image_url: string }>('/api/dt/lecture/slides/upload-image', {
    method: 'POST',
    body,
    signal,
  });
}

export function uploadDtLectureBgm(
  file: File,
  signal?: AbortSignal,
): Promise<{ bgm_id: string; filename: string; duration_seconds: number }> {
  const body = new FormData();
  body.append('file', file, file.name);
  return apiJson<{ bgm_id: string; filename: string; duration_seconds: number }>(
    '/api/dt/lecture/bgm/upload',
    {
      method: 'POST',
      body,
      signal,
    },
  );
}

export function generateDtLectureVideo(
  payload: DtLectureVideoPayload,
  signal?: AbortSignal,
): Promise<DtLectureVideoResult> {
  return apiJson<DtLectureVideoResult>('/api/dt/lecture/generate-video', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  });
}

export function startDtLectureJob(
  payload: DtLectureVideoPayload,
  signal?: AbortSignal,
): Promise<DtLectureJobStatus> {
  return apiJson<DtLectureJobStatus>('/api/dt/lecture/jobs', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchDtLectureJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<DtLectureJobStatus> {
  return apiJson<DtLectureJobStatus>(`/api/dt/lecture/jobs/${encodeURIComponent(jobId)}`, {
    signal,
  });
}

export function cancelDtLectureJob(jobId: string): Promise<{ job_id: string; cancelling: boolean }> {
  return apiJson<{ job_id: string; cancelling: boolean }>(
    `/api/dt/lecture/jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: 'POST' },
  );
}

export function fetchDtLectureHistory(
  signal?: AbortSignal,
): Promise<{ videos: DtLectureHistoryItem[] }> {
  return apiJson<{ videos: DtLectureHistoryItem[] }>('/api/dt/lecture/history', { signal });
}

export async function deleteDtLectureVideo(vid: string): Promise<void> {
  await apiFetch(`/api/dt/lecture/videos/${encodeURIComponent(vid)}`, { method: 'DELETE' });
}

export function dtLectureVideoUrl(videoIdOrUrl: string): string {
  if (videoIdOrUrl.startsWith('/')) {
    const normalized = videoIdOrUrl.startsWith('/api/lecture/')
      ? videoIdOrUrl.replace('/api/lecture/', '/api/dt/lecture/')
      : videoIdOrUrl;
    return apiPath(normalized);
  }
  return apiPath(`/api/dt/lecture/videos/${encodeURIComponent(videoIdOrUrl)}`);
}

export function dtLectureImageUrl(imageIdOrUrl: string): string {
  if (imageIdOrUrl.startsWith('/')) {
    const normalized = imageIdOrUrl.startsWith('/api/lecture/')
      ? imageIdOrUrl.replace('/api/lecture/', '/api/dt/lecture/')
      : imageIdOrUrl;
    return apiPath(normalized);
  }
  return apiPath(`/api/dt/lecture/images/${encodeURIComponent(imageIdOrUrl)}`);
}

export function dtLecturePreviewAudioUrl(audioUrlOrId: string): string {
  if (audioUrlOrId.startsWith('/')) return apiPath(audioUrlOrId);
  return apiPath(`/api/dt/lecture/previews/${encodeURIComponent(audioUrlOrId)}`);
}

// ---------------------------------------------------------------------------
// LoRA Fine-Tune, VieNeu Cloud v4, Custom Models
// ---------------------------------------------------------------------------

export function fetchDtLoraStatus(signal?: AbortSignal): Promise<DtLoraStatus> {
  return apiJson<DtLoraStatus>('/api/dt/lora/status', { signal });
}

export function startDtLoraJob(
  payload: DtLoraStartPayload,
): Promise<{ status: string; job: DtLoraJob }> {
  return apiJson<{ status: string; job: DtLoraJob }>('/api/dt/lora/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function cancelDtLoraJob(): Promise<{ status?: string; job?: DtLoraJob }> {
  return apiJson<{ status?: string; job?: DtLoraJob }>('/api/dt/lora/cancel', {
    method: 'POST',
  });
}

export function fetchDtCloudSettings(signal?: AbortSignal): Promise<DtCloudSettings> {
  return apiJson<DtCloudSettings>('/api/dt/cloud/settings', { signal });
}

export function saveDtCloudSettings(payload: {
  api_key?: string;
  base_url?: string;
  model?: string;
}): Promise<DtCloudSettings> {
  return apiJson<DtCloudSettings>('/api/dt/cloud/settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function testDtCloudConnection(): Promise<DtCloudTestResult> {
  return apiJson<DtCloudTestResult>('/api/dt/cloud/test', { method: 'POST' });
}

export async function fetchDtCustomModels(signal?: AbortSignal): Promise<DtCustomModel[]> {
  const res = await apiJson<{ models: DtCustomModel[] } | DtCustomModel[]>(
    '/api/dt/custom-models',
    { signal },
  );
  return Array.isArray(res) ? res : (res.models ?? []);
}

export async function createDtCustomModel(payload: {
  name: string;
  source: string;
  source_type: 'local' | 'huggingface';
  backend: 'auto' | 'cpu' | 'gpu';
  hf_token?: string;
}): Promise<DtCustomModel> {
  const res = await apiJson<{ model: DtCustomModel } | DtCustomModel>('/api/dt/custom-models', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  return 'model' in res ? res.model : res;
}

export async function deleteDtCustomModel(slug: string): Promise<void> {
  await apiFetch(`/api/dt/custom-models/${encodeURIComponent(slug)}`, { method: 'DELETE' });
}

/** Trigger a client-side file download for a generated Blob. */
export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => revokeObjectUrl(url), 1000);
}
