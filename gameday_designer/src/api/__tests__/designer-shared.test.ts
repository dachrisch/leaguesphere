/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_LOGIN_URL, type Fetcher } from 'ls-client';

import { createDesignerApi } from '../designerApi.shared';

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

let fetchMock: FetchMock;

beforeEach(() => {
  fetchMock = vi.fn(async () => response({ ok: true }));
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

describe('designer shared-back request signatures', () => {
  it('posts a body with Content-Type, the canonical token and the CSRF cookie', async () => {
    localStorage.setItem('token', 'abc');
    setCookie('csrftoken=csrf-value');
    const api = createDesignerApi({ fetcher: stub() });

    await api.createTeam('New Team');

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/designer/teams/');
    expect(init?.method).toBe('POST');
    expect(headersOf()).toEqual({
      'Content-Type': 'application/json',
      Authorization: 'Token abc',
      'X-CSRFToken': 'csrf-value',
    });
    expect(init?.body).toBe('{"name":"New Team"}');
    expect(init?.credentials).toBeUndefined();
  });

  it('omits Authorization when there is no token and uses the default fetcher hook', async () => {
    const api = createDesignerApi();

    await api.getTemplate(7);

    expect(fetchMock.mock.calls[0][0]).toBe('/api/designer/templates/7/');
    expect(headersOf()).toEqual({ 'Content-Type': 'application/json' });
    expect(fetchMock.mock.calls[0][1]?.method).toBeUndefined();
  });

  it('ignores the legacy authToken key after Layer 10 dropped dual-read', async () => {
    localStorage.setItem('authToken', 'legacy');
    const api = createDesignerApi({ fetcher: stub() });

    await api.getTemplate(7);

    expect(headersOf().Authorization).toBeUndefined();
  });

  it('prefers the canonical token when both keys are set', async () => {
    localStorage.setItem('token', 'canonical');
    localStorage.setItem('authToken', 'legacy');
    const api = createDesignerApi({ fetcher: stub() });

    await api.getTemplate(7);

    expect(headersOf().Authorization).toBe('Token canonical');
  });

  it('accepts injected token, cookie and unauthorized hooks', async () => {
    const onUnauthorized = vi.fn();
    const api = createDesignerApi({
      fetcher: stub(),
      getToken: () => 'injected',
      getCookie: () => 'injected-cookie',
      onUnauthorized,
    });

    await api.createTeam('X');
    expect(headersOf().Authorization).toBe('Token injected');
    expect(headersOf()['X-CSRFToken']).toBe('injected-cookie');

    fetchMock.mockResolvedValueOnce(response({}, 401));
    await expect(api.getTemplate(1)).rejects.toMatchObject({
      response: { status: 401 },
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('redirects to the server-provided login page on a 401', async () => {
    setLoginRoute('/anmelden/');
    const api = createDesignerApi({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({}, 401));

    await expect(api.getTemplate(1)).rejects.toBeInstanceOf(Error);
    expect(window.location.href).toBe(
      '/anmelden/?next=%2Fgamedays%2Fgameday%2Fdesign%2F'
    );
  });

  it('falls back to the server login route when the page injects none', async () => {
    const api = createDesignerApi({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({}, 401));

    await expect(api.getTemplate(1)).rejects.toBeInstanceOf(Error);
    expect(window.location.href).toBe(
      '/login/?next=%2Fgamedays%2Fgameday%2Fdesign%2F'
    );
    // The designer's Django test pins this value against reverse("login");
    // the fallback only covers runs without the index template (#3021).
    expect(DEFAULT_LOGIN_URL).toBe('/login/');
  });

  it('keeps the axios-like response shape on a failed request', async () => {
    const api = createDesignerApi({ fetcher: stub() });
    fetchMock.mockResolvedValueOnce(response({ detail: 'nicht berechtigt' }, 403));

    let thrown: unknown;
    try {
      await api.getTemplate(1);
    } catch (error) {
      thrown = error;
    }
    const wrapped = thrown as Error & { response: { status: number; data: unknown } };
    expect(wrapped.response.status).toBe(403);
    expect(wrapped.response.data).toEqual({ detail: 'nicht berechtigt' });
  });

  it('rethrows a raw hook failure without wrapping it', async () => {
    const api = createDesignerApi({
      fetcher: stub(),
      getCookie: () => {
        throw new Error('cookie store failed');
      },
    });

    await expect(api.createTeam('X')).rejects.toThrow('cookie store failed');
  });

  it('memoises getConfig and resets it after a failure', async () => {
    const api = createDesignerApi({ fetcher: stub() });
    const config = {
      mock_teams: false,
      permissions: {
        'template.share': true,
        'template.share_global': true,
        'team.create_mock': true,
      },
      username: 'u',
      avatar_url: null,
    };
    fetchMock.mockResolvedValueOnce(response(config));

    expect(await api.getConfig()).toEqual(config);
    expect(await api.getConfig()).toEqual(config);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // A failed first request resets the memo so the next call retries.
    const failing = createDesignerApi({ fetcher: stub() });
    fetchMock.mockRejectedValueOnce(new Error('offline'));
    await expect(failing.getConfig()).rejects.toMatchObject({
      response: { status: 0 },
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    fetchMock.mockResolvedValueOnce(response(config));
    expect(await failing.getConfig()).toEqual(config);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('keeps every other method on the same URL/method/body contract', async () => {
    const api = createDesignerApi({ fetcher: stub() });
    const calls: Array<{
      name: string;
      run: () => Promise<unknown>;
      url: string;
      method?: string;
      body?: unknown;
    }> = [
      { name: 'listTemplates', run: () => api.listTemplates({ association: 5 }), url: '/api/designer/templates/?association=5' },
      { name: 'getTemplate', run: () => api.getTemplate(3), url: '/api/designer/templates/3/' },
      { name: 'updateTemplate', run: () => api.updateTemplate(3, { name: 'u' }), url: '/api/designer/templates/3/', method: 'PUT', body: { name: 'u' } },
      { name: 'patchTemplate', run: () => api.patchTemplate(3, { name: 'p' }), url: '/api/designer/templates/3/', method: 'PATCH', body: { name: 'p' } },
      { name: 'deleteTemplate', run: () => api.deleteTemplate(3), url: '/api/designer/templates/3/', method: 'DELETE' },
      { name: 'validateTemplate', run: () => api.validateTemplate(3), url: '/api/designer/templates/3/validate/' },
      { name: 'applyTemplate', run: () => api.applyTemplate(3, { gameday_id: 4, team_mapping: {} }), url: '/api/designer/templates/3/apply/', method: 'POST', body: { gameday_id: 4, team_mapping: {} } },
      { name: 'cloneTemplate', run: () => api.cloneTemplate(3, { new_name: 'copy' }), url: '/api/designer/templates/3/clone/', method: 'POST', body: { new_name: 'copy' } },
      { name: 'previewTemplate', run: () => api.previewTemplate(3, 9), url: '/api/designer/templates/3/preview/?gameday_id=9' },
      { name: 'getTemplateUsage', run: () => api.getTemplateUsage(3), url: '/api/designer/templates/3/usage/' },
      { name: 'createTeamsBulk', run: () => api.createTeamsBulk(8), url: '/api/designer/teams/bulk/', method: 'POST', body: { count: 8 } },
      { name: 'getLeagueTeams', run: () => api.getLeagueTeams(4), url: '/api/designer/gamedays/4/league-teams/' },
      { name: 'getLeagueTeams(all)', run: () => api.getLeagueTeams(4, { allTeams: true }), url: '/api/designer/gamedays/4/league-teams/?scope=all' },
      { name: 'setupSwissTournament', run: () => api.setupSwissTournament(4, { seed_team_ids: [], rounds: 1, fields: 1, game_duration: 15 }), url: '/api/designer/gamedays/4/swiss/setup/', method: 'POST', body: { seed_team_ids: [], rounds: 1, fields: 1, game_duration: 15 } },
      { name: 'generateSwissRound', run: () => api.generateSwissRound(4), url: '/api/designer/gamedays/4/swiss/generate-round/', method: 'POST', body: {} },
      { name: 'generateSwissRound(override)', run: () => api.generateSwissRound(4, { pairings: [] }), url: '/api/designer/gamedays/4/swiss/generate-round/', method: 'POST', body: { pairings: [] } },
      { name: 'previewSwissRound', run: () => api.previewSwissRound(4), url: '/api/designer/gamedays/4/swiss/generate-round/?dry_run=true', method: 'POST', body: {} },
      { name: 'getSwissStandings', run: () => api.getSwissStandings(4), url: '/api/designer/gamedays/4/swiss/standings/' },
      { name: 'resetSwissTournament', run: () => api.resetSwissTournament(4), url: '/api/designer/gamedays/4/swiss/reset/', method: 'POST', body: {} },
      { name: 'updateSwissRoundTimes', run: () => api.updateSwissRoundTimes(4, { '1': '10:00' }), url: '/api/designer/gamedays/4/swiss/round-times/', method: 'POST', body: { round_start_overrides: { '1': '10:00' } } },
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
