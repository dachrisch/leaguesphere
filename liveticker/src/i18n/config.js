import { createI18n } from 'ls-i18n';

import deUi from './locales/de/ui.json';
import enUi from './locales/en/ui.json';

const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// The legacy bundles are IIFE builds, so this module cannot use a top-level
// await: it exports the init promise and the entry points render once it
// resolves. Detection is the shared cookie -> localStorage -> navigator order
// (the django_language cookie wins) and the fallback stays German.
const i18nReady = createI18n({
  resources,
  fallbackLng: 'de',
  namespaces: ['ui'],
});

export default i18nReady;
