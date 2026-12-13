import { afterEach, describe, expect, it, vi } from 'vitest';

import { LsApiError } from './error';
import { createClient, parseRetryAfter, setLanguageProvider } from './http';
import type { Fetcher } from './types';

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

function capture(): { fetcher: Fetcher; calls: { url: string; init?: RequestInit }[] } {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fetcher: Fetcher = async (input, init) => {
    calls.push({ url: String(input), init });
    return json({ ok: true });
  };
  return { fetcher, calls };
}

afterEach(() => {
  setLanguageProvider(undefined);
  vi.unstubAllGlobals();
});

describe('request URL and query', () => {
  it('uses the path unchanged when no baseURL is configured', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('GET', '/api/thing');
    expect(calls[0].url).toBe('/api/thing');
    // GET is implicit for fetch; adding a method key would be a wire diff.
    expect(calls[0].init?.method).toBeUndefined();
  });

  it('prefixes a configured baseURL', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher, baseURL: '/api' });
    await client.request('GET', '/thing');
    expect(calls[0].url).toBe('/api/thing');
  });

  it('honours a per-request baseURL string and null override', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher, baseURL: '/api' });
    await client.request('GET', '/thing', { baseURL: '/other' });
    await client.request('GET', '/thing', { baseURL: null });
    expect(calls[0].url).toBe('/other/thing');
    expect(calls[1].url).toBe('/thing');
  });

  it('appends params, skipping null and undefined values', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('GET', '/api/thing', {
      params: { a: 1, b: 'two', c: true, skip: null, gone: undefined },
    });
    expect(calls[0].url).toBe('/api/thing?a=1&b=two&c=true');
  });

  it('uses & when the path already has a query string, and adds nothing when empty', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('GET', '/api/thing?x=1', { params: { y: 2 } });
    await client.request('GET', '/api/thing', { params: { y: undefined } });
    expect(calls[0].url).toBe('/api/thing?x=1&y=2');
    expect(calls[1].url).toBe('/api/thing');
  });
});

describe('headers, auth, csrf, device and credentials', () => {
  it('merges config headers with per-request overrides', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({
      fetcher,
      headers: { Accept: 'application/json', 'X-A': 'config' },
    });
    await client.request('GET', '/x', { headers: { 'X-A': 'request', 'X-B': 'b' } });
    expect(calls[0].init?.headers).toEqual({
      Accept: 'application/json',
      'X-A': 'request',
      'X-B': 'b',
    });
  });

  it('adds Accept-Language when a language provider is set', async () => {
    const { fetcher, calls } = capture();
    setLanguageProvider(() => 'en');
    await createClient({ fetcher }).request('GET', '/x');
    expect((calls[0].init?.headers as Record<string, string>)['Accept-Language']).toBe('en');
  });

  it('preserves an explicit Accept-Language header over the provider value', async () => {
    const provider = vi.fn(() => 'de');
    const { fetcher, calls } = capture();
    setLanguageProvider(provider);
    await createClient({ fetcher }).request('GET', '/x', {
      headers: { 'Accept-Language': 'en' },
    });
    expect((calls[0].init?.headers as Record<string, string>)['Accept-Language']).toBe('en');
    expect(provider).not.toHaveBeenCalled();
  });

  it('preserves a lowercase accept-language header without adding a duplicate', async () => {
    const provider = vi.fn(() => 'de');
    const { fetcher, calls } = capture();
    setLanguageProvider(provider);
    await createClient({ fetcher }).request('GET', '/x', {
      headers: { 'accept-language': 'en' },
    });
    expect(calls[0].init?.headers).toEqual({ 'accept-language': 'en' });
    expect(provider).not.toHaveBeenCalled();
  });

  it('adds an Authorization header only when configured', async () => {
    const withAuth = capture();
    await createClient({ fetcher: withAuth.fetcher, authorization: 'Token abc' }).request(
      'GET',
      '/x'
    );
    expect((withAuth.calls[0].init?.headers as Record<string, string>).Authorization).toBe(
      'Token abc'
    );

    const withoutAuth = capture();
    await createClient({ fetcher: withoutAuth.fetcher }).request('GET', '/x');
    expect(withoutAuth.calls[0].init?.headers).toEqual({});
  });

  it('adds the CSRF header on unsafe methods only, and only for a present cookie', async () => {
    const csrf = {
      cookieName: 'csrftoken',
      headerName: 'X-CSRFToken',
      getCookie: vi.fn((name: string) => (name === 'csrftoken' ? 'csrf-value' : null)),
    };
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher, csrf });
    await client.request('POST', '/x');
    await client.request('GET', '/x');

    csrf.getCookie.mockReturnValueOnce(null);
    await client.request('PUT', '/x');

    expect((calls[0].init?.headers as Record<string, string>)['X-CSRFToken']).toBe(
      'csrf-value'
    );
    expect(calls[1].init?.headers).toEqual({});
    expect(calls[2].init?.headers).toEqual({});
    expect(csrf.getCookie).toHaveBeenCalledTimes(2);
  });

  it('adds the device header only for a configured name and a non-null id', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher, deviceHeaderName: 'X-Scorecard-Device' });
    await client.request('GET', '/x', { deviceId: 'phone-1' });
    await client.request('GET', '/x', { deviceId: null });
    await client.request('GET', '/x');
    await createClient({ fetcher }).request('GET', '/x', { deviceId: 'ignored' });

    expect((calls[0].init?.headers as Record<string, string>)['X-Scorecard-Device']).toBe(
      'phone-1'
    );
    expect(calls[1].init?.headers).toEqual({});
    expect(calls[2].init?.headers).toEqual({});
    expect(calls[3].init?.headers).toEqual({});
  });

  it('uses config credentials, request overrides, cache and signal', async () => {
    const { fetcher, calls } = capture();
    const controller = new AbortController();
    const client = createClient({ fetcher, credentials: 'include', cache: 'no-cache' });
    await client.request('GET', '/x');
    await client.request('GET', '/x', {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: controller.signal,
    });
    expect(calls[0].init?.credentials).toBe('include');
    expect(calls[0].init?.cache).toBe('no-cache');
    expect(calls[1].init?.credentials).toBe('same-origin');
    expect(calls[1].init?.cache).toBe('no-store');
    expect(calls[1].init?.signal).toBe(controller.signal);
  });
});

