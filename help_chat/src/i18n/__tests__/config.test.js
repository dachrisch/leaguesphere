import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.resetModules();
});

describe('shared i18n configuration', () => {
  it('uses the German fallback, widget namespaces and legacy detector order', async () => {
    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.options.fallbackLng).toEqual(['de']);
    expect(i18n.options.defaultNS).toBe('ui');
    expect(i18n.options.ns).toEqual(['ui', 'validation', 'error']);
    expect(i18n.options.detection?.order).toEqual(['localStorage', 'navigator']);
    expect(i18n.options.detection?.lookupLocalStorage).toBe('i18nextLng');
    expect(i18n.options.interpolation?.escapeValue).toBe(false);
    expect(i18n.isInitialized).toBe(true);
  });

  it('starts the test configuration in German', async () => {
    const { default: initialization } = await import('../testConfig.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('de');
    expect(i18n.options.fallbackLng).toEqual(['de']);
  });

  it('loads every widget locale and namespace', async () => {
    const { default: initialization } = await import('../testConfig.js');
    const i18n = await initialization;

    for (const language of ['de', 'en']) {
      await i18n.changeLanguage(language);
      for (const namespace of ['ui', 'validation', 'error']) {
        expect(i18n.hasResourceBundle(language, namespace)).toBe(true);
      }
    }
    await i18n.changeLanguage('de');
  });
});
