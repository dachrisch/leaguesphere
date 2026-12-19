import { getI18n } from "react-i18next";

/**
 * Translate outside React (validation messages, API fallbacks, pure helpers).
 *
 * The active instance is the one `index.tsx` (or the test setup) initialized.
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
