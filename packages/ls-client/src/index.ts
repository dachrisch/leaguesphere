/**
 * Shared HTTP client for LeagueSphere frontends (Phase 4, #2540).
 *
 * Layer 1 shipped `snapshotUrl`; Layer 2 adds the typed request core, the one
 * error type and the canonical-token auth contract. No app imports the core
 * until its own migration layer, which keeps this layer merge-safe.
 */

export { createClient, parseRetryAfter, setLanguageProvider } from './http';
export { LsApiError } from './error';
export {
  clearToken,
  createAuth,
  readToken,
  TOKEN_KEY,
  writeToken,
} from './auth';
export type {
  ClientConfig,
  CsrfConfig,
  Fetcher,
  RequestOptions,
  TokenStorage,
} from './types';
export {
  DEFAULT_LOGIN_URL,
  readLoginUrl,
} from './loginUrl';
export {
  can,
  createPermissions,
  LEAGUE_BOOT_ID,
  NO_PERMISSIONS,
  PERMISSIONS_PATH,
  readLeagueBoot,
  refusalOf,
  REQUEST_ACCESS_PATH,
  requestAccessUrl,
} from './permissions';
export {
  offerAccessRequest,
  REQUEST_ACCESS_DIALOG_ID,
} from './requestAccess';
export type { RequestAccessOptions } from './requestAccess';
export type {
  AccessRefusal,
  LeagueBoot,
  MePermissions,
  PermissionAction,
  PermissionsCache,
  PermissionsConfig,
  PermissionsView,
  PermissionUser,
} from './permissions';
export { createTrackEvent, selectTrackEvent } from './trackEvent';
export type {
  TrackEvent,
  TrackEventAuth,
  TrackEventOptions,
} from './trackEvent';

// Generated from schema/openapi.yaml (Phase 8, C2). Types only: no runtime code.
export type {
  ClubCategoryRow,
  ClubInWindowMetrics,
  ClubMetricsClub,
  ClubMetricsResponse,
  ClubMetricsWindow,
  ClubOption,
  ClubSeasonAggregates,
  components,
  CurrentUser,
  Gameday,
  GamedayList,
  Gameinfo,
  GameLog,
  paths,
  NavCatalogueResponse,
  RefereeCoverage,
  Team,
  TeamDirectoryEntry,
  UpcomingVenueGameday,
  User,
} from './api-types';
// Generated from the sport definition (Phase 8, V2). The wire name is stored
// data; switch on `EventCode`, render `labelOf`.
export { eventLabelKey, EVENTS, EVENT_CODES, labelOf, wireOf } from './vocabulary';
export type { EventCode } from './vocabulary';

export type SnapshotInclude = 'games' | 'teams' | 'standings' | 'live';

export interface SnapshotFilters {
  season?: number;
  /** Seasons whose name starts with this year ("2025" → "2025/2026"). */
  year?: string;
  league?: number;
  dateFrom?: string;
  dateTo?: string;
  /** Readonly so the characterisation test's `as const` pins survive the move. */
  include?: readonly SnapshotInclude[];
}

/** /api/snapshot/ is the public widget's only data source. */
export function snapshotUrl(
  teamIds: number[],
  filters: SnapshotFilters = {}
): string {
  const params = new URLSearchParams();
  teamIds.forEach((id) => params.append('team', String(id)));
  params.set('include', (filters.include ?? ['games']).join(','));
  if (filters.season !== undefined) {
    params.set('season', String(filters.season));
  }
  if (filters.year !== undefined) {
    params.set('year', filters.year);
  }
  if (filters.league !== undefined) {
    params.set('league', String(filters.league));
  }
  if (filters.dateFrom !== undefined) {
    params.set('date_from', filters.dateFrom);
  }
  if (filters.dateTo !== undefined) {
    params.set('date_to', filters.dateTo);
  }
  return `/api/snapshot/?${params.toString()}`;
}
