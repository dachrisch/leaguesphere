export type Language = 'de' | 'en';

const LANGUAGE_COOKIE = 'django_language';
const LANGUAGE_STORAGE_KEY = 'i18nextLng';

function supportedLanguage(value: string | null | undefined): Language | null {
  if (value?.toLowerCase().startsWith('de')) {
    return 'de';
  }
  if (value?.toLowerCase().startsWith('en')) {
    return 'en';
  }
  return null;
}

export function readLanguageCookie(cookie?: string): Language | null {
  const cookieValue = cookie ?? (typeof document === 'undefined' ? '' : document.cookie);
  const value = cookieValue
    .split(';')
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${LANGUAGE_COOKIE}=`))
    ?.slice(LANGUAGE_COOKIE.length + 1);
  if (value === undefined) {
    return null;
  }
  try {
    return supportedLanguage(decodeURIComponent(value));
  } catch {
    return null;
  }
}

export function detectLanguage(): Language {
  const cookieLanguage = readLanguageCookie();
  if (cookieLanguage !== null) {
    return cookieLanguage;
  }

  try {
    const storageLanguage = supportedLanguage(localStorage.getItem(LANGUAGE_STORAGE_KEY));
    if (storageLanguage !== null) {
      return storageLanguage;
    }
  } catch {
    // Storage can be disabled by browser privacy settings.
  }

  const navigatorLanguage = typeof navigator === 'undefined' ? null : navigator.language;
  return supportedLanguage(navigatorLanguage) ?? 'de';
}

export function writeLanguage(language: Language): void {
  const secure =
    typeof window !== 'undefined' && window.location.protocol === 'https:' ? '; Secure' : '';
  if (typeof document !== 'undefined') {
    document.cookie = `${LANGUAGE_COOKIE}=${language}; Path=/; SameSite=Lax${secure}`;
  }
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Storage can be disabled by browser privacy settings.
  }
  if (typeof document !== 'undefined') {
    document.documentElement.lang = language;
  }
}
