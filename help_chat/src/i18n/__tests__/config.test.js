import { render, screen } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ChatWidget from '../../ChatWidget.jsx';

afterEach(() => {
  delete window.navigator.language;
  vi.resetModules();
});

describe('shared i18n configuration', () => {
  it('stays German for an English browser and caches no language', async () => {
    Object.defineProperty(window.navigator, 'language', {
      value: 'en-US',
      configurable: true,
    });
    window.localStorage.clear();

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('de');
    expect(i18n.options.fallbackLng).toEqual(['de']);
    expect(i18n.options.defaultNS).toBe('ui');
    expect(i18n.options.ns).toEqual(['ui', 'validation', 'error']);
    expect(i18n.options.interpolation?.escapeValue).toBe(false);
    expect(i18n.isInitialized).toBe(true);
    expect(document.documentElement.lang).toBe('de');
    expect(window.localStorage.getItem('i18nextLng')).toBeNull();

    render(createElement(ChatWidget, { config: { ticketEnabled: false } }));

    expect(
      screen.getByRole('button', { name: 'Hilfe-Chat öffnen' }),
    ).toBeInTheDocument();
  });

  it('keeps a language cached by another app on this origin', async () => {
    window.localStorage.setItem('i18nextLng', 'en');

    const { default: initialization } = await import('../config.js');
    const i18n = await initialization;

    expect(i18n.language).toBe('de');
    expect(window.localStorage.getItem('i18nextLng')).toBe('en');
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
