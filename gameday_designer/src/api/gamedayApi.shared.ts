/**
 * Layer 6 migration of the gameday-management axios client onto ls-client.
 *
 * The verbatim axios client lives in `gamedayApi.legacy.ts`; `gamedayApi.ts`
 * is the one-line rollback switch. The 19 `isDev && !forceClient` mock
 * selections are replaced by ONE injected backend decision at construction
 * (scan F7); the dev mock results and the real request signatures are pinned
 * by the characterization and dual-back tests.
 */
import {
  createClient,
  readToken,
  type Fetcher,
  type RequestOptions,
} from 'ls-client';
import type {
  Gameday,
  GamedayListEntry,
  PaginatedResponse,
  Season,
  League,
  FlowState,
  MigrationPlan,
} from '../types';
import type { GameResultsDisplay } from '../types/designer';
import { mockGamedayService } from './mockGamedayApi';
import { readCsrfCookie, toAxiosLikeError } from './apiSupport';

type GameResultPayload = {
  halftime_score: { home: number; away: number };
  final_score: { home: number; away: number };
};

export interface GamedayApi {
  listGamedays(params?: {
    search?: string;
    has_designer_state?: boolean;
  }): Promise<PaginatedResponse<GamedayListEntry>>;
  getGameday(id: number): Promise<Gameday>;
  createGameday(data: Partial<Gameday>): Promise<Gameday>;
  updateGameday(id: number, data: Partial<Gameday>): Promise<Gameday>;
  patchGameday(id: number, data: Partial<Gameday>): Promise<Gameday>;
  listSeasons(): Promise<Season[]>;
  listLeagues(): Promise<League[]>;
  deleteGameday(id: number): Promise<void>;
  publish(id: number): Promise<Gameday>;
  getDesignerState(id: number): Promise<{ state_data: FlowState } | null>;
  updateDesignerState(
    id: number,
    state: FlowState
  ): Promise<{ state_data: FlowState }>;
  saveTemplate(data: unknown): Promise<unknown>;
  getTemplates(): Promise<unknown[]>;
  getTemplateDetail(id: number): Promise<unknown>;
  getMigrationPlan(gamedayId: number): Promise<MigrationPlan>;
  updateGameResult(gameId: number, data: GameResultPayload): Promise<unknown>;
  updateGameResultDetail(
    resultId: number,
    data: { fh?: number; sh?: number; pa?: number }
  ): Promise<void>;
  getGamedayGames(gamedayId: number): Promise<GameResultsDisplay[]>;
  updateBulkGameResults(
    gamedayId: number,
    gameId: number,
    results: unknown[]
  ): Promise<void>;
  autoAssignOfficials(gamedayId: number): Promise<{
    assigned_count: number;
    assignments: Record<string, number>;
  }>;
  searchTeams(query: string): Promise<{ id: number; text: string }[]>;
}

export interface GamedayMock {
  list(params?: {
    search?: string;
    has_designer_state?: boolean;
  }): Promise<PaginatedResponse<GamedayListEntry>>;
  get(id: number): Promise<Gameday>;
  create(data: Partial<Gameday>): Promise<Gameday>;
  update(id: number, data: Partial<Gameday>): Promise<Gameday>;
  delete(id: number): Promise<void>;
  saveTemplate(data: unknown): Promise<unknown>;
  getTemplates(): Promise<unknown[]>;
}

export interface GamedayApiOptions {
  /** Injected transport seam (F7): defaults to the browser fetch. */
  fetcher?: Fetcher;
  getToken?: () => string | null;
  getCookie?: (name: string) => string | null;
  onUnauthorized?: () => void;
  mockService?: GamedayMock;
  isDev?: boolean;
  forceClient?: boolean;
}

