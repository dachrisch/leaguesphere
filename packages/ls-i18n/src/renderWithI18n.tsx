import type { ReactElement } from 'react';
import { render, type RenderOptions } from '@testing-library/react';
import { I18nextProvider } from 'react-i18next';

import { createI18n, type CreateI18nOptions } from './createI18n';

export type RenderWithI18nOptions = Omit<RenderOptions, 'wrapper'> & CreateI18nOptions;

export async function renderWithI18n(
  ui: ReactElement,
  {
    resources,
    lng,
    fallbackLng,
    namespaces,
    detectionOrder,
    strict,
    ...renderOptions
  }: RenderWithI18nOptions,
) {
  const i18n = await createI18n({ resources, lng: lng ?? 'de', fallbackLng, namespaces, detectionOrder, strict });
  const result = render(
    <I18nextProvider i18n={i18n}>{ui}</I18nextProvider>,
    renderOptions,
  );
  return { ...result, i18n };
}
