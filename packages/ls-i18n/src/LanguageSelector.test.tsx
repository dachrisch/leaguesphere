import { fireEvent, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { LanguageSelector } from './LanguageSelector';
import { renderWithI18n } from './renderWithI18n';

const resources = {
  de: { ui: { label: { language: 'Sprache', german: 'Deutsch', english: 'Englisch' } } },
  en: { ui: { label: { language: 'Language', german: 'German', english: 'English' } } },
};

afterEach(() => {
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  localStorage.clear();
});

describe('LanguageSelector', () => {
  it('renders nothing while hidden', async () => {
    const { container } = await renderWithI18n(<LanguageSelector hidden />, { resources, lng: 'de' });
    expect(container.innerHTML).toBe('');
  });

  it('shows English as selected when initialized in English', async () => {
    await renderWithI18n(<LanguageSelector />, { resources, lng: 'en' });
    expect(screen.getByRole<HTMLSelectElement>('combobox', { name: 'Language' }).value).toBe('en');
  });

  it('switches language and persists cookie, localStorage, and html lang', async () => {
    const { i18n } = await renderWithI18n(<LanguageSelector />, { resources, lng: 'de' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Sprache' }), {
      target: { value: 'en' },
    });

    expect(i18n.language).toBe('en');
    expect(localStorage.getItem('i18nextLng')).toBe('en');
    expect(document.cookie).toContain('django_language=en');
    expect(document.documentElement.lang).toBe('en');
  });

  it('updates the cookie when switched from a nested SPA route', async () => {
    window.history.pushState({}, '', '/gameday/42/tracking');
    const { i18n } = await renderWithI18n(<LanguageSelector />, { resources, lng: 'de' });

    fireEvent.change(screen.getByRole('combobox', { name: 'Sprache' }), {
      target: { value: 'en' },
    });

    expect(i18n.language).toBe('en');
    // Path=/ keeps the cookie readable for the next /api/ request and page.
    expect(document.cookie).toContain('django_language=en');
  });
});
