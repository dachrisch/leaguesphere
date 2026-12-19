import { describe, expect, it, vi } from 'vitest';
import { getI18n } from 'react-i18next';

import { t } from '../translate';

vi.mock('react-i18next', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-i18next')>();
  return { ...actual, getI18n: vi.fn(actual.getI18n) };
});

describe('t', () => {
  it('returns the key before an i18n instance exists', () => {
    // react-i18next types getI18n as always returning an instance, but it
    // returns undefined until the app initializes i18n; exercise that fallback.
    vi.mocked(getI18n).mockReturnValueOnce(
      undefined as unknown as ReturnType<typeof getI18n>,
    );

    expect(t('ui:common.back')).toBe('ui:common.back');
  });

  it('translates without options', () => {
    expect(t('ui:common.back')).toBe('Zurück');
  });

  it('interpolates options', () => {
    expect(t('ui:gameCard.header', { time: '13:30', field: 2 })).toBe(
      '13:30 Uhr: Feld 2',
    );
  });
});
