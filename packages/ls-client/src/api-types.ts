/**
 * Friendly names for the generated OpenAPI components (Phase 8, C2).
 *
 * `src/generated/api.ts` is produced by `npm run generate:types` from
 * `schema/openapi.yaml` and checked in CI; do not edit it by hand. This module
 * adds the names the apps use so they do not repeat a component-path string.
 *
 * These are the shapes the serializers actually send. An app whose endpoint
 * returns something else (a computed row, a projection) keeps a local type and
 * records the contract finding; it must not bend the payload to fit.
 */
import type { components } from './generated/api';

/** `GamedaySerializer` — the full gameday. */
export type Gameday = components['schemas']['Gameday'];
/** `GamedayListSerializer` — the dashboard list row. */
export type GamedayList = components['schemas']['GamedayList'];
/** `GameinfoSerializer` — one game's status and scores. */
export type Gameinfo = components['schemas']['Gameinfo'];
/** `GameLogSerializer` — one rendered game log. */
export type GameLog = components['schemas']['GameLog'];
/** `TeamSerializer` — the public team directory entry. */
export type Team = components['schemas']['Team'];
/** The directory row under the name the apps already use. */
export type TeamDirectoryEntry = Team;
/** `User` serializer — id, username, email. */
export type User = components['schemas']['User'];
/** The session user fields the field app reads (`/accounts/auth/user/`). */
export type CurrentUser = Pick<User, 'id' | 'username'> &
  Partial<Pick<User, 'email'>>;

/** `GET /api/nav/catalogue/` — the site header's "Alle Bereiche" menu. */
export type NavCatalogueResponse = components['schemas']['NavCatalogueResponse'];

/** The raw generated document, for a consumer that needs a path or operation. */
export type { components, paths } from './generated/api';

/** Journey club-metrics response contract (#3244). */
export type ClubCategoryRow = components['schemas']['ClubCategoryRow'];
export type ClubInWindowMetrics = components['schemas']['ClubInWindowMetrics'];
export type ClubMetricsClub = components['schemas']['ClubMetricsClub'];
export type ClubMetricsResponse = components['schemas']['ClubMetricsResponse'];
export type ClubMetricsWindow = components['schemas']['ClubMetricsWindow'];
export type ClubOption = components['schemas']['ClubOption'];
export type ClubSeasonAggregates =
  components['schemas']['ClubSeasonAggregates'];
export type RefereeCoverage = components['schemas']['RefereeCoverage'];
export type UpcomingVenueGameday =
  components['schemas']['UpcomingVenueGameday'];
