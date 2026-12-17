import { createI18n } from 'ls-i18n';

import { detectShareLanguage } from './detection';
import deUi from './locales/de/ui.json';
import enUi from './locales/en/ui.json';

const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// The language is resolved ourselves (cookie -> localStorage -> navigator,
// every read guarded) and handed to the shared factory, so the detector's
// own unguarded reads never run. The build is ESM, so a top-level await is fine.
const i18n = await createI18n({
  resources,
  fallbackLng: 'de',
  namespaces: ['ui'],
  lng: detectShareLanguage(),
  detectionOrder: [],
});

export default i18n;
