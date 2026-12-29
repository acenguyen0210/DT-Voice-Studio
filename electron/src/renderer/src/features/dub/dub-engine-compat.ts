import type { QueryClient } from '@tanstack/react-query';
import { apiJson } from '@/lib/api/client';
import type { EngineBackend, EnginesResponse } from '@/lib/api/types';
import { activeTtsBackend, engineFamilyState } from '@/hooks/use-engines';
import { languageSupported } from '@/lib/language-options';
import { queryKeys } from '@/lib/query';
import type { DubSegment } from './dub-session';

/**
 * Cloning-capable multilingual TTS engines eligible as a one-click fallback
 * when the active engine (e.g. a Vietnamese-only DT model) cannot speak the
 * selected dub target language.
 */
const MULTILINGUAL_DUB_FALLBACK_ORDER = [
  'omnivoice',
  'omnivoice-subprocess',
  'omnivoice-gguf',
  'audiocpp',
  'qwen3-tts',
  'cosyvoice',
  'voxcpm2',
  'indextts2',
] as const;

export interface DubLanguageMismatch {
  engineId: string;
  engineName: string;
  unsupportedLanguage: string;
  fallbackEngine: { id: string; name: string } | null;
}

function isSelectableFallback(
  backend: EngineBackend,
  activeId: string,
  requiredLanguages: string[],
): boolean {
  if (backend.id === activeId) return false;
  if (!backend.available) return false;
  if (backend.routing_status === 'unavailable') return false;
  if (backend.supports_cloning === false) return false;
  if (backend.license_required && backend.license_accepted === false) return false;
  if (backend.capabilities?.jobs && !backend.capabilities.jobs.includes('voice_cloning')) return false;
  if (backend.supported_language_names != null) {
    return requiredLanguages.every((lang) =>
      languageSupported(lang, backend.supported_language_names),
    );
  }
  return true;
}

/**
 * Detect when the active TTS engine cannot speak one or more target languages
 * of a dubbing run, and find the best installed multilingual cloning fallback.
 */
export function findDubLanguageMismatch(
  data: EnginesResponse | undefined,
  targets: Array<{ lang: string; code?: string }>,
  segments: Pick<DubSegment, 'text' | 'start' | 'end' | 'target_lang'>[] = [],
): DubLanguageMismatch | null {
  const active = activeTtsBackend(data);
  if (!active || active.supported_language_names == null) return null;

  const required: string[] = [];
  const seen = new Set<string>();
  const addLang = (raw?: string | null) => {
    const cleaned = (raw || '').trim();
    if (!cleaned || cleaned.toLowerCase() === 'auto') return;
    const key = cleaned.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    required.push(cleaned);
  };

  for (const target of targets) {
    addLang(target.lang);
  }
  for (const segment of segments) {
    if (segment.text.trim() && segment.end - segment.start > 0.05) {
      addLang(segment.target_lang);
    }
  }

  const unsupported = required.find(
    (language) => !languageSupported(language, active.supported_language_names),
  );
  if (!unsupported) return null;

  const tts = engineFamilyState(data, 'tts');
  let fallback: EngineBackend | undefined;
  if (tts && !tts.env_override) {
    const byId = new Map(tts.backends.map((backend) => [backend.id, backend]));
    for (const candidateId of MULTILINGUAL_DUB_FALLBACK_ORDER) {
      const candidate = byId.get(candidateId);
      if (candidate && isSelectableFallback(candidate, active.id, required)) {
        fallback = candidate;
        break;
      }
    }
  }

  const shortLabel = (name: string) => name.split(' (')[0]?.trim() || name;

  return {
    engineId: active.id,
    engineName: shortLabel(active.display_name),
    unsupportedLanguage: unsupported,
    fallbackEngine: fallback
      ? { id: fallback.id, name: shortLabel(fallback.display_name) }
      : null,
  };
}

/** Switch the active TTS engine and refresh all engine-dependent queries. */
export async function switchDubTtsEngine(
  queryClient: QueryClient,
  backendId: string,
): Promise<void> {
  await apiJson('/engines/select', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ family: 'tts', backend_id: backendId }),
  });
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.engines }),
    queryClient.invalidateQueries({ queryKey: ['dt-engines'] }),
    queryClient.invalidateQueries({ queryKey: ['performance-profile'] }),
  ]);
  await queryClient.refetchQueries({ queryKey: queryKeys.engines });
}
