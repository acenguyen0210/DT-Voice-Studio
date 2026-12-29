import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { toast } from 'sonner';
import { isPresetOnly } from '@/hooks/use-tts-readiness';
import { engineFamilyState, useEngines } from '@/hooks/use-engines';
import { describeError } from '@/lib/api/client';
import { findDubLanguageMismatch, switchDubTtsEngine } from './dub-engine-compat';
import { DubProjectGuide } from './dub-project-guide';
import { DubGenerationReview } from './dub-generation-review';
import type { DubPageModel } from './use-dub-page-model';

export function DubWorkflowSlot({ model }: { model: DubPageModel }) {
  const {
    session,
    target,
    code,
    readinessMessage,
    busy,
    incrementalPlan,
    guide,
    batchTargets,
    openCueOptions,
    executeGeneration,
    selectGuideStep,
    generateTargets,
    landing,
  } = model;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { data, activeTts } = useEngines();
  const [switchingEngine, setSwitchingEngine] = useState(false);
  const tts = engineFamilyState(data, 'tts');
  const requiresVoice =
    (tts?.active === 'qwen3-tts' && !isPresetOnly(activeTts)) ||
    (tts?.active === 'mlx-audio' && /qwen3-tts.*base/i.test(tts.active_model ?? ''));
  const mismatch = code
    ? findDubLanguageMismatch(data, [{ lang: target, code }], session.segments)
    : null;
  const handleSwitchEngine = mismatch?.fallbackEngine
    ? async () => {
        const nextId = mismatch.fallbackEngine!.id;
        setSwitchingEngine(true);
        try {
          await switchDubTtsEngine(queryClient, nextId);
        } catch (error) {
          toast.error(describeError(error));
        } finally {
          setSwitchingEngine(false);
        }
      }
    : undefined;
  return (
    <>
      {!landing && (
        <DubProjectGuide
          session={session}
          code={code}
          disabled={busy || Boolean(session.recovery)}
          audioBlocked={readinessMessage}
          audioActionBlocked={batchTargets.length > 1 && Boolean(readinessMessage)}
          staleIds={session.phase === 'done' ? incrementalPlan?.stale : undefined}
          onSelect={selectGuideStep}
          onSkipToAudio={requiresVoice ? undefined : () => generateTargets()}
        />
      )}
      {guide.nextStep === 'audio' &&
        code &&
        !busy &&
        !session.recovery &&
        batchTargets.length <= 1 && (
          <DubGenerationReview
            inline
            open
            session={session}
            targets={[{ lang: target, code }]}
            options={{}}
            readinessMessage={readinessMessage}
            activeEngineId={tts?.active}
            languageMismatch={
              mismatch
                ? {
                    ...mismatch,
                    switching: switchingEngine,
                    onSwitchEngine: handleSwitchEngine,
                    onOpenModels: () =>
                      void navigate({ to: '/settings/models/$family', params: { family: 'tts' } }),
                  }
                : null
            }
            onClose={() => {}}
            onFix={openCueOptions}
            onConfirm={() => void executeGeneration()}
          />
        )}
    </>
  );
}
