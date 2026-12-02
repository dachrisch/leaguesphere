import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createTrackEvent, selectTrackEvent } from './trackEvent';

const fetchMock = vi.fn();

function requestInit(): RequestInit {
  return fetchMock.mock.calls[0][1] as RequestInit;
}

function headersOf(index: number): Record<string, string> {
  return (fetchMock.mock.calls[index][1] as RequestInit).headers as Record<
    string,
    string
  >;
}

describe('createTrackEvent (session-csrf)', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    for (const cookie of document.cookie.split(';')) {
      const name = cookie.split('=')[0].trim();
      if (name) {
        document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
      }
    }
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('posts the legacy body and CSRF header when the cookie exists', () => {
    document.cookie = 'csrftoken=abc123';
    createTrackEvent({ auth: 'session-csrf' })('gameday_created', {
      gameday_id: 7,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/journey/events/',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({
          event_name: 'gameday_created',
          metadata: { gameday_id: 7 },
        }),
      })
    );
    expect(headersOf(0)).toEqual({
      'Content-Type': 'application/json',
      'X-CSRFToken': 'abc123',
    });
  });

  it('skips unrelated cookies and finds csrftoken', () => {
    document.cookie = 'other=1';
    document.cookie = 'csrftoken=from-second-cookie';
    createTrackEvent({ auth: 'session-csrf' })('event');

    expect(headersOf(0)['X-CSRFToken']).toBe('from-second-cookie');
  });

  it('omits the CSRF header when there is no cookie string at all', () => {
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('');
    createTrackEvent({ auth: 'session-csrf' })('event');

    expect(headersOf(0)).toEqual({ 'Content-Type': 'application/json' });
  });

  it('omits the CSRF header when the cookie is absent', () => {
    createTrackEvent({ auth: 'session-csrf' })('event_without_csrf');

    expect(headersOf(0)).toEqual({ 'Content-Type': 'application/json' });
    expect(requestInit().credentials).toBe('include');
  });

  it('defaults metadata to an empty object', () => {
    createTrackEvent({ auth: 'session-csrf' })('event_only');

    expect(requestInit().body).toBe(
      JSON.stringify({ event_name: 'event_only', metadata: {} })
    );
  });

  it('logs and swallows fetch rejections', async () => {
    const error = new Error('offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});

    createTrackEvent({ auth: 'session-csrf' })('event');
    await Promise.resolve();
    await Promise.resolve();

    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});

describe('createTrackEvent (token)', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('sends the token header without credentials', () => {
    createTrackEvent({ auth: 'token', readToken: () => 'tok-1' })(
      'journey_event',
      { a: 1 }
    );

    expect(headersOf(0)).toEqual({
      Authorization: 'Token tok-1',
      'Content-Type': 'application/json',
    });
    expect(requestInit().credentials).toBeUndefined();
  });

  it('warns and does not fetch without a token', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    createTrackEvent({ auth: 'token', readToken: () => null })('event');

    expect(warn).toHaveBeenCalledWith(
      'trackEvent: No token found in localStorage'
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('defaults to the canonical token reader', () => {
    localStorage.setItem('token', 'canonical-token');
    createTrackEvent({ auth: 'token' })('event');

    expect(headersOf(0).Authorization).toBe('Token canonical-token');
  });

  it('logs and swallows fetch rejections', async () => {
    const error = new Error('offline');
    fetchMock.mockRejectedValue(error);
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});

    createTrackEvent({ auth: 'token', readToken: () => 'tok' })('event');
    await Promise.resolve();
    await Promise.resolve();

    expect(spy).toHaveBeenCalledWith('trackEvent error:', error);
  });
});

describe('selectTrackEvent', () => {
  it('selects the shared implementation when enabled', () => {
    const shared = vi.fn();
    const legacy = vi.fn();
    selectTrackEvent(true, shared, legacy)('e');

    expect(shared).toHaveBeenCalledWith('e');
    expect(legacy).not.toHaveBeenCalled();
  });

  it('selects the legacy implementation when disabled', () => {
    const shared = vi.fn();
    const legacy = vi.fn();
    selectTrackEvent(false, shared, legacy)('e');

    expect(legacy).toHaveBeenCalledWith('e');
    expect(shared).not.toHaveBeenCalled();
  });
});
