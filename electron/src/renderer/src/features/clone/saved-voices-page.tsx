import { useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { FingerprintIcon, PlusIcon, PencilIcon, SearchIcon, WandSparklesIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { WorkspaceHeader } from '@/components/app-shell/workspace-header';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/popover';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { WorkspacePane } from '@/components/workspace-pane';
import { useProfiles } from '@/hooks/use-profiles';
import { setWorkspace, useWorkspace } from '@/lib/store/workspace';
import { SavedVoices } from './voices-sidebar';
import { EditProfile } from './edit-profile';
import { DtPresetVoicesLibrary } from './dt-preset-voices-library';
import { runRendererTask } from '@/lib/global-error-recovery';

export function SavedVoicesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { editingProfileId } = useWorkspace();
  const profiles = useProfiles();
  const [searchQuery, setSearchQuery] = useState('');
  const editing = profiles.data?.find((profile) => profile.id === editingProfileId);
  const closeEditor = () => setWorkspace({ editingProfileId: null });
  return (
    <div className="flex h-full min-h-0 flex-col">
      <WorkspaceHeader>
        <h1 className="text-sm font-medium">{t('clone.saved_profiles')}</h1>
        <div className="relative ms-auto w-56 sm:w-72">
          <SearchIcon className="pointer-events-none absolute start-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            aria-label={t('common.search')}
            placeholder={t('dt.voicesLib.search')}
            className="h-8 ps-8 text-xs"
          />
        </div>
      </WorkspaceHeader>
      <div className="flex min-h-0 flex-1">
        <div className="@container/library studio-scrollbar min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto px-2 pt-3 pb-6 md:px-4">
          <DtPresetVoicesLibrary
            externalQuery={searchQuery}
            onSelectVoice={() =>
              void runRendererTask('Use Vietnamese preset voice', () => navigate({ to: '/clone' }))
            }
          />
          <SavedVoices
            library
            externalQuery={searchQuery}
            onQueryChange={setSearchQuery}
            onSelected={closeEditor}
            actions={
              profiles.data?.length ? (
                <Popover>
                  <PopoverTrigger
                    className={buttonVariants({ size: 'sm' })}
                    aria-label={t('cloneFlow.add_voice')}
                    title={t('cloneFlow.add_voice')}
                  >
                    <PlusIcon />
                    <span className="hidden @min-[42rem]/library:inline">
                      {t('cloneFlow.add_voice')}
                    </span>
                  </PopoverTrigger>
                  <PopoverContent className="flex flex-col p-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      className="justify-start"
                      title={t('clone.title')}
                      onClick={() =>
                        runRendererTask('Open voice cloning', () => navigate({ to: '/clone' }))
                      }
                    >
                      <FingerprintIcon />
                      <span>{t('clone.title')}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="justify-start"
                      title={t('designWorkspace.title')}
                      onClick={() =>
                        runRendererTask('Open voice design', () => navigate({ to: '/design' }))
                      }
                    >
                      <WandSparklesIcon />
                      <span>{t('designWorkspace.title')}</span>
                    </Button>
                  </PopoverContent>
                </Popover>
              ) : null
            }
          />
        </div>
        {editing && (
          <WorkspacePane
            layout="editor"
            title={t('paneActions.edit')}
            icon={PencilIcon}
            onClose={closeEditor}
          >
            <EditProfile key={editing.id} profile={editing} onDone={closeEditor} />
          </WorkspacePane>
        )}
      </div>
    </div>
  );
}
