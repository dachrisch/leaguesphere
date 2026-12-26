/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_LOGIN_URL, type Fetcher } from 'ls-client';
import type { FlowState } from '../../types';

import {
  createMockBackend,
  createRealBackend,
  gamedayApi,
  selectGamedayBackend,
  type GamedayApi,
  type GamedayMock,
} from '../gamedayApi.shared';

type FetchMock = ReturnType<typeof vi.fn>;
type GameResultData = Parameters<GamedayApi['updateGameResult']>[1];

function response(body: unknown, status = 200): Response {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? 'OK' : 'Error',
    headers: new Headers(),
    json: async () => body,
  } as unknown as Response;
}

function setCookie(value: string): void {
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    writable: true,
    value,
  });
}

/** The page global the index template renders (`{% url 'login' %}`). */
function setLoginRoute(value: string | null): void {
  if (value === null) {
    delete window.__LS_LOGIN_URL__;
    return;
  }
  window.__LS_LOGIN_URL__ = value;
}

const emptyFlow: FlowState = {
  nodes: [],
  edges: [],
  globalTeams: [],
  globalTeamGroups: [],
};

let fetchMock: FetchMock;

beforeEach(() => {
  fetchMock = vi.fn(async () => response({ ok: true, results: [] }));
  vi.stubGlobal('fetch', fetchMock);
  localStorage.clear();
  setCookie('');
  setLoginRoute(null);
  Object.defineProperty(window, 'location', {
    configurable: true,
    writable: true,
    value: { href: '', pathname: '/gamedays/gameday/design/', search: '' },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function stub(): Fetcher {
  return fetchMock as unknown as Fetcher;
}

function headersOf(index = 0): Record<string, string> {
  return fetchMock.mock.calls[index][1]?.headers as Record<string, string>;
}

function fakeMock(): GamedayMock & Record<'list' | 'get' | 'create' | 'update' | 'delete' | 'saveTemplate' | 'getTemplates', ReturnType<typeof vi.fn>> {
  return {
    list: vi.fn(async () => ({ count: 0, next: null, previous: null, results: [] })),
    get: vi.fn(async () => ({ id: 1, name: 'mock' })),
    create: vi.fn(async () => ({ id: 2, name: 'created' })),
    update: vi.fn(async () => ({ id: 3, name: 'updated' })),
    delete: vi.fn(async () => undefined),
    saveTemplate: vi.fn(async () => ({ id: 100 })),
    getTemplates: vi.fn(async () => []),
  } as unknown as GamedayMock & Record<'list' | 'get' | 'create' | 'update' | 'delete' | 'saveTemplate' | 'getTemplates', ReturnType<typeof vi.fn>>;
}

describe('gameday real-back request signatures', () => {
  it('sends Content-Type, token and CSRF on unsafe methods', async () => {
    localStorage.setItem('token', 'abc');
    setCookie('csrftoken=csrf-value');
    const api = createRealBackend({ fetcher: stub() });

    await api.createGameday({ name: 'X' });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/gamedays/');
    expect(init?.method).toBe('POST');
    expect(headersOf()).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Token abc',
      'X-CSRFToken': 'csrf-value',
    });
    expect(init?.credentials).toBe('include');
    expect(init?.body).toBe('{"name":"X"}');
  });

  it('does not add a CSRF header to safe methods', async () => {
    setCookie('csrftoken=csrf-value');
    const api = createRealBackend({ fetcher: stub() });

    await api.getGameday(1);

    expect(headersOf()).toEqual({ 'Content-Type': 'application/json' });
  });

  it('accepts injected token, cookie and unauthorized hooks', async () => {
    const onUnauthorized = vi.fn();
    const api = createRealBackend({
      fetcher: stub(),
      getToken: () => 'injected',
      getCookie: () => 'injected-cookie',
      onUnauthorized,
    });
    fetchMock.mockResolvedValueOnce(response({}, 401));

    await expect(api.getGameday(1)).rejects.toMatchObject({
      response: { status: 401 },
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    await api.createGameday({ name: 'Y' });
    expect(headersOf(1).Authorization).toBe('Token injected');
    expect(headersOf(1)['X-CSRFToken']).toBe('injected-cookie');
  });

  it('redirects to the server-provided login page on a 401', async () => {
    setLoginRoute('/anmelden/');
    const api = createRealBackend({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({}, 401));

    await expect(api.getGameday(1)).rejects.toBeInstanceOf(Error);
    expect(window.location.href).toBe(
      '/anmelden/?next=%2Fgamedays%2Fgameday%2Fdesign%2F'
    );
  });

  it('falls back to the server login route when the page injects none', async () => {
    const api = createRealBackend({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({}, 401));

    await expect(api.getGameday(1)).rejects.toBeInstanceOf(Error);
    expect(window.location.href).toBe(
      '/login/?next=%2Fgamedays%2Fgameday%2Fdesign%2F'
    );
    // The designer's Django test pins this value against reverse("login");
    // the fallback only covers runs without the index template (#3021).
    expect(DEFAULT_LOGIN_URL).toBe('/login/');
  });

  it('uses the canonical token only (Layer 10 removed the legacy fallback)', async () => {
    const api = createRealBackend();
    localStorage.setItem('token', 'canonical');
    await api.getGameday(1);
    expect(headersOf(0).Authorization).toBe('Token canonical');

    // The dual-read safety net was dropped at this soak-gated layer: a legacy
    // authToken value must no longer produce an Authorization header.
    localStorage.clear();
    localStorage.setItem('authToken', 'legacy');
    fetchMock.mockClear();
    await api.getGameday(1);
    expect(headersOf(0).Authorization).toBeUndefined();
  });

  it('clears baseURL for the /dal/team/ search', async () => {
    const api = createRealBackend({ fetcher: stub() });

    await api.searchTeams('Lions');

    expect(fetchMock.mock.calls[0][0]).toBe('/dal/team/?q=Lions');
    expect(fetchMock.mock.calls[0][1]?.method).toBeUndefined();
  });

  it('wraps non-ok errors in the legacy axios-like shape', async () => {
    const api = createRealBackend({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({ detail: 'Forbidden' }, 403));

    let thrown: unknown;
    try {
      await api.getMigrationPlan(1);
    } catch (error) {
      thrown = error;
    }
    const wrapped = thrown as Error & { response: { status: number; data: unknown } };
    expect(wrapped.response.status).toBe(403);
    expect(wrapped.response.data).toEqual({ detail: 'Forbidden' });
  });

  it('rethrows raw hook failures untouched', async () => {
    const api = createRealBackend({
      fetcher: stub(),
      getCookie: () => {
        throw new Error('cookie store failed');
      },
    });

    await expect(api.createGameday({ name: 'X' })).rejects.toThrow('cookie store failed');
  });

  it('keeps every method on the legacy URL/method/body contract', async () => {
    const api = createRealBackend({ fetcher: stub() });
    const finalScore: GameResultData = {
      halftime_score: { home: 1, away: 2 },
      final_score: { home: 3, away: 4 },
    };
    const calls: Array<{
      name: string;
      run: () => Promise<unknown>;
      url: string;
      method?: string;
      body?: unknown;
    }> = [
      { name: 'listGamedays', run: () => api.listGamedays({ search: 'x' }), url: '/api/gamedays/?search=x' },
      { name: 'getGameday', run: () => api.getGameday(1), url: '/api/gamedays/1/' },
      { name: 'updateGameday', run: () => api.updateGameday(1, { name: 'u' }), url: '/api/gamedays/1/', method: 'PUT', body: { name: 'u' } },
      { name: 'patchGameday', run: () => api.patchGameday(1, { name: 'p' }), url: '/api/gamedays/1/', method: 'PATCH', body: { name: 'p' } },
      { name: 'listSeasons', run: () => api.listSeasons(), url: '/api/seasons/' },
      { name: 'listLeagues', run: () => api.listLeagues(), url: '/api/leagues/' },
      { name: 'deleteGameday', run: () => api.deleteGameday(1), url: '/api/gamedays/1/', method: 'DELETE' },
      { name: 'publish', run: () => api.publish(1), url: '/api/gamedays/1/publish/', method: 'POST' },
      { name: 'getDesignerState', run: () => api.getDesignerState(1), url: '/api/gamedays/1/designer-state/' },
      { name: 'updateDesignerState', run: () => api.updateDesignerState(1, emptyFlow), url: '/api/gamedays/1/designer-state/', method: 'PUT', body: { state_data: emptyFlow } },
      { name: 'saveTemplate', run: () => api.saveTemplate({ a: 1 }), url: '/api/designer/templates/save-from-designer/', method: 'POST', body: { a: 1 } },
      { name: 'getTemplates', run: () => api.getTemplates(), url: '/api/designer/templates/' },
      { name: 'getTemplateDetail', run: () => api.getTemplateDetail(2), url: '/api/designer/templates/2/' },
      { name: 'getMigrationPlan', run: () => api.getMigrationPlan(2), url: '/api/gamedays/2/migration-plan/' },
      { name: 'updateGameResult', run: () => api.updateGameResult(9, finalScore), url: '/api/gamedays/gameinfo/9/result/', method: 'PATCH', body: finalScore },
      { name: 'updateGameResultDetail', run: () => api.updateGameResultDetail(9, { fh: 1 }), url: '/api/gamedays/gameinfo/9/result/', method: 'PATCH', body: { fh: 1 } },
      { name: 'getGamedayGames', run: () => api.getGamedayGames(2), url: '/api/gamedays/2/games/' },
      { name: 'updateBulkGameResults', run: () => api.updateBulkGameResults(2, 9, [1]), url: '/api/gamedays/2/games/9/results/', method: 'POST', body: { results: [1] } },
      { name: 'autoAssignOfficials', run: () => api.autoAssignOfficials(2), url: '/api/gameday/2/auto-assign-officials/', method: 'POST' },
      { name: 'searchTeams', run: () => api.searchTeams('Lions'), url: '/dal/team/?q=Lions' },
    ];

    for (const call of calls) {
      fetchMock.mockClear();
      await call.run();
      const [url, init] = fetchMock.mock.calls[0];
      expect(url, call.name).toBe(call.url);
      expect(init?.method, call.name).toBe(call.method);
      if (call.body !== undefined) {
        expect(JSON.parse(String(init?.body)), call.name).toEqual(call.body);
      }
    }
  });
});

describe('gameday injected dev-mock back', () => {
  it('uses the injected mock for all 19 dev branches and never fetches', async () => {
    const mock = fakeMock();
    const real = createRealBackend({ fetcher: stub() });
    const api = createMockBackend(real, { mockService: mock });
    const finalScore: GameResultData = {
      halftime_score: { home: 1, away: 2 },
      final_score: { home: 3, away: 4 },
    };

    expect(await api.listGamedays({ search: 'x' })).toEqual({ count: 0, next: null, previous: null, results: [] });
    expect(mock.list).toHaveBeenCalledWith({ search: 'x' });
    expect(await api.getGameday(1)).toEqual({ id: 1, name: 'mock' });
    expect(await api.createGameday({ name: 'X' })).toEqual({ id: 2, name: 'created' });
    expect(await api.updateGameday(3, { name: 'u' })).toEqual({ id: 3, name: 'updated' });
    expect(await api.patchGameday(3, { name: 'p' })).toEqual({ id: 3, name: 'updated' });
    expect(await api.listSeasons()).toEqual([
      { id: 1, name: '2026 Season' },
      { id: 2, name: '2025 Season' },
    ]);
    expect(await api.listLeagues()).toEqual([
      { id: 1, name: 'DFFL' },
      { id: 2, name: 'DFFL2' },
    ]);
    await api.deleteGameday(4);
    expect(mock.delete).toHaveBeenCalledWith(4);
    expect(await api.publish(5)).toEqual({ id: 3, name: 'updated' });
    expect(mock.update).toHaveBeenCalledWith(5, { status: 'PUBLISHED' });
    expect(await api.getDesignerState(5)).toBeNull();
    expect(await api.updateDesignerState(5, emptyFlow)).toEqual({ state_data: emptyFlow });
    expect(await api.saveTemplate({ a: 1 })).toEqual({ id: 100 });
    expect(await api.getTemplates()).toEqual([]);
    expect(await api.updateGameResult(6, finalScore)).toEqual({ ...finalScore, status: 'COMPLETED' });
    const noFinal = { ...finalScore, final_score: undefined as unknown as GameResultData['final_score'] };
    expect(await api.updateGameResult(6, noFinal)).toEqual({ ...noFinal, status: 'IN_PROGRESS' });
    expect(await api.updateGameResultDetail(6, { fh: 1 })).toBeUndefined();
    expect(await api.getGamedayGames(6)).toEqual([]);
    expect(await api.updateBulkGameResults(6, 7, [1])).toBeUndefined();
    expect(await api.autoAssignOfficials(6)).toEqual({ assigned_count: 0, open_count: 0, assignments: {} });
    expect(await api.searchTeams('lions')).toEqual([{ id: 101, text: 'Augsburg Lions' }]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('uses the shipped mock service when no mockService option is given', async () => {
    fetchMock.mockClear();
    const real = createRealBackend({ fetcher: stub() });
    const api = createMockBackend(real);

    const result = await api.listGamedays();

    expect(result).toBeDefined();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('still calls the real back for the two methods that had no dev mock', async () => {
    const mock = fakeMock();
    const real = createRealBackend({ fetcher: stub() });
    const api = createMockBackend(real, { mockService: mock });

    await api.getTemplateDetail(2);
    await api.getMigrationPlan(2);

    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual([
      '/api/designer/templates/2/',
      '/api/gamedays/2/migration-plan/',
    ]);
    expect(mock.getTemplates).not.toHaveBeenCalled();
  });
});

describe('gameday dev/real selection', () => {
  it('selects the mock exactly once: dev and not forced', async () => {
    const mock = fakeMock();
    const api = selectGamedayBackend({ fetcher: stub(), mockService: mock, isDev: true, forceClient: false });

    await api.listGamedays();

    expect(mock.list).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('selects the real back in dev when forceClient is set', async () => {
    const mock = fakeMock();
    const api = selectGamedayBackend({ fetcher: stub(), mockService: mock, isDev: true, forceClient: true });

    await api.listGamedays();

    expect(mock.list).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('selects the real back outside dev', async () => {
    const mock = fakeMock();
    const api = selectGamedayBackend({ fetcher: stub(), mockService: mock, isDev: false });

    await api.listGamedays();

    expect(mock.list).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('falls back to import.meta.env.DEV when isDev/forceClient are omitted', async () => {
    fetchMock.mockClear();
    const mock = fakeMock();
    const api = selectGamedayBackend({ fetcher: stub(), mockService: mock });

    await api.listGamedays();

    // Both `??` fallbacks are exercised: either the env decides dev (mock) or
    // it does not (real). Assert exactly one of the two paths ran.
    expect(mock.list.mock.calls.length + fetchMock.mock.calls.length).toBe(1);
  });

  it('uses the shipped mock service and test-mode forceClient for the singleton', async () => {
    await gamedayApi.listGamedays();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/gamedays/');
  });
});
