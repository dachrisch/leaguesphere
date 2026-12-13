/**
 * Public types of the designer and gameday clients.
 *
 * They used to live in `designerApi.legacy.ts`, which the Layer 10 follow-up
 * deleted; the shared clients import and re-export them from here so the
 * `../api/designerApi` import path keeps its type surface.
 */

export interface TeamRecord {
  id: number;
  name: string;
  association_id?: number | null;
  association_abbr?: string | null;
  association_name?: string | null;
}

/**
 * The designer actions `ConfigView` decides for the signed-in user (R3-8).
 *
 * They are hints for the UI only (R60): a guard hides or disables, the server
 * decides every write on its own grants.
 */
export type DesignerPermission =
  | 'template.share'
  | 'template.share_global'
  | 'team.create_mock';

/** `ConfigView.permissions`: every designer action, answered. */
export type DesignerPermissions = Record<DesignerPermission, boolean>;

export interface DesignerConfig {
  mock_teams: boolean;
  permissions: DesignerPermissions;
  username: string;
  avatar_url: string | null;
}

export interface SwissSetupRequest {
  seed_team_ids: number[];
  rounds: number;
  fields: number;
  game_duration: number;
  round_start_overrides?: Record<string, string>;
}

export interface SwissTournamentConfig {
  seedOrder: number[];
  rounds: number;
  fields: number;
  gameDuration: number;
  roundStartTimes: Record<string, string>;
  completedRounds: Array<{ round: number; gameIds: number[]; bye: number | null }>;
  byes: Record<string, number>;
}

export interface SwissPairing {
  home_team_id: number;
  away_team_id: number;
}

export interface SwissGeneratedRound {
  success: boolean;
  round: number;
  pairings: SwissPairing[];
  bye_team_id: number | null;
  game_ids: number[];
}

export interface SwissRoundPreview {
  success: boolean;
  round: number;
  pairings: SwissPairing[];
  bye_team_id: number | null;
  game_ids: number[];
}

export interface SwissGeneratePairingOverride {
  home_team_id: number;
  away_team_id: number;
  field?: number;
  start_time?: string;
}

export interface SwissGenerateOverrides {
  pairings: SwissGeneratePairingOverride[];
  bye_team_id?: number | null;
}

export interface SwissStandingRow {
  team_id: number;
  team_name: string;
  seed: number;
  played: number;
  wins: number;
  draws: number;
  losses: number;
  points_for: number;
  points_against: number;
  byes: number;
  points: number;
}

export interface SwissStandings {
  standings: SwissStandingRow[];
  rounds_completed: number;
  rounds_total: number;
}
