import { readLanguageCookie, type Language } from 'ls-i18n';

const STORAGE_KEY = 'i18nextLng';

const SUPPORTED: Language[] = ['de', 'en'];

function fromValue(value: string | null | undefined): Language | null {
  if (typeof value !== 'string') {
    return null;
  }
  const normalized = value.toLowerCase();
  return SUPPORTED.find((language) => normalized.startsWith(language)) ?? null;
}

/**
 * Cookie, then localStorage, then the browser language.
 *
 * The widget is embedded on third-party sites, often in an iframe: reading
 * `document.cookie` or `localStorage` can throw there, so every read is
 * guarded and a blocked source just falls through to the next one (German at
 * the end).
 */
export function detectShareLanguage(): Language {
  try {
    const cookie = readLanguageCookie();
    if (cookie !== null) {
      return cookie;
    }
  } catch {
    // Sandboxed iframes can deny document.cookie entirely.
  }
  try {
    const stored = fromValue(window.localStorage.getItem(STORAGE_KEY));
    if (stored !== null) {
      return stored;
    }
  } catch {
    // Blocked storage (third-party iframe, privacy mode).
  }
  return fromValue(typeof navigator === 'undefined' ? null : navigator.language) ?? 'de'; // pragma: no branch -- navigator exists in every browser; the guard is for a non-browser import
}
