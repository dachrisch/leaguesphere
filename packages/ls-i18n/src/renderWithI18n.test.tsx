import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useTypedTranslation } from './useTypedTranslation';
import { renderWithI18n } from './renderWithI18n';

const resources = { de: { common: { hello: 'Hallo' } }, en: { common: { hello: 'Hello' } } };

function Greeting() {
  const { t } = useTypedTranslation('common');
  return <span>{t('hello')}</span>;
}

describe('renderWithI18n', () => {
  it('renders children with the requested language', async () => {
    const { i18n } = await renderWithI18n(<Greeting />, { resources, lng: 'en' });
    expect(screen.getByText('Hello').textContent).toBe('Hello');
    expect(i18n.language).toBe('en');
  });

  it('uses German when no test language is provided', async () => {
    await renderWithI18n(<Greeting />, { resources });
    expect(screen.getByText('Hallo').textContent).toBe('Hallo');
  });
});
