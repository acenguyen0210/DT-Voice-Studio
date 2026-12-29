import { useTranslation } from 'react-i18next';
import { getBridge } from '@/components/bridge';
import { brandIcon, brandName } from '@/lib/brand';
import { ModelCredits } from './model-credits';
import { SettingsRow, SettingsSection } from './settings-layout';

export function AboutSettings() {
  const { t } = useTranslation();
  const bridge = getBridge();
  return (
    <>
      <SettingsSection title={t('about.title')}>
        <SettingsRow id="about-app" title={t('about.app')}>
          <span className="inline-flex items-center gap-2 text-sm font-medium" translate="no">
            <img src={brandIcon} alt="" className="size-5" />
            {brandName}
          </span>
        </SettingsRow>
        <SettingsRow id="about-version" title={t('about.version')}>
          <span className="font-mono text-xs">
            {bridge?.app.version ?? __APP_VERSION__} ({__BUILD_COMMIT__})
          </span>
        </SettingsRow>
        <SettingsRow
          id="about-license"
          title="License"
          description="Local-first desktop and web studio. Free and open-source software under GNU AGPL-3.0-only (see LICENSE, LICENSE-NOTICE.md, and THIRD-PARTY-NOTICES.md)."
        >
          <span className="font-mono text-xs" translate="no">
            AGPL-3.0-only
          </span>
        </SettingsRow>
        <SettingsRow
          id="about-credits"
          title="Attributions"
          description="Built on VieNeu-TTS & CIT Voice Studio Vietnamese TTS engines and tools (Apache-2.0), derived from VoiceStudio (AGPL-3.0), with Electron shell adaptations from T3 Code (MIT)."
        >
          <span className="text-xs text-muted-foreground" translate="no">
            VieNeu-TTS · CIT Voice Studio · VoiceStudio
          </span>
        </SettingsRow>
      </SettingsSection>
      <ModelCredits />
    </>
  );
}
