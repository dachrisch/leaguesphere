import {afterAll, beforeAll, describe, expect, it, vi} from 'vitest';
import toLocalTime from '../time';
import i18n from '../../i18n/testConfig';

beforeAll(() => {
  vi.stubEnv('TZ', 'Europe/Berlin');
});

afterAll(() => {
  vi.unstubAllEnvs();
});

describe('toLocalTime', () => {
  it('renders a UTC ISO timestamp in the local time zone', () => {
    expect(toLocalTime('2026-08-15T08:05:00+00:00')).toBe('10:05');
  });

  it('passes through non-ISO values (already local wall-clock times)', () => {
    expect(toLocalTime('10:00')).toBe('10:00');
  });

  it('formats with the active language locale', async () => {
    const spy = vi.spyOn(Date.prototype, 'toLocaleTimeString');
    expect(toLocalTime('2026-08-15T08:05:00+00:00')).toBe('10:05');
    expect(spy).toHaveBeenLastCalledWith('de-DE', expect.any(Object));

    await i18n.changeLanguage('en');
    try {
      expect(toLocalTime('2026-08-15T08:05:00+00:00')).toBe('10:05');
      expect(spy).toHaveBeenLastCalledWith('en-GB', expect.any(Object));
    } finally {
      await i18n.changeLanguage('de');
      spy.mockRestore();
    }
  });

  it('returns an empty string for empty input', () => {
    expect(toLocalTime(null)).toBe('');
    expect(toLocalTime('')).toBe('');
  });
});