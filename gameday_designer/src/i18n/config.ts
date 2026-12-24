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

// The designer is embedded in a Django page: the server already chose the
// language and wrote it to <html lang>. Follow it, so header, footer and app
// always agree. Detecting it again here (localStorage, navigator) can differ
// once the django_language session cookie is gone. An unsupported or missing
// value falls through to the shared detection order.
const pageLanguage = (['de', 'en'] as const).find(
  (language) => language === document.documentElement.lang,
);

const i18n = await createI18n({
  resources,
  fallbackLng: 'de',
  namespaces,
  lng: pageLanguage,
});

export default i18n;
