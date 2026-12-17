import { getI18n } from 'react-i18next';

/** Intl locales for the languages the app ships. German is today's output. */
const LOCALES = {
  de: 'de-DE',
  en: 'en-GB',
};

/**
 * The Intl locale of the active language: `de-DE` keeps the German output
 * byte-identical, `en-GB` keeps the European day-first date and 24h clock.
 */
export function activeLocale() {
  const language = (getI18n()?.language ?? 'de').split('-')[0]; // pragma: no branch -- react-i18next has an instance once the app rendered
  return LOCALES[language] ?? LOCALES.de;
}
