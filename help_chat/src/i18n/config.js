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

// The django_language cookie keeps precedence only from Phase 5 on, so the
// widget keeps its legacy detection order for now.
//
// The bundle is an IIFE, which cannot contain top-level await, so this module
// exports the pending initialization and main.jsx renders once it resolves.
const i18nReady = createI18n({
  resources,
  fallbackLng: 'de',
  namespaces,
  detectionOrder: ['localStorage', 'navigator'],
});

export default i18nReady;
