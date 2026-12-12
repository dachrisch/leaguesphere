import { describe, expect, it } from 'vitest';

import { createI18n, I18N_NAMESPACES } from './createI18n';

const resources = {
  de: { common: { greeting: 'Hallo' }, ui: { title: 'Start' } },
  en: { common: { greeting: 'Hello' }, ui: { title: 'Home' } },
};

describe('createI18n', () => {
  it('creates a German-fallback instance with all shared namespaces and default detection', async () => {
    const instance = await createI18n({ resources });

    expect(I18N_NAMESPACES).toEqual([
      'common', 'ui', 'domain', 'validation', 'modal', 'error',
    ]);
    expect(instance.options.fallbackLng).toEqual(['de']);
    expect(instance.options.ns).toEqual(I18N_NAMESPACES);
    expect(instance.options.detection?.order).toEqual(['cookie', 'localStorage', 'navigator']);
    expect(instance.options.detection?.lookupCookie).toBe('django_language');
    expect(instance.options.defaultNS).toBe('common');
    expect(instance.t('greeting', { ns: 'common', lng: 'de' })).toBe('Hallo');
  });

  it('uses the first requested namespace when common is not included', async () => {
    const instance = await createI18n({
      resources: { de: { ui: { title: 'Start' } } },
      lng: 'de',
      namespaces: ['ui'],
    });

    expect(instance.options.defaultNS).toBe('ui');
  });

  it('accepts an explicit language and a caller-provided detector order', async () => {
    const instance = await createI18n({
      resources,
      lng: 'en',
      detectionOrder: ['localStorage', 'navigator'],
    });

    expect(instance.language).toBe('en');
    expect(instance.options.detection?.order).toEqual(['localStorage', 'navigator']);
  });

  it('registers the strict missing-key handler only when requested', async () => {
    const strict = await createI18n({ resources, lng: 'de', strict: true });
    expect(() => strict.t('missing', { ns: 'common' })).toThrow('common:missing');

    const normal = await createI18n({ resources, lng: 'de' });
    expect(normal.t('missing', { ns: 'common' })).toBe('missing');
  });
});
