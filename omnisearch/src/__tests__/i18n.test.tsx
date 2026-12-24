import { describe, expect, it } from 'vitest';

import i18nReady, { normalizeLanguage, resources } from '../i18n/config';

describe('omnisearch i18n', () => {
  it('normalizes the html lang value to de or en', () => {
    expect(normalizeLanguage('en-GB')).toBe('en');
    expect(normalizeLanguage('EN')).toBe('en');
    expect(normalizeLanguage('de-DE')).toBe('de');
    expect(normalizeLanguage(undefined)).toBe('de');
    expect(normalizeLanguage('')).toBe('de');
  });

  it('has matching German and English catalog keys and boots German', async () => {
    expect(Object.keys(resources.de.ui)).toEqual(
      Object.keys(resources.en.ui)
    );
    expect(Object.keys(resources.de.ui.search).sort()).toEqual(
      Object.keys(resources.en.ui.search).sort()
    );
    const i18n = await i18nReady;
    expect(i18n.t('ui:search.placeholder')).toBe(
      'Suchen: Seiten, Teams, Spieltage, Aktionen'
    );
    await i18n.changeLanguage('en');
    expect(i18n.t('ui:search.placeholder')).toBe(
      'Search: pages, teams, gamedays, actions'
    );
    await i18n.changeLanguage('de');
    expect(localStorage.getItem('i18nextLng')).toBeNull();
  });
});
