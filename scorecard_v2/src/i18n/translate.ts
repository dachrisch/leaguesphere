import { getI18n } from "react-i18next";

/** Intl locales of the languages the app ships. */
const LOCALES: Record<string, string> = {
  de: "de-DE",
  en: "en-GB",
};

/**
 * The Intl locale of the active language: `de-DE` keeps the German output,
 * `en-GB` keeps the European day-first date and the 24h clock.
 */
export function activeLocale(): string {
  const language = (getI18n()?.language ?? "de").split("-")[0];
  return LOCALES[language] ?? LOCALES.de;
}

/**
 * Translate outside React (session helpers, error mapping, pure functions).
 *
 * The active instance is the one `main.tsx` (or the test setup) initialized.
 * Before that there is nothing to translate into, so the key itself is the
 * honest fallback.
 */
export function t(
  key: string,
  options?: Record<string, string | number>,
): string {
  const i18n = getI18n();
  if (i18n === undefined) {
    return key;
  }
  return options === undefined ? i18n.t(key) : i18n.t(key, options);
}
