import { testConfig } from "ls-i18n";
import type { i18n as I18n } from "i18next";

import deUi from "./locales/de/ui.json";
import enUi from "./locales/en/ui.json";

const resources = {
  de: { ui: deUi },
  en: { ui: enUi },
};

// Tests keep the German default the app had before extraction; a test that
// needs English changes the language explicitly.
const i18n: I18n = await testConfig({
  resources,
  lng: "de",
  fallbackLng: "de",
  namespaces: ["ui"],
  detectionOrder: [],
});

export default i18n;
