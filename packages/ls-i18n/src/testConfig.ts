import { createI18n, type CreateI18nOptions } from './createI18n';

export type TestI18nOptions = Omit<CreateI18nOptions, 'lng'> & { lng?: CreateI18nOptions['lng'] };

export function testConfig(options: TestI18nOptions) {
  return createI18n({ ...options, lng: options.lng ?? 'de' });
}
