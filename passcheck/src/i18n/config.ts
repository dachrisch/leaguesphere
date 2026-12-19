import { createI18n } from "ls-i18n";
import type { i18n as I18n } from "i18next";

import deUi from "./locales/de/ui.json";
import enUi from "./locales/en/ui.json";

const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// The bundle is an IIFE build, so this module cannot use a top-level await:
// it exports the init promise and the entry point renders once it resolves.
// Detection stays localStorage -> navigator (cookie precedence is Phase 5.1)
// and the fallback stays German.
const i18nReady: Promise<I18n> = createI18n({
  resources,
  fallbackLng: "de",
  namespaces: ["ui"],
  detectionOrder: ["localStorage", "navigator"],
});

export default i18nReady;
