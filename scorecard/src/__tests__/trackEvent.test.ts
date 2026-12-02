import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { trackEvent as legacyTrackEvent } from '../trackEvent.legacy';
import { trackEvent } from '../trackEvent';

const fetchMock = vi.fn();

function headersOf(index: number): Record<string, string> {
  return (fetchMock.mock.calls[index][1] as RequestInit).headers as Record<
    string,
    string
  >;
}

function clearCookies(): void {
  for (const cookie of document.cookie.split(';')) {
    const name = cookie.split('=')[0].trim();
    if (name) {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
    }
  }
}

describe('shared trackEvent', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    clearCookies();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('posts the legacy body and CSRF header', () => {
    document.cookie = 'csrftoken=csrf-value';
    trackEvent('gameday_created', { id: 1 });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/journey/events/',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({
          event_name: 'gameday_created',
          metadata: { id: 1 },
        }),
      })
    );
    expect(headersOf(0)).toEqual({
      'Content-Type': 'application/json',
      'X-CSRFToken': 'csrf-value',
    });
  });

  it('defaults metadata to an empty object', () => {
    trackEvent('plain');
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe(
      JSON.stringify({ event_name: 'plain', metadata: {} })
    );
  });

  it('logs and swallows rejections', async () => {
    const error = new Error('offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    trackEvent('event');
    await Promise.resolve();
    await Promise.resolve();
    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});

describe('legacy trackEvent', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    clearCookies();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('keeps the original body and CSRF header', () => {
    document.cookie = 'csrftoken=legacy-csrf';
    legacyTrackEvent('legacy_event', { x: 2 });

    expect(headersOf(0)).toEqual({
      'Content-Type': 'application/json',
      'X-CSRFToken': 'legacy-csrf',
    });
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe(
      'include'
    );
  });

  it('skips unrelated cookies and finds csrftoken', () => {
    document.cookie = 'other=1';
    document.cookie = 'csrftoken=legacy-second';
    legacyTrackEvent('event');
    expect(headersOf(0)['X-CSRFToken']).toBe('legacy-second');
  });

  it('omits the CSRF header and defaults metadata when absent', () => {
    legacyTrackEvent('legacy_plain');
    expect(headersOf(0)).toEqual({ 'Content-Type': 'application/json' });
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe(
      JSON.stringify({ event_name: 'legacy_plain', metadata: {} })
    );
  });

  it('logs and swallows rejections', async () => {
    const error = new Error('legacy-offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    legacyTrackEvent('event');
    await Promise.resolve();
    await Promise.resolve();
    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});
