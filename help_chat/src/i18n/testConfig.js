import { testConfig } from 'ls-i18n';

import deError from './locales/de/error.json';
import deUi from './locales/de/ui.json';
import deValidation from './locales/de/validation.json';
import enError from './locales/en/error.json';
import enUi from './locales/en/ui.json';
import enValidation from './locales/en/validation.json';

const resources = {
  de: { ui: deUi, validation: deValidation, error: deError },
  en: { ui: enUi, validation: enValidation, error: enError },
};

// Tests render the German source text by default; a test that needs English
// changes the language on this instance explicitly.
const i18n = await testConfig({
  resources,
  lng: 'de',
  fallbackLng: 'de',
  namespaces: ['ui', 'validation', 'error'],
  detectionOrder: [],
});

export default i18n;
