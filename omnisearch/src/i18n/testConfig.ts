import { testConfig } from 'ls-i18n';

import { resources } from './config';

const i18n = await testConfig({
  resources,
  lng: 'de',
  fallbackLng: 'de',
  namespaces: ['ui'],
  detectionOrder: [],
});

export default i18n;
