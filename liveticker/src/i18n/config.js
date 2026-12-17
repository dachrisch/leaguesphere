import { createI18n } from 'ls-i18n';

import deUi from './locales/de/ui.json';
import enUi from './locales/en/ui.json';

const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// The legacy bundles are IIFE builds, so this module cannot use a top-level
// await: it exports the init promise and the entry points render once it
// resolves. The detection order is localStorage -> navigator (the cookie
// precedence decision is Phase 5.1) and the fallback stays German.
const i18nReady = createI18n({
  resources,
  fallbackLng: 'de',
  namespaces: ['ui'],
  detectionOrder: ['localStorage', 'navigator'],
});

export default i18nReady;
