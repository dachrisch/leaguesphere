import { describe, expect, it } from 'vitest';

import { testConfig } from './testConfig';

const resources = { de: { common: { hello: 'Hallo' } }, en: { common: { hello: 'Hello' } } };

describe('testConfig', () => {
  it('defaults to German and accepts an English override', async () => {
    const german = await testConfig({ resources });
    const english = await testConfig({ resources, lng: 'en' });

    expect(german.language).toBe('de');
    expect(english.language).toBe('en');
  });
});
