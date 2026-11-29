/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Fetcher } from 'ls-client';

const mockAxios = vi.hoisted(() => {
  let requestInterceptor: ((config: { headers: Record<string, string> }) => unknown) | undefined;
  let responseError: ((error: unknown) => unknown) | undefined;
  return {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
    defaults: { xsrfCookieName: '', xsrfHeaderName: '', withCredentials: false },
    interceptors: {
      request: {
        use: vi.fn((callback: (config: { headers: Record<string, string> }) => unknown) => {
          requestInterceptor = callback;
        }),
      },
      response: {
        use: vi.fn(
          (_success: unknown, error: (error: unknown) => unknown) => {
            responseError = error;
          }
        ),
      },
    },
    getRequestInterceptor: () => requestInterceptor,
    getResponseError: () => responseError,
  };
});

vi.mock('axios', () => ({
  default: {
    create: vi.fn(() => mockAxios),
    defaults: mockAxios.defaults,
  },
}));

import { designerApi as legacyDesignerApi } from '../designerApi.legacy';
import { gamedayApi as legacyGamedayApi } from '../gamedayApi.legacy';
import { createDesignerApi } from '../designerApi.shared';
import { createRealBackend } from '../gamedayApi.shared';

type FetchMock = ReturnType<typeof vi.fn>;

function response(body: unknown, status = 200): Response {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? 'OK' : 'Error',
    headers: new Headers(),
    json: async () => body,
  } as unknown as Response;
}

let fetchMock: FetchMock;

beforeEach(() => {
  vi.clearAllMocks();
  fetchMock = vi.fn(async () => response({ ok: true, results: [] }));
  vi.stubGlobal('fetch', fetchMock);
  localStorage.clear();
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    writable: true,
    value: '',
  });
  Object.defineProperty(window, 'location', {
    configurable: true,
    writable: true,
    value: { href: '' },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function fetcher(): Fetcher {
  return fetchMock as unknown as Fetcher;
}

function query(params: Record<string, unknown> | undefined): string {
  const search = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null) {
      search.set(key, String(value));
    }
  });
  const encoded = search.toString();
  return encoded.length > 0 ? `?${encoded}` : '';
}

