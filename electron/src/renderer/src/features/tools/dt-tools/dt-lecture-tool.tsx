import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import {
  ArrowDownIcon,
  ArrowUpIcon,
  ChevronDownIcon,
  CopyIcon,
  DownloadIcon,
  EyeIcon,
  FileTextIcon,
  FilmIcon,
  ImageIcon,
  ImagePlusIcon,
  LoaderCircleIcon,
  MusicIcon,
  PlayIcon,
  PlusIcon,
  Settings2Icon,
  SparklesIcon,
  SquareIcon,
  Trash2Icon,
  VideoIcon,
  WandSparklesIcon,
  XIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { PipelineFailure } from '@/components/pipeline-failure';
import { describeError } from '@/lib/api/client';
import {
  cancelDtLectureJob,
  deleteDtLectureVideo,
  dtLectureImageUrl,
  dtLecturePreviewAudioUrl,
  dtLectureVideoUrl,
  fetchDtEngines,
  fetchDtLectureAiSettings,
  fetchDtLectureHistory,
  fetchDtLectureJob,
  fetchDtVoices,
  generateDtLectureSlidesArt,
  planDtLectureSlides,
  previewDtLectureSlideAudio,
  renderDtLectureSlide,
  saveDtLectureAiSettings,
  splitDtLectureScript,
  startDtLectureJob,
  triggerBlobDownload,
  uploadDtLectureBgm,
  uploadDtLectureSlideImage,
  type DtLectureAmbience,
  type DtLectureAspect,
  type DtLectureHistoryItem,
  type DtLectureJobStatus,
  type DtLectureLayout,
  type DtLectureMotion,
  type DtLectureProvider,
  type DtLectureScriptStyle,
  type DtLectureSlide,
  type DtLectureTheme,
  type DtLectureTransition,
  type DtLectureVideoResult,
} from '@/lib/dt-api';
import { DtSelect } from './dt-select';

function makeEmptySlide(index: number, defaultTitle: string): DtLectureSlide {
  return {
    index,
    title: `${defaultTitle} ${index + 1}`,
    text: '',
    bullets: [],
    formula: '',
    layout: index === 0 ? 'full_image' : 'split',
    motion: index === 0 ? 'zoom_in' : 'static',
    image_prompt: '',
    image_id: null,
    show_title_overlay: true,
  };
}

const QUICK_TAGS = ['[cười]', '[thở dài]', '[nghỉ 1s]', '[ngừng 2s]', '[trầm ấm]'] as const;

export function DtLectureTool() {
  const { t } = useTranslation();
  const baseId = useId();

  // Input mode: paste full script vs generate from topic
  const [inputMode, setInputMode] = useState<'script' | 'topic'>('script');
  const [rawScript, setRawScript] = useState('');
  const [scriptStyle, setScriptStyle] = useState<DtLectureScriptStyle>('hybrid');
  const [targetScenes, setTargetScenes] = useState('');

  const [title, setTitle] = useState('');
  const [topic, setTopic] = useState('');
  const [audience, setAudience] = useState('');
  const [slideCount, setSlideCount] = useState('6');
  const [useAi, setUseAi] = useState(false);

  // Studio render controls
  const [theme, setTheme] = useState<DtLectureTheme>('tech_dark');
  const [aspectRatio, setAspectRatio] = useState<DtLectureAspect>('16:9');
  const [transition, setTransition] = useState<DtLectureTransition>('fade');
  const [engineId, setEngineId] = useState('vieneu-v3-turbo');
  const [voiceId, setVoiceId] = useState('');
  const [ambience, setAmbience] = useState<DtLectureAmbience>('none');
  const [bgmId, setBgmId] = useState<string | null>(null);
  const [bgmName, setBgmName] = useState('');
  const [bgmVolume, setBgmVolume] = useState('0.14');
  const [bgmDucking, setBgmDucking] = useState(true);
  const [mathMode, setMathMode] = useState(true);
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [speed, setSpeed] = useState('1.0');
  const [slidePause, setSlidePause] = useState('0.7');

  const [slides, setSlides] = useState<DtLectureSlide[]>(() => [
    makeEmptySlide(0, t('dt.lecture.slide_prefix')),
  ]);
  const [selectedSlide, setSelectedSlide] = useState(0);
  const [previewUrls, setPreviewUrls] = useState<Record<number, string>>({});

  // AI settings panel
  const [aiSettingsOpen, setAiSettingsOpen] = useState(false);
  const [aiProvider, setAiProvider] = useState<DtLectureProvider>('offline');
  const [aiApiKey, setAiApiKey] = useState('');
  const [aiBaseUrl, setAiBaseUrl] = useState('https://api.openai.com/v1');
  const [aiTextModel, setAiTextModel] = useState('gpt-4o-mini');
  const [aiImageModel, setAiImageModel] = useState('');
  const [savingAi, setSavingAi] = useState(false);

  // Action states
  const [planning, setPlanning] = useState(false);
  const [renderingPreview, setRenderingPreview] = useState(false);
  const [generatingArt, setGeneratingArt] = useState(false);
  const [batchGeneratingArt, setBatchGeneratingArt] = useState(false);
  const [uploadingImage, setUploadingImage] = useState(false);
  const [uploadingBgm, setUploadingBgm] = useState(false);
  const [previewingAudio, setPreviewingAudio] = useState(false);
  const [playingAudio, setPlayingAudio] = useState(false);
  const [activeJob, setActiveJob] = useState<DtLectureJobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [videoResult, setVideoResult] = useState<DtLectureVideoResult | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const bgmInputRef = useRef<HTMLInputElement>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const pollInFlightRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      audioRef.current?.pause();
      audioRef.current = null;
    };
  }, []);

  const aiSettingsQuery = useQuery({
    queryKey: ['dt-lecture-ai-settings'],
    queryFn: ({ signal }) => fetchDtLectureAiSettings(signal),
    retry: false,
  });

  useEffect(() => {
    const data = aiSettingsQuery.data;
    if (!data) return;
    setAiProvider(data.provider ?? 'offline');
    setAiBaseUrl(data.base_url ?? 'https://api.openai.com/v1');
    setAiTextModel(data.text_model ?? '');
    setAiImageModel(data.image_model ?? '');
    if (data.provider && data.provider !== 'offline' && data.has_api_key) {
      setUseAi(true);
    }
  }, [aiSettingsQuery.data]);

  const enginesQuery = useQuery({
    queryKey: ['dt-engines'],
    queryFn: ({ signal }) => fetchDtEngines(signal),
    retry: false,
  });

  const voicesQuery = useQuery({
    queryKey: ['dt-voices', engineId],
    queryFn: ({ signal }) => fetchDtVoices(engineId, signal),
    retry: false,
  });

  const historyQuery = useQuery({
    queryKey: ['dt-lecture-history'],
    queryFn: ({ signal }) => fetchDtLectureHistory(signal),
    retry: false,
  });

  const voices = voicesQuery.data?.voices ?? [];
  useEffect(() => {
    if (!voices.length) return;
    if (!voiceId || !voices.some((v) => v.id === voiceId)) {
      setVoiceId(voicesQuery.data?.default_voice || voices[0]!.id);
    }
  }, [voices, voiceId, voicesQuery.data?.default_voice]);

  const currentSlide = slides[selectedSlide] ?? slides[0];
  const aiReady = aiProvider !== 'offline' && Boolean(aiSettingsQuery.data?.has_api_key);
  const generatingVideo = activeJob?.status === 'running';

  const updateSlide = (index: number, patch: Partial<DtLectureSlide>) => {
    setSlides((prev) => prev.map((s, idx) => (idx === index ? { ...s, ...patch } : s)));
  };

  const addSlide = () => {
    setSlides((prev) => {
      const next = [...prev, makeEmptySlide(prev.length, t('dt.lecture.slide_prefix'))];
      setSelectedSlide(next.length - 1);
      return next;
    });
  };

  const duplicateSlide = (index: number) => {
    setSlides((prev) => {
      const src = prev[index];
      if (!src) return prev;
      const copy: DtLectureSlide = { ...src, bullets: [...(src.bullets ?? [])] };
      const next = [...prev.slice(0, index + 1), copy, ...prev.slice(index + 1)].map((s, i) => ({
        ...s,
        index: i,
      }));
      setSelectedSlide(index + 1);
      return next;
    });
  };

  const moveSlide = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= slides.length) return;
    setSlides((prev) => {
      const next = [...prev];
      const [item] = next.splice(index, 1);
      if (!item) return prev;
      next.splice(target, 0, item);
      return next.map((s, i) => ({ ...s, index: i }));
    });
    setPreviewUrls((prev) => {
      const next = { ...prev };
      const a = next[index];
      const b = next[target];
      if (b !== undefined) next[index] = b;
      else delete next[index];
      if (a !== undefined) next[target] = a;
      else delete next[target];
      return next;
    });
    setSelectedSlide(target);
  };

  const removeSlide = (index: number) => {
    if (slides.length <= 1) return;
    setSlides((prev) =>
      prev.filter((_, idx) => idx !== index).map((slide, idx) => ({ ...slide, index: idx })),
    );
    setPreviewUrls({});
    setSelectedSlide((prev) => Math.max(0, Math.min(prev, slides.length - 2)));
  };

  const handleProviderChange = (nextProvider: DtLectureProvider) => {
    setAiProvider(nextProvider);
    if (nextProvider === 'gemini') {
      if (!aiTextModel || aiTextModel.startsWith('gpt-')) setAiTextModel('gemini-2.0-flash');
      if (!aiImageModel || aiImageModel.startsWith('gpt-') || aiImageModel.startsWith('dall-e')) {
        setAiImageModel('imagen-3.0-generate-002');
      }
    } else if (nextProvider === 'openai') {
      if (!aiTextModel || aiTextModel.startsWith('gemini')) setAiTextModel('gpt-4o-mini');
      if (!aiImageModel || aiImageModel.startsWith('imagen') || aiImageModel.startsWith('gemini')) {
        setAiImageModel('gpt-image-1');
      }
      if (!aiBaseUrl) setAiBaseUrl('https://api.openai.com/v1');
    }
  };

  const handleSaveAiSettings = async () => {
    setSavingAi(true);
    setError(null);
    try {
      const saved = await saveDtLectureAiSettings({
        provider: aiProvider,
        ...(aiApiKey.trim() ? { api_key: aiApiKey.trim() } : {}),
        base_url: aiBaseUrl.trim(),
        text_model: aiTextModel.trim(),
        image_model: aiImageModel.trim(),
      });
      setAiApiKey('');
      if (saved.provider !== 'offline' && saved.has_api_key) {
        setUseAi(true);
      }
      await aiSettingsQuery.refetch();
      toast.success(t('dt.lecture.ai_saved'));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSavingAi(false);
    }
  };

  const handleBuildScenes = async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setPlanning(true);
    setError(null);
    try {
      if (inputMode === 'script') {
        if (!rawScript.trim()) return;
        const parsedCount = Number.parseInt(targetScenes, 10);
        const res = await splitDtLectureScript(
          {
            script: rawScript.trim(),
            target_scenes: Number.isFinite(parsedCount) && parsedCount > 0 ? parsedCount : null,
            default_style: scriptStyle,
            use_ai: useAi && aiProvider !== 'offline',
          },
          controller.signal,
        );
        if (res.slides?.length) {
          setSlides(res.slides.map((s, idx) => ({ ...s, index: idx })));
          setSelectedSlide(0);
          setPreviewUrls({});
          if (!title.trim() && res.slides[0]?.title) setTitle(res.slides[0].title);
          toast.success(t('dt.lecture.planned_count', { count: res.slides.length }));
        }
      } else {
        if (!topic.trim()) return;
        const count = Math.max(2, Math.min(15, Number.parseInt(slideCount, 10) || 6));
        const res = await planDtLectureSlides(
          {
            topic: topic.trim(),
            slide_count: count,
            audience: audience.trim() || undefined,
            use_ai: useAi && aiProvider !== 'offline',
          },
          controller.signal,
        );
        if (res.slides?.length) {
          setSlides(res.slides.map((s, idx) => ({ ...s, index: idx })));
          setSelectedSlide(0);
          setPreviewUrls({});
          if (!title.trim()) setTitle(topic.trim());
          toast.success(t('dt.lecture.planned_count', { count: res.slides.length }));
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(describeError(err));
    } finally {
      if (!controller.signal.aborted) setPlanning(false);
    }
  };

  const handleRenderPreview = async (generateAiArt = false) => {
    if (!currentSlide) return;
    const targetIdx = selectedSlide;
    const safeSlide = {
      ...currentSlide,
      text: currentSlide.text.trim() ? currentSlide.text : currentSlide.title.trim() || ' ',
    };
    if (generateAiArt) setGeneratingArt(true);
    else setRenderingPreview(true);
    setError(null);
    try {
      const res = await renderDtLectureSlide({
        slide: safeSlide,
        slide_num: targetIdx + 1,
        total_slides: slides.length,
        lecture_title: title.trim() || topic.trim() || t('dt.lecture.untitled'),
        theme,
        aspect_ratio: aspectRatio,
        generate_ai_art: generateAiArt,
      });
      if (!mountedRef.current) return;
      if (generateAiArt && res.illustration_id) {
        updateSlide(targetIdx, { image_id: res.illustration_id });
        toast.success(t('dt.lecture.art_generated'));
      }
      const url = dtLectureImageUrl(res.preview_url || res.preview_id);
      setPreviewUrls((prev) => ({ ...prev, [targetIdx]: `${url}?t=${Date.now()}` }));
    } catch (err) {
      if (mountedRef.current) setError(describeError(err));
    } finally {
      if (mountedRef.current) {
        setGeneratingArt(false);
        setRenderingPreview(false);
      }
    }
  };

  const handleBatchGenerateArt = async () => {
    if (!slides.length) return;
    setBatchGeneratingArt(true);
    setError(null);
    try {
      const safeSlides = slides.map((s) => ({
        ...s,
        text: s.text.trim() ? s.text : s.title.trim() || ' ',
      }));
      const res = await generateDtLectureSlidesArt({
        lecture_title: title.trim() || topic.trim() || t('dt.lecture.untitled'),
        slides: safeSlides,
        theme,
        aspect_ratio: aspectRatio,
        overwrite_existing: false,
      });
      if (!mountedRef.current) return;
      const nextPreviews: Record<number, string> = {};
      const stamp = Date.now();
      setSlides((prev) =>
        prev.map((slide, idx) => {
          const hit = res.results.find((r) => r.index === idx && r.ok && r.image_id);
          if (!hit) return slide;
          if (hit.preview_url) nextPreviews[idx] = `${dtLectureImageUrl(hit.preview_url)}?t=${stamp}`;
          return { ...slide, image_id: hit.image_id };
        }),
      );
      setPreviewUrls((prev) => ({ ...prev, ...nextPreviews }));
      const failed = res.results.filter((r) => !r.ok);
      if (failed.length) {
        toast.warning(
          t('dt.lecture.batch_art_partial', { done: res.generated, failed: failed.length }),
        );
      } else {
        toast.success(t('dt.lecture.batch_art_done', { count: res.generated }));
      }
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBatchGeneratingArt(false);
    }
  };

  const handleUploadSlideImage = async (file: File) => {
    if (!currentSlide) return;
    const targetIdx = selectedSlide;
    const snapshotSlide = currentSlide;
    const totalCount = slides.length;
    setUploadingImage(true);
    setError(null);
    try {
      const res = await uploadDtLectureSlideImage(file);
      if (!mountedRef.current) return;
      const updatedSlide = {
        ...snapshotSlide,
        image_id: res.image_id,
        text: snapshotSlide.text.trim() ? snapshotSlide.text : snapshotSlide.title.trim() || ' ',
      };
      updateSlide(targetIdx, { image_id: res.image_id });
      const rendered = await renderDtLectureSlide({
        slide: updatedSlide,
        slide_num: targetIdx + 1,
        total_slides: totalCount,
        lecture_title: title.trim() || topic.trim() || t('dt.lecture.untitled'),
        theme,
        aspect_ratio: aspectRatio,
      });
      if (!mountedRef.current) return;
      setPreviewUrls((prev) => ({
        ...prev,
        [targetIdx]: `${dtLectureImageUrl(rendered.preview_url || rendered.preview_id)}?t=${Date.now()}`,
      }));
      toast.success(t('dt.lecture.image_uploaded'));
    } catch (err) {
      if (mountedRef.current) setError(describeError(err));
    } finally {
      if (mountedRef.current) setUploadingImage(false);
    }
  };

  const handleUploadBgm = async (file: File) => {
    setUploadingBgm(true);
    setError(null);
    try {
      const res = await uploadDtLectureBgm(file);
      setBgmId(res.bgm_id);
      setBgmName(res.filename);
      setAmbience('none');
      toast.success(t('dt.lecture.bgm_uploaded', { name: res.filename }));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setUploadingBgm(false);
    }
  };

  const handlePreviewSlideAudio = async () => {
    if (playingAudio) {
      audioRef.current?.pause();
      audioRef.current = null;
      setPlayingAudio(false);
      return;
    }
    if (!currentSlide?.text.trim()) return;
    setPreviewingAudio(true);
    setError(null);
    try {
      const res = await previewDtLectureSlideAudio({
        text: currentSlide.text,
        engine_id: engineId,
        voice_id: voiceId || null,
        speed: Number.parseFloat(speed) || 1.0,
        math_mode: mathMode,
      });
      if (!mountedRef.current) return;
      audioRef.current?.pause();
      const audio = new Audio(`${dtLecturePreviewAudioUrl(res.audio_url)}?t=${Date.now()}`);
      audioRef.current = audio;
      setPlayingAudio(true);
      audio.onended = () => {
        if (mountedRef.current) setPlayingAudio(false);
      };
      audio.onerror = () => {
        if (mountedRef.current) setPlayingAudio(false);
      };
      await audio.play();
    } catch (err) {
      if (mountedRef.current) {
        setPlayingAudio(false);
        setError(describeError(err));
      }
    } finally {
      if (mountedRef.current) setPreviewingAudio(false);
    }
  };

  const stopPolling = () => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    pollInFlightRef.current = false;
  };

  const handleGenerateVideo = async () => {
    const validSlides = slides.filter((s) => s.text.trim());
    if (!validSlides.length) {
      setError(t('dt.lecture.slides_required'));
      return;
    }
    stopPolling();
    setError(null);
    setVideoResult(null);
    try {
      const vol = Math.max(0, Math.min(0.5, Number.parseFloat(bgmVolume) || 0.14));
      const started = await startDtLectureJob({
        title: title.trim() || topic.trim() || t('dt.lecture.untitled'),
        slides: validSlides.map((s, idx) => ({ ...s, index: idx })),
        theme,
        aspect_ratio: aspectRatio,
        transition,
        transition_duration: transition === 'none' ? 0 : 0.4,
        engine_id: engineId,
        voice_id: voiceId || null,
        speed: Number.parseFloat(speed) || 1.0,
        temperature: 0.8,
        slide_pause: Number.parseFloat(slidePause) || 0.7,
        math_mode: mathMode,
        burn_subtitles: burnSubtitles,
        ambience: bgmId ? 'none' : ambience,
        bgm_id: bgmId,
        bgm_volume: bgmId || ambience !== 'none' ? vol : 0,
        bgm_ducking: bgmDucking,
      });
      if (!mountedRef.current) return;
      setActiveJob(started);
      pollTimerRef.current = window.setInterval(() => {
        if (!mountedRef.current) {
          stopPolling();
          return;
        }
        if (pollInFlightRef.current) return;
        pollInFlightRef.current = true;
        void fetchDtLectureJob(started.job_id)
          .then((next) => {
            if (!mountedRef.current) {
              stopPolling();
              return;
            }
            setActiveJob(next);
            if (next.status === 'done') {
              stopPolling();
              if (next.result) setVideoResult(next.result);
              void historyQuery.refetch();
              toast.success(t('dt.lecture.video_ready'));
            } else if (next.status === 'error' || next.status === 'cancelled') {
              stopPolling();
              if (next.status === 'error' && next.error) setError(next.error);
            }
          })
          .catch((pollErr) => {
            if (!mountedRef.current) {
              stopPolling();
              return;
            }
            stopPolling();
            setActiveJob(null);
            setError(describeError(pollErr));
          })
          .finally(() => {
            pollInFlightRef.current = false;
          });
      }, 800);
    } catch (err) {
      if (mountedRef.current) setError(describeError(err));
    }
  };

  const handleCancelJob = async () => {
    if (!activeJob?.job_id) return;
    try {
      await cancelDtLectureJob(activeJob.job_id);
    } catch {
      /* Poll loop will settle final state. */
    }
  };

  const handleDeleteHistory = async (vid: string) => {
    try {
      await deleteDtLectureVideo(vid);
      if (videoResult?.video_id === vid) setVideoResult(null);
      await historyQuery.refetch();
    } catch (err) {
      setError(describeError(err));
    }
  };

  const layoutLabel = (layout?: DtLectureLayout) => {
    switch (layout) {
      case 'full_image':
        return t('dt.lecture.layout_full_image');
      case 'split':
        return t('dt.lecture.layout_split');
      case 'quote':
        return t('dt.lecture.layout_quote');
      default:
        return t('dt.lecture.layout_slide');
    }
  };

  const themeOptions = [
    { value: 'tech_dark', label: t('dt.lecture.theme_tech_dark') },
    { value: 'teal_studio', label: t('dt.lecture.theme_teal') },
    { value: 'chalkboard', label: t('dt.lecture.theme_chalkboard') },
    { value: 'academic_light', label: t('dt.lecture.theme_academic') },
    { value: 'midnight', label: t('dt.lecture.theme_midnight') },
  ];

  const aspectOptions = [
    { value: '16:9', label: t('dt.lecture.aspect_landscape') },
    { value: '9:16', label: t('dt.lecture.aspect_portrait') },
  ];

  const transitionOptions = [
    { value: 'fade', label: t('dt.lecture.trans_fade') },
    { value: 'slideleft', label: t('dt.lecture.trans_slide') },
    { value: 'wipeleft', label: t('dt.lecture.trans_wipe') },
    { value: 'fadeblack', label: t('dt.lecture.trans_fadeblack') },
    { value: 'none', label: t('dt.lecture.trans_none') },
  ];

  const layoutOptions = [
    { value: 'full_image', label: t('dt.lecture.layout_full_image') },
    { value: 'split', label: t('dt.lecture.layout_split') },
    { value: 'slide', label: t('dt.lecture.layout_slide') },
    { value: 'quote', label: t('dt.lecture.layout_quote') },
  ];

  const motionOptions = [
    { value: 'zoom_in', label: t('dt.lecture.motion_zoom_in') },
    { value: 'zoom_out', label: t('dt.lecture.motion_zoom_out') },
    { value: 'pan_left', label: t('dt.lecture.motion_pan_left') },
    { value: 'pan_right', label: t('dt.lecture.motion_pan_right') },
    { value: 'static', label: t('dt.lecture.motion_static') },
  ];

  const scriptStyleOptions = [
    { value: 'hybrid', label: t('dt.lecture.style_hybrid') },
    { value: 'full_image', label: t('dt.lecture.style_full_image') },
    { value: 'slide', label: t('dt.lecture.style_slide') },
  ];

  const ambienceOptions = [
    { value: 'none', label: t('dt.lecture.ambience_none') },
    { value: 'rain', label: t('dt.lecture.ambience_rain') },
    { value: 'brown_noise', label: t('dt.lecture.ambience_brown') },
    { value: 'ocean', label: t('dt.lecture.ambience_ocean') },
  ];

  const providerOptions = [
    { value: 'offline', label: t('dt.lecture.provider_offline') },
    { value: 'gemini', label: 'Google Gemini / Imagen' },
    { value: 'openai', label: 'OpenAI / Ollama' },
  ];

  const engineOptions = useMemo(() => {
    const list = enginesQuery.data?.engines ?? [];
    if (!list.length) {
      return [{ value: 'vieneu-v3-turbo', label: 'VieNeu-TTS v3 Turbo' }];
    }
    return list.map((e) => ({ value: e.id, label: e.name }));
  }, [enginesQuery.data?.engines]);

  const voiceOptions = useMemo(
    () => [
      { value: '', label: t('dt.common.default_voice') },
      ...voices.map((v) => ({
        value: v.id,
        label: v.region ? `${v.name} (${v.region})` : v.name,
      })),
    ],
    [voices, t],
  );

  const videoHref = videoResult ? dtLectureVideoUrl(videoResult.video_url || videoResult.video_id) : '';
  const historyVideos: DtLectureHistoryItem[] = historyQuery.data?.videos ?? [];

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      {/* 1. Planner & AI Configuration Card */}
      <div className="studio-panel space-y-4 p-4 @min-[36rem]:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h2 className="text-base font-semibold">{t('dt.lecture.planner_title')}</h2>
            <p className="text-sm text-muted-foreground">{t('dt.lecture.planner_desc')}</p>
          </div>
          <div className="flex items-center gap-2">
            {aiReady && <Badge variant="secondary">{aiProvider.toUpperCase()} AI</Badge>}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setAiSettingsOpen((prev) => !prev)}
              aria-expanded={aiSettingsOpen}
            >
              <Settings2Icon />
              {t('dt.lecture.ai_settings')}
              <ChevronDownIcon
                className={`size-3.5 transition-transform ${aiSettingsOpen ? 'rotate-180' : ''}`}
              />
            </Button>
          </div>
        </div>

        {aiSettingsOpen && (
          <div className="space-y-3 rounded-xl border border-border/70 bg-muted/25 p-4">
            <div className="grid gap-3 @min-[36rem]:grid-cols-2 @min-[52rem]:grid-cols-3">
              <div className="space-y-1.5">
                <Label>{t('dt.lecture.provider')}</Label>
                <DtSelect
                  value={aiProvider}
                  onChange={(v) => handleProviderChange(v as DtLectureProvider)}
                  options={providerOptions}
                  ariaLabel={t('dt.lecture.provider')}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-aikey`}>{t('dt.lecture.api_key')}</Label>
                <Input
                  id={`${baseId}-aikey`}
                  type="password"
                  value={aiApiKey}
                  onChange={(e) => setAiApiKey(e.target.value)}
                  placeholder={
                    aiSettingsQuery.data?.has_api_key
                      ? aiSettingsQuery.data.api_key_masked || '••••••••'
                      : t('dt.lecture.api_key_placeholder')
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-textmodel`}>{t('dt.lecture.text_model')}</Label>
                <Input
                  id={`${baseId}-textmodel`}
                  value={aiTextModel}
                  onChange={(e) => setAiTextModel(e.target.value)}
                  placeholder="gemini-2.0-flash / gpt-4o-mini"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-imgmodel`}>{t('dt.lecture.image_model')}</Label>
                <Input
                  id={`${baseId}-imgmodel`}
                  value={aiImageModel}
                  onChange={(e) => setAiImageModel(e.target.value)}
                  placeholder="imagen-3.0-generate-002 / gemini-2.5-flash-image / gpt-image-1"
                />
              </div>
              {aiProvider === 'openai' && (
                <div className="space-y-1.5 @min-[52rem]:col-span-2">
                  <Label htmlFor={`${baseId}-baseurl`}>{t('dt.lecture.base_url')}</Label>
                  <Input
                    id={`${baseId}-baseurl`}
                    value={aiBaseUrl}
                    onChange={(e) => setAiBaseUrl(e.target.value)}
                    placeholder="https://api.openai.com/v1"
                  />
                </div>
              )}
            </div>
            <div className="flex items-center justify-end gap-2">
              <Button
                type="button"
                size="sm"
                disabled={savingAi}
                onClick={() => void handleSaveAiSettings()}
              >
                {savingAi ? <LoaderCircleIcon className="animate-spin" /> : null}
                {t('common.save')}
              </Button>
            </div>
          </div>
        )}

        {/* Mode Tabs: Paste Script vs Topic */}
        <div className="flex flex-wrap items-center gap-2 border-b border-border/50 pb-3">
          <Button
            type="button"
            size="sm"
            variant={inputMode === 'script' ? 'default' : 'outline'}
            onClick={() => setInputMode('script')}
          >
            <FileTextIcon />
            {t('dt.lecture.mode_script')}
          </Button>
          <Button
            type="button"
            size="sm"
            variant={inputMode === 'topic' ? 'default' : 'outline'}
            onClick={() => setInputMode('topic')}
          >
            <SparklesIcon />
            {t('dt.lecture.mode_topic')}
          </Button>
        </div>

        {inputMode === 'script' ? (
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-script`}>{t('dt.lecture.script_label')}</Label>
              <Textarea
                id={`${baseId}-script`}
                rows={5}
                value={rawScript}
                onChange={(e) => setRawScript(e.target.value)}
                placeholder={t('dt.lecture.script_placeholder')}
                disabled={planning}
              />
            </div>
            <div className="grid gap-3 @min-[36rem]:grid-cols-[1fr_10rem]">
              <div className="space-y-1.5">
                <Label>{t('dt.lecture.script_style_label')}</Label>
                <DtSelect
                  value={scriptStyle}
                  onChange={(v) => setScriptStyle(v as DtLectureScriptStyle)}
                  options={scriptStyleOptions}
                  ariaLabel={t('dt.lecture.script_style_label')}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-tscenes`}>{t('dt.lecture.target_scenes_label')}</Label>
                <Input
                  id={`${baseId}-tscenes`}
                  type="number"
                  min={1}
                  max={30}
                  value={targetScenes}
                  onChange={(e) => setTargetScenes(e.target.value)}
                  placeholder={t('dt.lecture.auto_scenes')}
                  disabled={planning}
                />
              </div>
            </div>
          </div>
        ) : (
          <div className="grid gap-3 @min-[36rem]:grid-cols-[1fr_10rem_6rem]">
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-topic`}>{t('dt.lecture.topic_label')}</Label>
              <Input
                id={`${baseId}-topic`}
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder={t('dt.lecture.topic_placeholder')}
                disabled={planning}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-audience`}>{t('dt.lecture.audience_label')}</Label>
              <Input
                id={`${baseId}-audience`}
                value={audience}
                onChange={(e) => setAudience(e.target.value)}
                placeholder={t('dt.lecture.audience_placeholder')}
                disabled={planning}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-count`}>{t('dt.lecture.slide_count')}</Label>
              <Input
                id={`${baseId}-count`}
                type="number"
                min={2}
                max={15}
                value={slideCount}
                onChange={(e) => setSlideCount(e.target.value)}
                disabled={planning}
              />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">
            <Switch
              checked={useAi && aiProvider !== 'offline'}
              disabled={aiProvider === 'offline'}
              onCheckedChange={setUseAi}
            />
            <span>{t('dt.lecture.use_ai_toggle')}</span>
          </label>
          <Button
            type="button"
            disabled={planning || (inputMode === 'script' ? !rawScript.trim() : !topic.trim())}
            onClick={() => void handleBuildScenes()}
          >
            {planning ? <LoaderCircleIcon className="animate-spin" /> : <SparklesIcon />}
            {planning
              ? t('common.loading')
              : inputMode === 'script'
                ? t('dt.lecture.split_script_button')
                : t('dt.lecture.plan_button')}
          </Button>
        </div>
      </div>

      {/* 2. Video Style, Voice, BGM & Interactive Scene Studio */}
      <div className="studio-panel space-y-5 p-4 @min-[36rem]:p-6">
        <div className="grid gap-3 @min-[36rem]:grid-cols-2 @min-[56rem]:grid-cols-4">
          <div className="space-y-1.5 @min-[36rem]:col-span-2">
            <Label htmlFor={`${baseId}-title`}>{t('dt.lecture.title_label')}</Label>
            <Input
              id={`${baseId}-title`}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t('dt.lecture.title_placeholder')}
            />
          </div>
          <div className="space-y-1.5">
            <Label>{t('dt.lecture.theme_label')}</Label>
            <DtSelect
              value={theme}
              onChange={(v) => setTheme(v as DtLectureTheme)}
              options={themeOptions}
              ariaLabel={t('dt.lecture.theme_label')}
            />
          </div>
          <div className="space-y-1.5">
            <Label>{t('dt.lecture.aspect_label')}</Label>
            <DtSelect
              value={aspectRatio}
              onChange={(v) => setAspectRatio(v as DtLectureAspect)}
              options={aspectOptions}
              ariaLabel={t('dt.lecture.aspect_label')}
            />
          </div>

          <div className="space-y-1.5">
            <Label>{t('dt.lecture.engine_label')}</Label>
            <DtSelect
              value={engineId}
              onChange={setEngineId}
              options={engineOptions}
              ariaLabel={t('dt.lecture.engine_label')}
            />
          </div>
          <div className="space-y-1.5">
            <Label>{t('dt.common.voice_label')}</Label>
            <DtSelect
              value={voiceId}
              onChange={setVoiceId}
              options={voiceOptions}
              ariaLabel={t('dt.common.voice_label')}
            />
          </div>
          <div className="space-y-1.5">
            <Label>{t('dt.lecture.transition_label')}</Label>
            <DtSelect
              value={transition}
              onChange={(v) => setTransition(v as DtLectureTransition)}
              options={transitionOptions}
              ariaLabel={t('dt.lecture.transition_label')}
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-speed`}>{t('dt.lecture.speed_label')}</Label>
              <Input
                id={`${baseId}-speed`}
                type="number"
                step="0.05"
                min="0.6"
                max="1.6"
                value={speed}
                onChange={(e) => setSpeed(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${baseId}-pause`}>{t('dt.lecture.pause_label')}</Label>
              <Input
                id={`${baseId}-pause`}
                type="number"
                step="0.1"
                min="0"
                max="5"
                value={slidePause}
                onChange={(e) => setSlidePause(e.target.value)}
              />
            </div>
          </div>
        </div>

        {/* BGM + Audio/Subtitle Toggles */}
        <div className="flex flex-wrap items-center gap-4 border-y border-border/50 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-40">
              <DtSelect
                value={ambience}
                onChange={(v) => {
                  setAmbience(v as DtLectureAmbience);
                  if (v !== 'none') {
                    setBgmId(null);
                    setBgmName('');
                  }
                }}
                options={ambienceOptions}
                ariaLabel={t('dt.lecture.ambience_label')}
              />
            </div>
            <input
              ref={bgmInputRef}
              type="file"
              accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac"
              className="sr-only"
              aria-label={t('dt.lecture.upload_bgm')}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file) void handleUploadBgm(file);
              }}
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={uploadingBgm}
              onClick={() => bgmInputRef.current?.click()}
            >
              {uploadingBgm ? <LoaderCircleIcon className="animate-spin" /> : <MusicIcon />}
              {t('dt.lecture.upload_bgm')}
            </Button>
            {bgmId && (
              <Badge variant="secondary" className="gap-1">
                <span className="max-w-36 truncate">{bgmName}</span>
                <button
                  type="button"
                  aria-label={t('common.delete')}
                  onClick={() => {
                    setBgmId(null);
                    setBgmName('');
                  }}
                >
                  <XIcon className="size-3" />
                </button>
              </Badge>
            )}
            {(bgmId || ambience !== 'none') && (
              <div className="flex items-center gap-1.5">
                <Label htmlFor={`${baseId}-bgmvol`} className="text-xs text-muted-foreground">
                  {t('dt.lecture.bgm_volume')}
                </Label>
                <Input
                  id={`${baseId}-bgmvol`}
                  type="number"
                  step="0.02"
                  min="0.02"
                  max="0.45"
                  className="h-8 w-16 text-xs"
                  value={bgmVolume}
                  onChange={(e) => setBgmVolume(e.target.value)}
                />
              </div>
            )}
          </div>

          <label className="flex items-center gap-2 text-sm">
            <Switch checked={bgmDucking} onCheckedChange={setBgmDucking} />
            <span>{t('dt.lecture.bgm_ducking')}</span>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <Switch checked={mathMode} onCheckedChange={setMathMode} />
            <span>{t('dt.options.math_mode')}</span>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <Switch checked={burnSubtitles} onCheckedChange={setBurnSubtitles} />
            <span>{t('dt.lecture.burn_subtitles')}</span>
          </label>
        </div>

        {/* Scene Rail + Active Scene Editor */}
        <div className="grid gap-4 @min-[52rem]:grid-cols-[16rem_1fr]">
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-1">
              <span className="text-xs font-medium text-muted-foreground">
                {t('dt.lecture.slides_list', { count: slides.length })}
              </span>
              <Button type="button" variant="outline" size="xs" onClick={addSlide}>
                <PlusIcon />
                {t('dt.lecture.add_slide')}
              </Button>
            </div>

            {aiReady && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="w-full"
                disabled={batchGeneratingArt || !slides.length}
                onClick={() => void handleBatchGenerateArt()}
              >
                {batchGeneratingArt ? (
                  <LoaderCircleIcon className="animate-spin" />
                ) : (
                  <WandSparklesIcon />
                )}
                {batchGeneratingArt
                  ? t('dt.lecture.generating_art')
                  : t('dt.lecture.generate_all_art')}
              </Button>
            )}

            <div className="max-h-[34rem] space-y-1.5 overflow-y-auto pe-1">
              {slides.map((slide, idx) => (
                <div
                  key={idx}
                  className={`group rounded-lg border px-2.5 py-2 text-sm transition-colors ${
                    idx === selectedSlide
                      ? 'border-primary bg-primary/10 text-foreground'
                      : 'border-border/60 bg-card/50 text-muted-foreground hover:bg-muted/50'
                  }`}
                >
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-start font-medium"
                      onClick={() => setSelectedSlide(idx)}
                    >
                      {idx + 1}. {slide.title || t('dt.lecture.untitled_slide')}
                    </button>
                    {slide.image_id && (
                      <ImageIcon className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
                    )}
                  </div>
                  <div className="mt-1.5 flex items-center justify-between gap-1">
                    <Badge variant="outline" className="h-5 px-1.5 text-[10px]">
                      {layoutLabel(slide.layout)}
                    </Badge>
                    <div className="flex items-center gap-0.5">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        disabled={idx === 0}
                        aria-label={t('dt.lecture.move_up')}
                        onClick={() => moveSlide(idx, -1)}
                      >
                        <ArrowUpIcon className="size-3" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        disabled={idx === slides.length - 1}
                        aria-label={t('dt.lecture.move_down')}
                        onClick={() => moveSlide(idx, 1)}
                      >
                        <ArrowDownIcon className="size-3" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        aria-label={t('dt.lecture.duplicate_slide')}
                        onClick={() => duplicateSlide(idx)}
                      >
                        <CopyIcon className="size-3" />
                      </Button>
                      {slides.length > 1 && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-xs"
                          aria-label={t('common.delete')}
                          onClick={() => removeSlide(idx)}
                        >
                          <Trash2Icon className="size-3" />
                        </Button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {currentSlide && (
            <div className="space-y-3.5 rounded-xl border border-border/60 bg-card/40 p-4">
              {/* Layout & Motion row */}
              <div className="grid gap-3 @min-[36rem]:grid-cols-2 @min-[52rem]:grid-cols-3">
                <div className="space-y-1.5">
                  <Label>{t('dt.lecture.layout_label')}</Label>
                  <DtSelect
                    value={currentSlide.layout ?? 'slide'}
                    onChange={(v) => updateSlide(selectedSlide, { layout: v as DtLectureLayout })}
                    options={layoutOptions}
                    ariaLabel={t('dt.lecture.layout_label')}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>{t('dt.lecture.motion_label')}</Label>
                  <DtSelect
                    value={currentSlide.motion ?? 'zoom_in'}
                    onChange={(v) => updateSlide(selectedSlide, { motion: v as DtLectureMotion })}
                    options={motionOptions}
                    ariaLabel={t('dt.lecture.motion_label')}
                  />
                </div>
                {currentSlide.layout === 'full_image' && (
                  <label className="flex items-end gap-2 pb-2 text-sm">
                    <Switch
                      checked={currentSlide.show_title_overlay !== false}
                      onCheckedChange={(checked) =>
                        updateSlide(selectedSlide, { show_title_overlay: checked })
                      }
                    />
                    <span>{t('dt.lecture.show_overlay_label')}</span>
                  </label>
                )}
              </div>

              <div className="grid gap-3 @min-[36rem]:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-stitle`}>{t('dt.lecture.slide_title')}</Label>
                  <Input
                    id={`${baseId}-stitle`}
                    value={currentSlide.title}
                    onChange={(e) => updateSlide(selectedSlide, { title: e.target.value })}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor={`${baseId}-formula`}>{t('dt.lecture.latex_formula')}</Label>
                  <Input
                    id={`${baseId}-formula`}
                    value={currentSlide.formula ?? ''}
                    onChange={(e) => updateSlide(selectedSlide, { formula: e.target.value })}
                    placeholder="E = mc^2, \\int_0^1 x^2 dx"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-bullets`}>{t('dt.lecture.bullets_label')}</Label>
                <Textarea
                  id={`${baseId}-bullets`}
                  rows={2}
                  value={(currentSlide.bullets ?? []).join('\n')}
                  onChange={(e) =>
                    updateSlide(selectedSlide, {
                      bullets: e.target.value
                        .split('\n')
                        .map((line) => line.trim())
                        .filter(Boolean),
                    })
                  }
                  placeholder={t('dt.lecture.bullets_placeholder')}
                />
              </div>

              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Label htmlFor={`${baseId}-narration`}>{t('dt.lecture.narration_label')}</Label>
                  <div className="flex flex-wrap items-center gap-1">
                    {QUICK_TAGS.map((tag) => (
                      <Button
                        key={tag}
                        type="button"
                        variant="ghost"
                        size="xs"
                        className="h-6 px-1.5 font-mono text-[11px]"
                        onClick={() =>
                          updateSlide(selectedSlide, {
                            text: `${currentSlide.text}${currentSlide.text && !currentSlide.text.endsWith(' ') ? ' ' : ''}${tag} `,
                          })
                        }
                      >
                        {tag}
                      </Button>
                    ))}
                    <Button
                      type="button"
                      variant="outline"
                      size="xs"
                      disabled={previewingAudio || !currentSlide.text.trim()}
                      onClick={() => void handlePreviewSlideAudio()}
                    >
                      {previewingAudio ? (
                        <LoaderCircleIcon className="animate-spin" />
                      ) : playingAudio ? (
                        <SquareIcon />
                      ) : (
                        <PlayIcon />
                      )}
                      {playingAudio
                        ? t('dt.lecture.stop_audio')
                        : t('dt.lecture.preview_audio')}
                    </Button>
                  </div>
                </div>
                <Textarea
                  id={`${baseId}-narration`}
                  rows={4}
                  value={currentSlide.text}
                  onChange={(e) => updateSlide(selectedSlide, { text: e.target.value })}
                  placeholder={t('dt.lecture.narration_placeholder')}
                />
              </div>

              {/* AI Image Prompt + Visual Controls */}
              <div className="space-y-1.5">
                <Label htmlFor={`${baseId}-imgprompt`}>{t('dt.lecture.image_prompt_label')}</Label>
                <Input
                  id={`${baseId}-imgprompt`}
                  value={currentSlide.image_prompt ?? ''}
                  onChange={(e) => updateSlide(selectedSlide, { image_prompt: e.target.value })}
                  placeholder={t('dt.lecture.image_prompt_placeholder')}
                />
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={generatingArt || !aiReady}
                  title={!aiReady ? t('dt.lecture.ai_key_needed_hint') : undefined}
                  onClick={() => void handleRenderPreview(true)}
                >
                  {generatingArt ? (
                    <LoaderCircleIcon className="animate-spin" />
                  ) : (
                    <WandSparklesIcon />
                  )}
                  {generatingArt ? t('dt.lecture.generating_art') : t('dt.lecture.generate_art')}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={renderingPreview}
                  onClick={() => void handleRenderPreview(false)}
                >
                  {renderingPreview ? <LoaderCircleIcon className="animate-spin" /> : <EyeIcon />}
                  {t('dt.lecture.preview_slide')}
                </Button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  className="sr-only"
                  aria-label={t('dt.lecture.upload_image')}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = '';
                    if (file) void handleUploadSlideImage(file);
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={uploadingImage}
                  onClick={() => fileInputRef.current?.click()}
                >
                  {uploadingImage ? (
                    <LoaderCircleIcon className="animate-spin" />
                  ) : (
                    <ImagePlusIcon />
                  )}
                  {t('dt.lecture.upload_image')}
                </Button>
                {currentSlide.image_id && (
                  <>
                    <Badge variant="secondary">{t('dt.lecture.custom_image_attached')}</Badge>
                    <Button
                      type="button"
                      variant="ghost"
                      size="xs"
                      onClick={() => updateSlide(selectedSlide, { image_id: null })}
                    >
                      <XIcon className="size-3.5" />
                      {t('common.delete')}
                    </Button>
                  </>
                )}
              </div>

              {previewUrls[selectedSlide] && (
                <div className="overflow-hidden rounded-xl border border-border/70 bg-black/85">
                  <img
                    src={previewUrls[selectedSlide]}
                    alt={currentSlide.title}
                    className="mx-auto max-h-80 w-full object-contain"
                  />
                </div>
              )}
            </div>
          )}
        </div>

        {error && <PipelineFailure fallback={error} onDismiss={() => setError(null)} />}

        {/* Render Controls & Live Progress */}
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="button"
              size="lg"
              disabled={generatingVideo}
              onClick={() => void handleGenerateVideo()}
            >
              {generatingVideo ? <LoaderCircleIcon className="animate-spin" /> : <VideoIcon />}
              {generatingVideo ? t('dt.lecture.rendering_video') : t('dt.lecture.generate_video')}
            </Button>
            {generatingVideo && (
              <Button type="button" variant="outline" onClick={() => void handleCancelJob()}>
                {t('common.cancel')}
              </Button>
            )}
          </div>

          {activeJob && activeJob.status === 'running' && (
            <div className="space-y-1.5 rounded-xl border border-border/70 bg-muted/30 p-3">
              <div className="flex items-center justify-between text-xs font-medium">
                <span>{activeJob.message}</span>
                <span className="tabular-nums">{activeJob.percent}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-primary transition-all duration-300"
                  style={{ width: `${Math.max(3, activeJob.percent)}%` }}
                />
              </div>
            </div>
          )}
        </div>

        {/* Active Video Output */}
        {videoResult && videoHref && (
          <section
            aria-label={t('dt.lecture.video_output')}
            className="space-y-3 border-t border-border/60 pt-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-semibold">{t('dt.lecture.video_output')}</h3>
                {videoResult.duration_seconds ? (
                  <Badge variant="outline">{videoResult.duration_seconds.toFixed(1)}s</Badge>
                ) : null}
              </div>
              <div className="flex items-center gap-2">
                {videoResult.srt && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      triggerBlobDownload(
                        new Blob([videoResult.srt ?? ''], { type: 'text/plain;charset=utf-8' }),
                        `${videoResult.video_id || 'lecture'}.srt`,
                      )
                    }
                  >
                    <DownloadIcon />
                    SRT
                  </Button>
                )}
                <a
                  href={videoHref}
                  download={
                    videoResult.download_filename || `${videoResult.video_id || 'lecture'}.mp4`
                  }
                  className="inline-flex h-7 items-center gap-1.5 rounded-(--control-radius) bg-primary px-3 text-sm font-medium text-primary-foreground hover:bg-primary/90"
                >
                  <DownloadIcon className="size-3.5" />
                  {t('dt.lecture.download_mp4')}
                </a>
              </div>
            </div>
            <video
              controls
              src={videoHref}
              className="max-h-[30rem] w-full rounded-xl border border-border/70 bg-black"
            />
          </section>
        )}
      </div>

      {/* 3. Recent Rendered Videos History */}
      {historyVideos.length > 0 && (
        <div className="studio-panel space-y-3 p-4 @min-[36rem]:p-6">
          <div className="flex items-center gap-2">
            <FilmIcon className="size-4 text-primary" />
            <h3 className="text-sm font-semibold">{t('dt.lecture.history_title')}</h3>
            <Badge variant="secondary">{historyVideos.length}</Badge>
          </div>
          <div className="grid gap-2 @min-[40rem]:grid-cols-2">
            {historyVideos.slice(0, 8).map((item) => (
              <div
                key={item.video_id}
                className="flex items-center justify-between gap-2 rounded-lg border border-border/60 bg-card/40 px-3 py-2 text-sm"
              >
                <div className="min-w-0">
                  <p className="truncate font-medium">{item.title}</p>
                  <p className="text-xs text-muted-foreground tabular-nums">
                    {item.duration_seconds.toFixed(1)}s · {item.slide_count}{' '}
                    {t('dt.lecture.slide_prefix').toLowerCase()} · {item.aspect_ratio}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    onClick={() =>
                      setVideoResult({
                        video_id: item.video_id,
                        video_url: item.video_url,
                        srt_url: item.srt_url ?? undefined,
                        download_filename: item.download_filename,
                        duration_seconds: item.duration_seconds,
                      })
                    }
                  >
                    <PlayIcon />
                  </Button>
                  <a
                    href={dtLectureVideoUrl(item.video_url)}
                    download={item.download_filename}
                    aria-label={t('dt.lecture.download_mp4')}
                    className="inline-flex size-6 items-center justify-center rounded-md border border-border/70 hover:bg-muted"
                  >
                    <DownloadIcon className="size-3.5" />
                  </a>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    aria-label={t('common.delete')}
                    onClick={() => void handleDeleteHistory(item.video_id)}
                  >
                    <Trash2Icon className="size-3.5" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
