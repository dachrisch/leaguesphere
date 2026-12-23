import { afterEach, describe, expect, it, vi } from 'vitest';

import { createI18n, I18N_NAMESPACES } from './createI18n';

const resources = {
  de: { common: { greeting: 'Hallo' }, ui: { title: 'Start' } },
  en: { common: { greeting: 'Hello' }, ui: { title: 'Home' } },
};

afterEach(() => {
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  localStorage.clear();
});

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
    expect(instance.options.detection?.caches).toEqual(['localStorage']);
    expect(instance.options.defaultNS).toBe('common');
    expect(instance.t('greeting', { ns: 'common', lng: 'de' })).toBe('Hallo');
  });

  it('initializes safely when no document exists', async () => {
    vi.stubGlobal('document', undefined);
    try {
      const instance = await createI18n({ resources, lng: 'de' });
      expect(instance.language).toBe('de');
      await instance.changeLanguage('en');
    } finally {
      vi.unstubAllGlobals();
    }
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
    await instance.changeLanguage('de');
    expect(document.documentElement.lang).toBe('de');
  });

  it('lets callers disable language caching', async () => {
    const instance = await createI18n({
      resources,
      lng: 'de',
      detectionOrder: [],
      caches: [],
    });

    expect(instance.options.detection?.caches).toEqual([]);
    expect(localStorage.getItem('i18nextLng')).toBeNull();
  });

  it('normalizes a regional browser language to the catalog language', async () => {
    const instance = await createI18n({ resources });

    expect(instance.language).toBe('en');
  });

  it('lets the django_language cookie win over localStorage', async () => {
    document.cookie = 'django_language=de; Path=/';
    localStorage.setItem('i18nextLng', 'en');
    try {
      const instance = await createI18n({ resources });
      expect(instance.language).toBe('de');
    } finally {
      document.cookie = 'django_language=; Path=/; Max-Age=0';
      localStorage.clear();
    }
  });

  it('registers the strict missing-key handler only when requested', async () => {
    const strict = await createI18n({ resources, lng: 'de', strict: true });
    expect(() => strict.t('missing', { ns: 'common' })).toThrow('common:missing');

    const normal = await createI18n({ resources, lng: 'de' });
    expect(normal.t('missing', { ns: 'common' })).toBe('missing');
  });
});
