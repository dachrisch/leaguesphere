import i18next, { type Resource } from 'i18next';
import { initReactI18next } from 'react-i18next';
import LanguageDetector from 'i18next-browser-languagedetector';

import type { Language } from './language';

export const I18N_NAMESPACES = [
  'common',
  'ui',
  'domain',
  'validation',
  'modal',
  'error',
] as const;

export type Namespace = (typeof I18N_NAMESPACES)[number];

export interface CreateI18nOptions {
  resources: Resource;
  lng?: Language;
  fallbackLng?: Language;
  namespaces?: readonly Namespace[];
  detectionOrder?: readonly string[];
  caches?: readonly string[];
  strict?: boolean;
}

export async function createI18n({
  resources,
  lng,
  fallbackLng = 'de',
  namespaces = I18N_NAMESPACES,
  detectionOrder = ['cookie', 'localStorage', 'navigator'],
  caches = ['localStorage'],
  strict = false,
}: CreateI18nOptions) {
  const instance = i18next.createInstance();
  const initOptions = {
    resources,
    ...(lng === undefined ? {} : { lng }),
    fallbackLng,
    defaultNS: namespaces.includes('common') ? 'common' : namespaces[0],
    ns: [...namespaces],
    detection: {
      order: [...detectionOrder],
      lookupCookie: 'django_language',
      lookupLocalStorage: 'i18nextLng',
      caches: [...caches],
      // The catalogs exist per language, not per region: a detected "en-US"
      // or "de-DE" becomes "en" / "de" so i18n.language and <html lang> match
      // the keys the selector and the catalogs use.
      convertDetectedLanguage: (detected: string) => detected.split('-')[0],
    },
    interpolation: { escapeValue: false },
    saveMissing: strict,
    ...(strict
      ? {
          missingKeyHandler: (_languages: readonly string[], namespace: string, key: string) => {
            throw new Error(`Missing translation key: ${namespace}:${key}`);
          },
        }
      : {}),
  };

  await instance.use(LanguageDetector).use(initReactI18next).init(initOptions);
  instance.on('languageChanged', (language) => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = language;
    }
  });
  if (typeof document !== 'undefined') {
    document.documentElement.lang = instance.language;
  }
  return instance;
}
