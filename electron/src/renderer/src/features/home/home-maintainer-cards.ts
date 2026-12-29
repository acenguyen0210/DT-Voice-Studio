// Upstream VoiceStudio core-team hover cards are cleared in DT Voice Studio.
export type CardLink = {
  kind: 'website' | 'github' | 'x';
  handle: string;
  href: string;
};

export const homeMaintainerCards: Record<
  string,
  {
    name: string;
    role: string;
    links: CardLink[];
  }
> = {};
