import {
  EraserIcon,
  FileAudioIcon,
  SplitIcon,
  AudioLinesIcon,
  AudioWaveformIcon,
  GitCompareArrowsIcon,
  SparklesIcon,
  TargetIcon,
  ActivityIcon,
  VideoIcon,
  Music2Icon,
  BookOpenTextIcon,
  WandSparklesIcon,
  GlobeIcon,
  CpuIcon,
} from 'lucide-react';
export const tools = [
  {
    id: 'direction',
    label: 'directorial_ai',
    description: 'directorial_desc',
    action: 'parse',
    icon: SparklesIcon,
  },
  {
    id: 'rate-fit',
    label: 'speech_rate_fit',
    description: 'speech_rate_desc',
    action: 'fit',
    icon: TargetIcon,
  },
  {
    id: 'probe',
    label: 'probe_file',
    description: 'probe_desc',
    action: 'probe',
    icon: ActivityIcon,
  },
] as const;
export type Tool = (typeof tools)[number];
export type ToolId = (typeof cards)[number]['id'];
export const cards = [
  ...tools.map((tool) => ({
    ...tool,
    label: 'tools.' + tool.label,
    description: 'tools.' + tool.description,
  })),
  {
    id: 'compare',
    label: 'compare.title',
    description: 'tools.compare_desc',
    icon: GitCompareArrowsIcon,
  },
  {
    id: 'convert',
    label: 'tools.changer',
    description: 'tools.changer_desc',
    icon: AudioWaveformIcon,
  },
  { id: 'effects', label: 'sfx.title', description: 'tools.effects_desc', icon: AudioLinesIcon },
  { id: 'cleanup', label: 'tools.cleanup', description: 'tools.cleanup_desc', icon: EraserIcon },
  { id: 'converter', label: 'tools.converter', description: 'tools.converter_desc', icon: FileAudioIcon },
  { id: 'separate', label: 'tools.separate', description: 'tools.separate_desc', icon: SplitIcon },
  {
    id: 'dt-lecture',
    label: 'dt.tools.lecture_title',
    description: 'dt.tools.lecture_desc',
    icon: VideoIcon,
  },
  {
    id: 'dt-sfx-styles',
    label: 'dt.tools.sfx_styles_title',
    description: 'dt.tools.sfx_styles_desc',
    icon: Music2Icon,
  },
  {
    id: 'dt-pronunciation',
    label: 'dt.tools.pronunciation_title',
    description: 'dt.tools.pronunciation_desc',
    icon: BookOpenTextIcon,
  },
  {
    id: 'dt-denoiser',
    label: 'dt.tools.denoiser_title',
    description: 'dt.tools.denoiser_desc',
    icon: WandSparklesIcon,
  },
  {
    id: 'dt-url-extract',
    label: 'dt.tools.url_extract_title',
    description: 'dt.tools.url_extract_desc',
    icon: GlobeIcon,
  },
  {
    id: 'dt-lora-cloud',
    label: 'dt.tools.lora_cloud_title',
    description: 'dt.tools.lora_cloud_desc',
    icon: CpuIcon,
  },
] as const;