describe('body serialisation', () => {
  it('stringifies a JSON body and sets Content-Type once', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('POST', '/x', { body: { a: 1 } });
    expect(calls[0].init?.method).toBe('POST');
    expect(calls[0].init?.body).toBe('{"a":1}');
    expect((calls[0].init?.headers as Record<string, string>)['Content-Type']).toBe(
      'application/json'
    );
  });

  it('does not overwrite a caller-supplied Content-Type', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('POST', '/x', {
      body: { a: 1 },
      headers: { 'Content-Type': 'text/plain' },
    });
    expect((calls[0].init?.headers as Record<string, string>)['Content-Type']).toBe(
      'text/plain'
    );
  });

  it('passes a raw body through without adding Content-Type', async () => {
    const { fetcher, calls } = capture();
    const client = createClient({ fetcher });
    await client.request('POST', '/x', { rawBody: 'RAW' });
    expect(calls[0].init?.body).toBe('RAW');
    expect(calls[0].init?.headers).toEqual({});
  });

  it('omits the body entirely when neither form is supplied', async () => {
    const { fetcher, calls } = capture();
    await createClient({ fetcher }).request('GET', '/x');
    expect(calls[0].init?.body).toBeUndefined();
  });
});

describe('responses and errors', () => {
  it('parses a JSON body and returns undefined for 204/empty/non-JSON bodies', async () => {
    const responses = [
      json({ value: 1 }),
      new Response(null, { status: 204 }),
      new Response('', { status: 200 }),
      new Response('plain text', { status: 200 }),
    ];
    const fetcher: Fetcher = async () => responses.shift() as Response;
    const client = createClient({ fetcher });
    expect(await client.request('GET', '/json')).toEqual({ value: 1 });
    expect(await client.request('GET', '/204')).toBeUndefined();
    expect(await client.request('GET', '/empty')).toBeUndefined();
    expect(await client.request('GET', '/text')).toBe('plain text');
  });

  it('keeps the HTTP status when the error body cannot be read', async () => {
    const boom = () => {
      throw new TypeError('terminated');
    };
    const stub = {
      ok: false,
      status: 503,
      statusText: 'Unavailable',
      headers: new Headers(),
      json: async () => boom(),
      text: async () => boom(),
    } as unknown as Response;
    const fetcher: Fetcher = async () => stub;
    await expect(
      createClient({ fetcher }).request('GET', '/x')
    ).rejects.toMatchObject({ status: 503, body: null });
  });

  it('runs the 401 callback before strict JSON parsing of an error body', async () => {
    const onUnauthorized = vi.fn();
    const fetcher: Fetcher = async () =>
      new Response('not-json', { status: 401, statusText: 'Unauthorized' });
    await expect(
      createClient({ fetcher, strictJson: true, onUnauthorized }).request('GET', '/x')
    ).rejects.toMatchObject({ name: 'LsApiError', status: 401 });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('tolerates an error-only stub with no body methods', async () => {
    const stub = { ok: false, status: 403, statusText: 'Forbidden' } as unknown as Response;
    const fetcher: Fetcher = async () => stub;
    await expect(
      createClient({ fetcher, strictJson: true }).request('GET', '/x')
    ).rejects.toMatchObject({ status: 403, message: 'HTTP 403' });
  });

  it('rethrows a JSON parse failure verbatim when strictJson is set', async () => {
    const fetcher: Fetcher = async () => new Response('not-json', { status: 200 });
    await expect(
      createClient({ fetcher, strictJson: true }).request('GET', '/x')
    ).rejects.toBeInstanceOf(SyntaxError);
  });

  it('handles a minimal fetch stub with no clone() on a non-JSON body', async () => {
    const stub = {
      ok: true,
      status: 200,
      headers: new Headers(),
      json: async () => {
        throw new SyntaxError('not json');
      },
      text: async () => 'plain from stub',
    } as unknown as Response;
    const fetcher: Fetcher = async () => stub;
    expect(await createClient({ fetcher }).request('GET', '/x')).toBe(
      'plain from stub'
    );
  });

  it('throws with status, body, message and retry-after on a non-ok response', async () => {
    const fetcher: Fetcher = async () =>
      json({ detail: 'slow down' }, 429, { 'Retry-After': '7' });
    const client = createClient({ fetcher });
    await expect(client.request('GET', '/x')).rejects.toMatchObject({
      name: 'LsApiError',
      status: 429,
      detail: 'slow down',
      retryAfterSeconds: 7,
      body: { detail: 'slow down' },
    });
  });

  it('uses an app-supplied error message factory when present', async () => {
    const fetcher: Fetcher = async () => json({}, 500);
    const client = createClient({
      fetcher,
      errorMessage: (response) => `Failed to load: ${response.statusText}`,
    });
    await expect(client.request('GET', '/x')).rejects.toThrow('Failed to load:');
  });

  it('invokes onUnauthorized only for 401 and tolerates an absent callback', async () => {
    const onUnauthorized = vi.fn();
    const unauthorized: Fetcher = async () => json({}, 401);
    const client = createClient({ fetcher: unauthorized, onUnauthorized });
    await expect(client.request('GET', '/x')).rejects.toBeInstanceOf(LsApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);

    onUnauthorized.mockClear();
    const forbidden: Fetcher = async () => json({}, 403);
    await expect(
      createClient({ fetcher: forbidden, onUnauthorized }).request('GET', '/x')
    ).rejects.toBeInstanceOf(LsApiError);
    expect(onUnauthorized).not.toHaveBeenCalled();

    await expect(createClient({ fetcher: unauthorized }).request('GET', '/x')).rejects.toBeInstanceOf(
      LsApiError
    );
  });

  it('reports a fetch rejection as status 0, for Error and non-Error values', async () => {
    const errorFetcher: Fetcher = async () => {
      throw new Error('offline');
    };
    await expect(
      createClient({ fetcher: errorFetcher }).request('GET', '/x')
    ).rejects.toMatchObject({ status: 0, message: 'offline' });

    const stringFetcher: Fetcher = async () => {
      throw 'down';
    };
    await expect(
      createClient({ fetcher: stringFetcher }).request('GET', '/x')
    ).rejects.toMatchObject({ status: 0, message: 'down' });
  });

  it('falls back to the global fetch when no fetcher is configured', async () => {
    const globalFetch = vi.fn(async () => json({ from: 'global' }));
    vi.stubGlobal('fetch', globalFetch);
    const result = await createClient().request('GET', '/x');
    expect(result).toEqual({ from: 'global' });
    expect(globalFetch).toHaveBeenCalledTimes(1);
  });
});

describe('parseRetryAfter', () => {
  it('returns null for a missing or invalid header', () => {
    expect(parseRetryAfter(new Response(null, { status: 429 }))).toBeNull();
    expect(
      parseRetryAfter(new Response(null, { status: 429, headers: { 'Retry-After': 'abc' } }))
    ).toBeNull();
    expect(
      parseRetryAfter(new Response(null, { status: 429, headers: { 'Retry-After': '-1' } }))
    ).toBeNull();
  });

  it('parses a non-negative integer header', () => {
    expect(
      parseRetryAfter(new Response(null, { status: 429, headers: { 'Retry-After': '0' } }))
    ).toBe(0);
    expect(
      parseRetryAfter(new Response(null, { status: 429, headers: { 'Retry-After': '12' } }))
    ).toBe(12);
  });
});