export function createRealBackend(options: GamedayApiOptions = {}): GamedayApi {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  // The axios interceptor read the token on every request, so a token set
  // after module load must still be picked up. Keep that behaviour here.
  function authHeaders(): Record<string, string> {
    const token = (options.getToken ?? readToken)();
    return token ? { Authorization: `Token ${token}` } : {};
  }
  const client = createClient({
    baseURL: '/api',
    headers,
    credentials: 'include',
    csrf: {
      cookieName: 'csrftoken',
      headerName: 'X-CSRFToken',
      getCookie: options.getCookie ?? readCsrfCookie,
    },
    fetcher: options.fetcher,
    onUnauthorized:
      options.onUnauthorized ??
      (() => {
        window.location.href = '/accounts/login/';
      }),
  });

  async function request<T>(
    method: string,
    path: string,
    requestOptions?: RequestOptions
  ): Promise<T> {
    try {
      return await client.request<T>(method, path, {
        ...requestOptions,
        headers: authHeaders(),
      });
    } catch (error) {
      return toAxiosLikeError(error);
    }
  }

  return {
    listGamedays(params): Promise<PaginatedResponse<GamedayListEntry>> {
      return request('GET', '/gamedays/', { params });
    },
    getGameday(id): Promise<Gameday> {
      return request('GET', `/gamedays/${id}/`);
    },
    createGameday(data): Promise<Gameday> {
      return request('POST', '/gamedays/', { body: data });
    },
    updateGameday(id, data): Promise<Gameday> {
      return request('PUT', `/gamedays/${id}/`, { body: data });
    },
    patchGameday(id, data): Promise<Gameday> {
      return request('PATCH', `/gamedays/${id}/`, { body: data });
    },
    listSeasons(): Promise<Season[]> {
      return request('GET', '/seasons/');
    },
    listLeagues(): Promise<League[]> {
      return request('GET', '/leagues/');
    },
    deleteGameday(id): Promise<void> {
      return request('DELETE', `/gamedays/${id}/`);
    },
    publish(id): Promise<Gameday> {
      return request('POST', `/gamedays/${id}/publish/`);
    },
    getDesignerState(id): Promise<{ state_data: FlowState } | null> {
      return request('GET', `/gamedays/${id}/designer-state/`);
    },
    updateDesignerState(
      id,
      state
    ): Promise<{ state_data: FlowState }> {
      return request('PUT', `/gamedays/${id}/designer-state/`, {
        body: { state_data: state },
      });
    },
    saveTemplate(data): Promise<unknown> {
      return request('POST', '/designer/templates/save-from-designer/', {
        body: data,
      });
    },
    getTemplates(): Promise<unknown[]> {
      return request('GET', '/designer/templates/');
    },
    getTemplateDetail(id): Promise<unknown> {
      return request('GET', `/designer/templates/${id}/`);
    },
    getMigrationPlan(gamedayId): Promise<MigrationPlan> {
      return request('GET', `/gamedays/${gamedayId}/migration-plan/`);
    },
    updateGameResult(gameId, data): Promise<unknown> {
      return request('PATCH', `/gamedays/gameinfo/${gameId}/result/`, {
        body: data,
      });
    },
    updateGameResultDetail(resultId, data): Promise<void> {
      return request('PATCH', `/gamedays/gameinfo/${resultId}/result/`, {
        body: data,
      });
    },
    getGamedayGames(gamedayId): Promise<GameResultsDisplay[]> {
      return request('GET', `/gamedays/${gamedayId}/games/`);
    },
    updateBulkGameResults(
      gamedayId,
      gameId,
      results
    ): Promise<void> {
      return request(
        'POST',
        `/gamedays/${gamedayId}/games/${gameId}/results/`,
        { body: { results } }
      );
    },
    autoAssignOfficials(gamedayId): Promise<{
      assigned_count: number;
      assignments: Record<string, number>;
    }> {
      return request('POST', `/gameday/${gamedayId}/auto-assign-officials/`);
    },
    searchTeams(query): Promise<{ id: number; text: string }[]> {
      return request<{ results: { id: number; text: string }[] }>(
        'GET',
        '/dal/team/',
        { params: { q: query }, baseURL: '' }
      ).then((result) => result.results);
    },
  };
}

/** The dev back: same shape as the real back, selected exactly once. */
export function createMockBackend(
  real: GamedayApi,
  options: GamedayApiOptions = {}
): GamedayApi {
  const mock = options.mockService ?? mockGamedayService;
  return {
    listGamedays(params) {
      return mock.list(params);
    },
    getGameday(id) {
      return mock.get(id);
    },
    createGameday(data) {
      return mock.create(data);
    },
    updateGameday(id, data) {
      return mock.update(id, data);
    },
    patchGameday(id, data) {
      return mock.update(id, data);
    },
    listSeasons(): Promise<Season[]> {
      return Promise.resolve([
        { id: 1, name: '2026 Season' },
        { id: 2, name: '2025 Season' },
      ]);
    },
    listLeagues(): Promise<League[]> {
      return Promise.resolve([
        { id: 1, name: 'DFFL' },
        { id: 2, name: 'DFFL2' },
      ]);
    },
    deleteGameday(id) {
      return mock.delete(id);
    },
    publish(id) {
      return mock.update(id, { status: 'PUBLISHED' });
    },
    getDesignerState(): Promise<{ state_data: FlowState } | null> {
      return Promise.resolve(null);
    },
    updateDesignerState(
      _id,
      state
    ): Promise<{ state_data: FlowState }> {
      return Promise.resolve({ state_data: state });
    },
    saveTemplate(data) {
      return mock.saveTemplate(data);
    },
    getTemplates() {
      return mock.getTemplates();
    },
    getTemplateDetail(id) {
      return real.getTemplateDetail(id);
    },
    getMigrationPlan(gamedayId) {
      return real.getMigrationPlan(gamedayId);
    },
    updateGameResult(_gameId, data) {
      return Promise.resolve({
        ...data,
        status: data.final_score ? 'COMPLETED' : 'IN_PROGRESS',
      });
    },
    updateGameResultDetail(): Promise<void> {
      return Promise.resolve();
    },
    getGamedayGames(): Promise<GameResultsDisplay[]> {
      return Promise.resolve([]);
    },
    updateBulkGameResults(): Promise<void> {
      return Promise.resolve();
    },
    autoAssignOfficials(): Promise<{
      assigned_count: number;
      assignments: Record<string, number>;
    }> {
      return Promise.resolve({ assigned_count: 0, assignments: {} });
    },
    searchTeams(query) {
      const mockTeams = [
        { id: 101, text: 'Augsburg Lions' },
        { id: 102, text: 'Munich Cowboys' },
        { id: 103, text: 'Berlin Adler' },
        { id: 104, text: 'Hamburg Sea Devils' },
        { id: 105, text: 'Frankfurt Galaxy' },
      ];
      return Promise.resolve(
        mockTeams.filter((team) =>
          team.text.toLowerCase().includes(query.toLowerCase())
        )
      );
    },
  };
}

/** One backend decision replaces the legacy 19-fold `isDev && !forceClient`. */
export function selectGamedayBackend(
  options: GamedayApiOptions = {}
): GamedayApi {
  const real = createRealBackend(options);
  const useMock =
    (options.isDev ?? import.meta.env.DEV) && !(options.forceClient ?? false);
  return useMock ? createMockBackend(real, options) : real;
}

export const gamedayApi = selectGamedayBackend({
  forceClient:
    typeof import.meta !== 'undefined' && import.meta.env.MODE === 'test',
});
