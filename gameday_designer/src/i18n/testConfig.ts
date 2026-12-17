import { testConfig } from 'ls-i18n';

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

// Tests assert English today, so they keep `lng: 'en'`. The shared helper is
// async, hence the top-level await: importers still get the instance itself.
export default await testConfig({
  resources,
  lng: 'en',
  fallbackLng: 'en',
  namespaces: ['ui', 'domain', 'validation', 'modal', 'error'],
  detectionOrder: [],
});
