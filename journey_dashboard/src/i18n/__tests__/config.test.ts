import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.resetModules();
});

describe('shared i18n configuration', () => {
  it('uses the shared German fallback, dashboard namespaces, and detector order', async () => {
    const { default: initialization } = await import('../config');
    const i18n = await initialization;

    expect(i18n.options.fallbackLng).toEqual(['de']);
    expect(i18n.options.defaultNS).toBe('ui');
    expect(i18n.options.ns).toEqual(['ui', 'domain', 'validation', 'modal', 'error']);
    expect(i18n.options.detection?.order).toEqual(['cookie', 'localStorage', 'navigator']);
    expect(i18n.options.detection?.lookupLocalStorage).toBe('i18nextLng');
    expect(i18n.options.interpolation?.escapeValue).toBe(false);
    expect(i18n.isInitialized).toBe(true);
  });

  it('retains English in the dashboard test configuration', async () => {
    const { default: initialization } = await import('../testConfig');
    const i18n = await initialization;
    expect(i18n.language).toBe('en');
    expect(i18n.options.fallbackLng).toEqual(['en']);
  });

  it('updates the html lang attribute whenever the language changes', async () => {
    const { default: initialization } = await import('../config');
    const i18n = await initialization;
    await i18n.changeLanguage('en');
    expect(document.documentElement.lang).toBe('en');
    await i18n.changeLanguage('de');
    expect(document.documentElement.lang).toBe('de');
  });

  it('loads each dashboard locale and namespace', async () => {
    const { default: initialization } = await import('../config');
    const i18n = await initialization;

    for (const language of ['de', 'en']) {
      await i18n.changeLanguage(language);
      for (const namespace of ['ui', 'domain', 'validation', 'modal', 'error']) {
        expect(i18n.hasResourceBundle(language, namespace)).toBe(true);
      }
    }
  });
});
