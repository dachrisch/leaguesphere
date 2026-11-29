/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { apiGet, apiPut } from '../api';
import { SCORECARD_URL } from '../../common/routes';

let fetchMock: ReturnType<typeof vi.fn>;
let store: Record<string, string>;

function response(body: unknown, status = 200, statusText = 'OK'): Response {
  return {
    ok: status < 400,
    status,
    statusText,
    headers: new Headers(),
    json: async () => body,
  } as unknown as Response;
}

beforeEach(() => {
  store = {};
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => {
      store[key] = value;
    },
    removeItem: (key: string) => {
      delete store[key];
    },
  });
  fetchMock = vi.fn(async () => response({ ok: true }));
  vi.stubGlobal('fetch', fetchMock);
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { href: '' },
    writable: true,
  });
  vi.spyOn(window, 'alert').mockImplementation(() => {});
  vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.unstubAllEnvs();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('passcheck shared-back request signatures', () => {
  it('sends Content-Type and the canonical token on GET', async () => {
    store.token = 'abc';
    expect(await apiGet('/api/check/')).toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/check/');
    expect(init.headers).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Token abc',
    });
    expect(init.method).toBeUndefined();
  });

  it('omits Authorization without a token but accepts the legacy key', async () => {
    await apiGet('/api/check/');
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      'Content-Type': 'application/json',
    });
    fetchMock.mockClear();
    store.authToken = 'legacy';
    await apiGet('/api/check/');
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Token legacy');
  });

  it('resolves undefined for a falsy data body', async () => {
    fetchMock.mockResolvedValueOnce(response(null));
    expect(await apiGet('/api/check/')).toBeUndefined();
  });

  it('PUT serialises the body and resolves undefined', async () => {
    expect(await apiPut('/api/check/', { a: 1 })).toBeUndefined();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/check/');
    expect(init.method).toBe('PUT');
    expect(init.body).toBe('{"a":1}');
  });
});

describe('passcheck shared-back error parity', () => {
  it('redirects to SCORECARD_URL on a production 401', async () => {
    vi.stubEnv('MODE', 'production');
    store.token = 'abc';
    fetchMock.mockResolvedValueOnce(response({}, 401, 'Unauthorized'));
    await expect(apiGet('/api/check/')).rejects.toEqual({ message: 'HTTP 401' });
    expect(window.location.href).toBe(SCORECARD_URL);
    expect(window.alert).not.toHaveBeenCalled();
  });

  it('alerts the token literal and throws the German plain error on a dev 401', async () => {
    store.token = 'abc';
    fetchMock.mockResolvedValueOnce(response({}, 401, 'Unauthorized'));
    await expect(apiGet('/api/check/')).rejects.toEqual({
      message: 'Bitte erst anmelden.',
    });
    expect(window.alert).toHaveBeenCalledWith(
      "localStorage.setItem('token', 'abc')"
    );
  });

  it('extracts detail from a non-ok response and keeps the plain error shape', async () => {
    fetchMock.mockResolvedValueOnce(response({ detail: 'nicht berechtigt' }, 403));
    await expect(apiGet('/api/check/')).rejects.toEqual({
      message: 'nicht berechtigt',
    });
  });

  it('falls back to the error message when there is no detail', async () => {
    fetchMock.mockResolvedValueOnce(response({}, 500, 'Server Error'));
    await expect(apiGet('/api/check/')).rejects.toEqual({ message: 'HTTP 500' });
    fetchMock.mockResolvedValueOnce(response({}, 500, 'Server Error'));
    await expect(apiPut('/api/check/', {})).rejects.toEqual({ message: 'HTTP 500' });
  });
});
