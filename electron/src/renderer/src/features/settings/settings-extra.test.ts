import { expect, it } from 'vitest';

import { extraSettingsFor } from './settings-page';

it('never exposes removed cloud account or support routes', () => {
  for (const flag of [false, true]) {
    const routes = extraSettingsFor(flag).map((item) => String(item.to));
    expect(routes).not.toContain('/settings/account');
    expect(routes).not.toContain('/settings/support');
  }
});
