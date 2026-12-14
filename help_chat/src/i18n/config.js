import { createI18n } from 'ls-i18n';

import deError from './locales/de/error.json';
import deUi from './locales/de/ui.json';
import deValidation from './locales/de/validation.json';
import enError from './locales/en/error.json';
import enUi from './locales/en/ui.json';
import enValidation from './locales/en/validation.json';

export const namespaces = ['ui', 'validation', 'error'];

export const resources = {
  de: { ui: deUi, validation: deValidation, error: deError },
  en: { ui: enUi, validation: enValidation, error: enError },
};

// English is not exposed yet: Phase 5.1 adds the language UX and re-enables
// detection with the django_language cookie taking precedence. Until then the
// widget is pinned to German so a browser locale cannot switch it.
function readCachedLanguage() {
  try {
    return window.localStorage.getItem('i18nextLng');
  } catch {
    return null;
  }
}

function restoreCachedLanguage(value) {
  try {
    if (value === null) {
      window.localStorage.removeItem('i18nextLng');
    } else {
      window.localStorage.setItem('i18nextLng', value);
    }
  } catch {
    // Storage disabled by the browser: nothing was cached either.
  }
}

const cachedLanguage = readCachedLanguage();

// The bundle is an IIFE, which cannot contain top-level await, so this module
// exports the pending initialization and main.jsx renders once it resolves.
const i18nReady = createI18n({
  resources,
  lng: 'de',
  fallbackLng: 'de',
  namespaces,
}).then((i18n) => {
  // createI18n always installs the caching language detector. Until 5.1 the
  // widget must not leave a cached language behind - it would also overwrite
  // another app's preference on this origin - so the previous value is restored.
  restoreCachedLanguage(cachedLanguage);
  return i18n;
});

export default i18nReady;