describe('gameday dual-back equivalence', () => {
  it('produces the same GET URL and params-bearing request', async () => {
    mockAxios.get.mockResolvedValue({ data: { count: 0, results: [] } });
    await legacyGamedayApi.listGamedays({ search: 'Lions' });
    const [legacyPath, legacyConfig] = mockAxios.get.mock.calls[0];

    await createRealBackend({ fetcher: fetcher() }).listGamedays({ search: 'Lions' });
    const [sharedUrl, sharedInit] = fetchMock.mock.calls[0];

    expect(sharedUrl).toBe(`/api${legacyPath}${query(legacyConfig.params as Record<string, unknown>)}`);
    expect(sharedInit?.method).toBeUndefined();
  });

  it('produces the same POST body on both backs', async () => {
    const data = { name: 'Gameday', date: '2026-04-13' };
    mockAxios.post.mockResolvedValue({ data: { id: 1 } });
    await legacyGamedayApi.createGameday(data);
    const [legacyPath, legacyBody] = mockAxios.post.mock.calls[0];

    await createRealBackend({ fetcher: fetcher() }).createGameday(data);
    const [sharedUrl, sharedInit] = fetchMock.mock.calls[0];

    expect(sharedUrl).toBe(`/api${legacyPath}`);
    expect(sharedInit?.method).toBe('POST');
    expect(JSON.parse(String(sharedInit?.body))).toEqual(legacyBody);
  });

  it('produces the same PATCH URL and body for a game result', async () => {
    const data = {
      halftime_score: { home: 1, away: 2 },
      final_score: { home: 3, away: 4 },
    };
    mockAxios.patch.mockResolvedValue({ data: { status: 'COMPLETED' } });
    await legacyGamedayApi.updateGameResult(9, data);
    const [legacyPath, legacyBody] = mockAxios.patch.mock.calls[0];

    await createRealBackend({ fetcher: fetcher() }).updateGameResult(9, data);
    const [sharedUrl, sharedInit] = fetchMock.mock.calls[0];

    expect(sharedUrl).toBe(`/api${legacyPath}`);
    expect(sharedInit?.method).toBe('PATCH');
    expect(JSON.parse(String(sharedInit?.body))).toEqual(legacyBody);
  });

  it('keeps the /dal/team/ baseURL override on both backs', async () => {
    mockAxios.get.mockResolvedValue({ data: { results: [] } });
    await legacyGamedayApi.searchTeams('Lions');
    const [legacyPath, legacyConfig] = mockAxios.get.mock.calls[0];
    expect(legacyConfig.baseURL).toBe('');

    await createRealBackend({ fetcher: fetcher() }).searchTeams('Lions');
    expect(fetchMock.mock.calls[0][0]).toBe(`${legacyPath}${query(legacyConfig.params as Record<string, unknown>)}`);
  });

  it('sends the same Authorization value when both backs read a token', async () => {
    // Both keys hold the same value so the intended canonical-key fix is
    // neutralised for this parity comparison.
    localStorage.setItem('token', 'same');
    localStorage.setItem('authToken', 'same');
    mockAxios.get.mockResolvedValue({ data: { id: 1 } });
    await legacyGamedayApi.getGameday(1);
    const interceptor = mockAxios.getRequestInterceptor();
    const intercepted = interceptor?.({ headers: {} }) as { headers: Record<string, string> } | undefined;

    await createRealBackend({ fetcher: fetcher() }).getGameday(1);

    expect(headersOf()[0]).toEqual(intercepted?.headers.Authorization);
    expect(headersOf()[0]).toBe('Token same');
  });

  it('redirects to the same login page on a 401 on both backs', async () => {
    const legacyError = { response: { status: 401 } };
    try {
      await mockAxios.getResponseError()?.(legacyError);
    } catch {
      // the legacy interceptor always rejects
    }
    const legacyHref = window.location.href;

    fetchMock.mockResolvedValueOnce(response({}, 401));
    await expect(
      createRealBackend({ fetcher: fetcher() }).getGameday(1)
    ).rejects.toBeInstanceOf(Error);

    expect(window.location.href).toBe(legacyHref);
    expect(window.location.href).toBe('/accounts/login/');
  });
});

function headersOf(index = 0): string[] {
  const headers = fetchMock.mock.calls[index][1]?.headers as Record<string, string>;
  return Object.values(headers).filter((value) => value.startsWith('Token '));
}

describe('designer dual-back equivalence', () => {
  it('produces the same POST URL and body for createTeam', async () => {
    mockAxios.post.mockResolvedValue({ data: { id: 1, name: 'X' } });
    await legacyDesignerApi.createTeam('X');
    const [legacyPath, legacyBody] = mockAxios.post.mock.calls[0];

    await createDesignerApi({ fetcher: fetcher() }).createTeam('X');
    const [sharedUrl, sharedInit] = fetchMock.mock.calls[0];

    expect(sharedUrl).toBe(`/api/designer${legacyPath}`);
    expect(sharedInit?.method).toBe('POST');
    expect(JSON.parse(String(sharedInit?.body))).toEqual(legacyBody);
  });

  it('produces the same query string for previewTemplate', async () => {
    mockAxios.get.mockResolvedValue({ data: {} });
    await legacyDesignerApi.previewTemplate(3, 9);
    const [legacyPath, legacyConfig] = mockAxios.get.mock.calls[0];

    await createDesignerApi({ fetcher: fetcher() }).previewTemplate(3, 9);

    expect(fetchMock.mock.calls[0][0]).toBe(`/api/designer${legacyPath}${query(legacyConfig.params as Record<string, unknown>)}`);
  });

  it('rejects on a 401 with the same login redirect', async () => {
    const legacyError = { response: { status: 401 } };
    try {
      await mockAxios.getResponseError()?.(legacyError);
    } catch {
      // expected
    }
    const legacyHref = window.location.href;

    fetchMock.mockResolvedValueOnce(response({}, 401));
    await expect(
      createDesignerApi({ fetcher: fetcher() }).getTemplate(1)
    ).rejects.toBeInstanceOf(Error);

    expect(window.location.href).toBe(legacyHref);
    expect(window.location.href).toBe('/accounts/login/');
  });
});
