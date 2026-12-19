import { render, screen } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ChatWidget from '../../ChatWidget.jsx';

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  window.localStorage.clear();
  vi.resetModules();
});

describe('shared i18n configuration', () => {
  it('stays German for a German browser and renders the widget', async () => {
    vi.stubGlobal('navigator', { language: 'de-DE', languages: ['de-DE'] });

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('de');
    expect(i18n.options.fallbackLng).toEqual(['de']);
    expect(i18n.options.defaultNS).toBe('ui');
    expect(i18n.options.ns).toEqual(['ui', 'validation', 'error']);
    expect(i18n.options.interpolation?.escapeValue).toBe(false);
    expect(i18n.isInitialized).toBe(true);
    expect(document.documentElement.lang).toBe('de');

    render(createElement(ChatWidget, { config: { ticketEnabled: false } }));

    expect(
      screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }),
    ).toBeInTheDocument();
  });

  it('prefers the django_language cookie over localStorage', async () => {
    document.cookie = 'django_language=de; Path=/';
    window.localStorage.setItem('i18nextLng', 'en');

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('de');
  });

  it('honours an English cookie over a German cache', async () => {
    document.cookie = 'django_language=en; Path=/';
    window.localStorage.setItem('i18nextLng', 'de');

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('en');
  });

  it('uses localStorage when the cookie is missing', async () => {
    window.localStorage.setItem('i18nextLng', 'en');

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('en');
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
