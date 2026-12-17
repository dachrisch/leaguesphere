import { createI18n } from 'ls-i18n';

import deDomain from './locales/de/domain.json';
import deError from './locales/de/error.json';
import deModal from './locales/de/modal.json';
import deUi from './locales/de/ui.json';
import deValidation from './locales/de/validation.json';
import enDomain from './locales/en/domain.json';
import enError from './locales/en/error.json';
import enModal from './locales/en/modal.json';
import enUi from './locales/en/ui.json';
import enValidation from './locales/en/validation.json';

const namespaces = ['ui', 'domain', 'validation', 'modal', 'error'] as const;
const resources = {
  de: {
    ui: deUi,
    domain: deDomain,
    validation: deValidation,
    modal: deModal,
    error: deError,
  },
  en: {
    ui: enUi,
    domain: enDomain,
    validation: enValidation,
    modal: enModal,
    error: enError,
  },
};

// Detection order is unchanged from the local config: localStorage, then
// navigator. Cookie precedence is a Phase 5.1 decision.
const i18n = await createI18n({
  resources,
  fallbackLng: 'de',
  namespaces,
  detectionOrder: ['localStorage', 'navigator'],
});

export default i18n;
