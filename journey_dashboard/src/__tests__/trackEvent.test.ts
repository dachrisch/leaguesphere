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

describe('shared trackEvent (token)', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('sends the canonical token without credentials', () => {
    localStorage.setItem('token', 'canonical');
    trackEvent('event', { a: 1 });

    expect(headersOf(0)).toEqual({
      Authorization: 'Token canonical',
      'Content-Type': 'application/json',
    });
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBeUndefined();
  });

  it('warns and does not fetch without a token', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    trackEvent('event');

    expect(warn).toHaveBeenCalledWith(
      'trackEvent: No token found in localStorage'
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('logs and swallows rejections', async () => {
    localStorage.setItem('token', 'tok');
    const error = new Error('offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    trackEvent('event');
    await Promise.resolve();
    await Promise.resolve();
    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});

describe('legacy trackEvent (token)', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('keeps the original token request', () => {
    localStorage.setItem('token', 'legacy-token');
    legacyTrackEvent('legacy_event');

    expect(headersOf(0)).toEqual({
      Authorization: 'Token legacy-token',
      'Content-Type': 'application/json',
    });
  });

  it('warns without a token', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    legacyTrackEvent('legacy_plain');
    expect(warn).toHaveBeenCalledWith(
      'trackEvent: No token found in localStorage'
    );
  });

  it('logs and swallows rejections', async () => {
    localStorage.setItem('token', 'tok');
    const error = new Error('legacy-offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    legacyTrackEvent('event');
    await Promise.resolve();
    await Promise.resolve();
    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});
