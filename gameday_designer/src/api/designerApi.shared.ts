/**
 * Layer 6 migration of the designer-template axios client onto ls-client.
 *
 * The verbatim axios client lives in `designerApi.legacy.ts`; `designerApi.ts`
 * is the one-line rollback switch. Error shape, 401 redirect and CSRF defaults
 * stay app-side until the single deletion layer.
 */
import {
  createClient,
  readToken,
  type Fetcher,
  type RequestOptions,
} from 'ls-client';
import type {
  ScheduleTemplate,
  ValidationResult,
  ApplicationResult,
  PaginatedResponse,
  ApplyTemplateRequest,
  CloneTemplateRequest,
  TemplatePreview,
  TemplateUsage,
} from '../types';
import type {
  DesignerConfig,
  SwissSetupRequest,
  SwissTournamentConfig,
  SwissGenerateOverrides,
  SwissGeneratedRound,
  SwissRoundPreview,
  SwissStandings,
} from './designerApi.legacy';
import { readCsrfCookie, toAxiosLikeError } from './apiSupport';

export type {
  TeamRecord,
  DesignerConfig,
  SwissSetupRequest,
  SwissTournamentConfig,
  SwissPairing,
  SwissGeneratedRound,
  SwissRoundPreview,
  SwissGeneratePairingOverride,
  SwissGenerateOverrides,
  SwissStandingRow,
  SwissStandings,
} from './designerApi.legacy';

export interface DesignerApiOptions {
  /** Injected transport seam (F7): defaults to the browser fetch. */
  fetcher?: Fetcher;
  getToken?: () => string | null;
  getCookie?: (name: string) => string | null;
  onUnauthorized?: () => void;
}

export function createDesignerApi(options: DesignerApiOptions = {}) {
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
    baseURL: '/api/designer',
    headers,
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

  let configPromise: Promise<DesignerConfig> | null = null;

  return {
    listTemplates(params?: {
      association?: number;
      search?: string;
      sharing?: 'personal' | 'association' | 'global';
    }): Promise<PaginatedResponse<ScheduleTemplate>> {
      return request('GET', '/templates/', { params });
    },
    getTemplate(id: number): Promise<ScheduleTemplate> {
      return request('GET', `/templates/${id}/`);
    },
    createTemplate(data: Partial<ScheduleTemplate>): Promise<ScheduleTemplate> {
      return request('POST', '/templates/', { body: data });
    },
    updateTemplate(
      id: number,
      data: Partial<ScheduleTemplate>
    ): Promise<ScheduleTemplate> {
      return request('PUT', `/templates/${id}/`, { body: data });
    },
    patchTemplate(
      id: number,
      data: Partial<ScheduleTemplate>
    ): Promise<ScheduleTemplate> {
      return request('PATCH', `/templates/${id}/`, { body: data });
    },
    deleteTemplate(id: number): Promise<void> {
      return request('DELETE', `/templates/${id}/`);
    },
    validateTemplate(id: number): Promise<ValidationResult> {
      return request('GET', `/templates/${id}/validate/`);
    },
    applyTemplate(
      id: number,
      data: ApplyTemplateRequest
    ): Promise<ApplicationResult> {
      return request('POST', `/templates/${id}/apply/`, { body: data });
    },
    cloneTemplate(
      id: number,
      data: CloneTemplateRequest
    ): Promise<ScheduleTemplate> {
      return request('POST', `/templates/${id}/clone/`, { body: data });
    },
    previewTemplate(id: number, gamedayId: number): Promise<TemplatePreview> {
      return request('GET', `/templates/${id}/preview/`, {
        params: { gameday_id: gamedayId },
      });
    },
    getTemplateUsage(id: number): Promise<TemplateUsage> {
      return request('GET', `/templates/${id}/usage/`);
    },
    createTeam(name: string): Promise<{
      id: number;
      name: string;
      association_id?: number | null;
      association_abbr?: string | null;
      association_name?: string | null;
    }> {
      return request('POST', '/teams/', { body: { name } });
    },
    createTeamsBulk(count: number): Promise<
      Array<{
        id: number;
        name: string;
        association_id?: number | null;
        association_abbr?: string | null;
        association_name?: string | null;
      }>
    > {
      return request('POST', '/teams/bulk/', { body: { count } });
    },
    getLeagueTeams(
      gamedayId: number,
      options?: { allTeams?: boolean }
    ): Promise<
      Array<{
        id: number;
        name: string;
        association_id?: number | null;
        association_abbr?: string | null;
        association_name?: string | null;
      }>
    > {
      return request('GET', `/gamedays/${gamedayId}/league-teams/`, {
        params: options?.allTeams ? { scope: 'all' } : undefined,
      });
    },
    getConfig(): Promise<DesignerConfig> {
      if (!configPromise) {
        configPromise = request<DesignerConfig>('GET', '/config/').catch(
          (error: unknown) => {
            configPromise = null;
            throw error;
          }
        );
      }
      return configPromise;
    },
    setupSwissTournament(
      gamedayId: number,
      setup: SwissSetupRequest
    ): Promise<{ success: boolean; config: SwissTournamentConfig }> {
      return request('POST', `/gamedays/${gamedayId}/swiss/setup/`, {
        body: setup,
      });
    },
    generateSwissRound(
      gamedayId: number,
      overrides?: SwissGenerateOverrides
    ): Promise<SwissGeneratedRound> {
      return request('POST', `/gamedays/${gamedayId}/swiss/generate-round/`, {
        body: overrides ?? {},
      });
    },
    previewSwissRound(gamedayId: number): Promise<SwissRoundPreview> {
      return request(
        'POST',
        `/gamedays/${gamedayId}/swiss/generate-round/?dry_run=true`,
        { body: {} }
      );
    },
    getSwissStandings(gamedayId: number): Promise<SwissStandings> {
      return request('GET', `/gamedays/${gamedayId}/swiss/standings/`);
    },
    resetSwissTournament(
      gamedayId: number
    ): Promise<{ success: boolean; deleted_games: number }> {
      return request('POST', `/gamedays/${gamedayId}/swiss/reset/`, {
        body: {},
      });
    },
    updateSwissRoundTimes(
      gamedayId: number,
      overrides: Record<string, string>
    ): Promise<{
      success: boolean;
      roundStartTimes: Record<string, string>;
    }> {
      return request('POST', `/gamedays/${gamedayId}/swiss/round-times/`, {
        body: { round_start_overrides: overrides },
      });
    },
  };
}

/** Singleton used by the app. Injected factories above are the test seam. */
export const designerApi = createDesignerApi();
