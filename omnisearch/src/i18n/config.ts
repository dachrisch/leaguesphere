import { createI18n } from 'ls-i18n';
import type { Language } from 'ls-i18n';

import deUi from './locales/de/ui.json';
import enUi from './locales/en/ui.json';

export function normalizeLanguage(lang: string | undefined): Language {
  if (lang && lang.toLowerCase().startsWith('en')) {
    return 'en';
  }
  return 'de';
}

export const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// The page's <html lang> decides the widget language, so the header and the
// Django-rendered page always agree. The IIFE bundle cannot top-level await,
// so main.tsx waits on this promise before rendering.
const i18nReady = createI18n({
  resources,
  lng: normalizeLanguage(document.documentElement.lang),
  fallbackLng: 'de',
  namespaces: ['ui'],
  detectionOrder: [],
  caches: [],
});

export default i18nReady;
