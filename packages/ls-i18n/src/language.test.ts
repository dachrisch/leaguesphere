import { afterEach, describe, expect, it, vi } from 'vitest';

import { detectLanguage, readLanguageCookie, writeLanguage } from './language';

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState({}, '', '/');
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  localStorage.clear();
});

describe('readLanguageCookie', () => {
  it('reads and decodes the django_language cookie', () => {
    expect(readLanguageCookie('other=x; django_language=en; next=y')).toBe('en');
    expect(readLanguageCookie('django_language=de%2DDE')).toBe('de');
  });

  it('returns null for missing, unsupported, or malformed cookie values', () => {
    expect(readLanguageCookie('other=en')).toBeNull();
    expect(readLanguageCookie('django_language=fr')).toBeNull();
    expect(readLanguageCookie('django_language=%E0%A4%A')).toBeNull();
  });
});

describe('detectLanguage', () => {
  it('uses cookie before localStorage and navigator', () => {
    document.cookie = 'django_language=de; Path=/';
    localStorage.setItem('i18nextLng', 'en');
    vi.stubGlobal('navigator', { language: 'en-US' });

    expect(detectLanguage()).toBe('de');
  });

  it('uses localStorage when the cookie is missing or invalid', () => {
    localStorage.setItem('i18nextLng', 'en-US');
    vi.stubGlobal('navigator', { language: 'de-DE' });

    expect(detectLanguage()).toBe('en');
    localStorage.setItem('i18nextLng', 'fr');
    expect(detectLanguage()).toBe('de');
  });

  it('falls back to navigator then German when storage is unavailable', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => { throw new Error('storage disabled'); },
    });
    vi.stubGlobal('navigator', { language: 'en-US' });
    expect(detectLanguage()).toBe('en');

    vi.stubGlobal('navigator', { language: 'fr-FR' });
    expect(detectLanguage()).toBe('de');
  });
});

describe('writeLanguage', () => {
  it('writes a root-path SameSite cookie and localStorage, then updates html lang', () => {
    window.history.pushState({}, '', '/nested/page');
    writeLanguage('en');

    expect(document.cookie).toContain('django_language=en');
    expect(localStorage.getItem('i18nextLng')).toBe('en');
    expect(document.documentElement.lang).toBe('en');
  });

  it('adds Secure only for HTTPS', () => {
    const cookieSetter = vi.spyOn(Document.prototype, 'cookie', 'set');
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { protocol: 'https:' },
    });

    writeLanguage('de');

    expect(cookieSetter).toHaveBeenCalledWith(
      'django_language=de; Path=/; SameSite=Lax; Secure'
    );
  });
});
