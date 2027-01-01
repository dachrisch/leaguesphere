export interface JourneyEvent {
  id: number;
  event_name: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface Journey {
  id: number;
  user: number;
  started_at: string;
  ended_at: string | null;
  events: JourneyEvent[];
}

export interface JourneyStats {
  event_name: string;
  count: number;
}

export interface AdoptionStats {
  opens: number;
  published?: number;
  templates?: number;
  migrations?: number;
  completed?: number;
  matches?: number;
}

export interface GlobalAdoptionResponse {
  gameday: AdoptionStats;
  passcheck: AdoptionStats;
  scorecard: AdoptionStats;
}

export interface StatsResponse {
  stats: JourneyStats[];
  total_events: number;
  unique_event_types: number;
}

/**
 * Per-session user journey analysis (reworked "Top Actions" widget).
 * A session is one reconstructed Journey with its ordered, categorized events.
 */
export interface JourneyEventItem {
  name: string;
  category: string;
  meta: Record<string, unknown>;
  at: string;
}

export interface JourneySession {
  id: number;
  user: string;
  started_at: string;
  ended_at: string | null;
  ongoing: boolean;
  duration_s: number;
  event_count: number;
  cat_counts: Record<string, number>;
  events: JourneyEventItem[];
}

export interface JourneySessionsSummary {
  n_sessions: number;
  n_users: number;
  users: string[];
  n_events: number;
  date_min: string | null;
  date_max: string | null;
  top_events: [string, number][];
}

export interface JourneySessionsResponse {
  sessions: JourneySession[];
  summary: JourneySessionsSummary;
}

/**
 * Game creation statistics: designer vs legacy breakdown
 */
export interface TimePeriodStats {
  designer: number;
  legacy: number;
  migrations: number;
  total: number;
  designer_percentage: number;
}

export interface LeagueAdoptionStat {
  league_name: string;
  league_id: number;
  designer: number;
  legacy: number;
  total: number;
  designer_percentage: number;
}

export interface GameCreationStatsResponse {
  summary: Record<string, TimePeriodStats>;  // "7" | "30" | "90"
  by_league: Record<string, LeagueAdoptionStat[]>;  // "7" | "30" | "90"
}

export interface RoleSplit {
  self: number;
  on_behalf: number;
}

export interface BlockedActionStats {
  success: number;
  blocked: number;
  rate: number;
  reasons: Record<string, number>;
}

export interface OfficialsSelfServiceWindow {
  sign_ins: { count: number; officials: number };
  reach: number;
  active_self_service_officials: number;
  activation_rate: number;
  reach_to_write_conversion: number;
  claims: {
    unassigned: RoleSplit;
    mapped: RoleSplit;
  };
  assignments_added: RoleSplit;
  external_games: {
    added_rows: RoleSplit;
    multi_add_submissions: RoleSplit;
    edited: RoleSplit;
    deleted: RoleSplit;
  };
  dffl_cleared: RoleSplit;
  owner_handled_share: number;
  on_behalf_actions: Record<string, number>;
  blocked: Record<string, BlockedActionStats>;
}

export interface OfficialsSelfServiceStatsResponse {
  season: number;
  eligible_officials: number;
  open_unassigned_rows: number;
  windows: Record<string, OfficialsSelfServiceWindow>;
}

/** Read-only roster-management analytics from `/api/journey/roster-management-stats/`. */
export interface RosterAdoption {
  active_teams: number;
  roster_changes: number;
  transfers_decided: number;
  transfer_approval_rate: number;
  requests_decided: number;
  request_approval_rate: number;
  bans_recorded: number;
  season_carryovers: number;
  imports: number;
}

export interface RosterFunnelStats {
  submitted?: number;
  pending: number;
  approved: number;
  rejected: number;
  decided: number;
  approval_rate: number;
  median_decision_hours: number | null;
  by_kind?: Record<string, RosterFunnelStats>;
}

export interface RosterBanStats {
  created: number;
  active: number;
  lifted: number;
  transfer_bans: number;
}

export interface RosterSidelineStats {
  selected_presences: number;
  gamedays_with_sideline: number;
  gamedays_with_passcheck: number;
  gameday_rate: number;
}

export interface RosterLeagueWindow {
  league_id: number;
  league_name: string;
  adoption: RosterAdoption;
  transfers: RosterFunnelStats;
  requests: RosterFunnelStats;
  bans: RosterBanStats;
  sideline: RosterSidelineStats;
}

export interface RosterManagementWindow
  extends Omit<RosterLeagueWindow, 'league_id' | 'league_name'> {
  by_league: RosterLeagueWindow[];
}

export interface RosterReadiness {
  registered_teams: number;
  teams_with_active_players: number;
  active_player_rows: number;
  sideline_entries: number;
  teams_with_sideline_entries: number;
  participating_teams: number;
  teams_with_gameday_selection: number;
  player_coverage_rate: number;
  gameday_selection_rate: number;
}

export interface RosterManagementStatsResponse {
  season: string | null;
  windows: Record<string, RosterManagementWindow>;
  readiness: RosterReadiness;
}

export interface ClubCoverageStats {
  total: number;
  with_teams: number;
  with_logo: number;
  with_contact: number;
  with_address: number;
  with_venue_address: number;
  with_coordinates: number;
  missing_venue: number;
  missing_coordinates: number;
}

export interface ClubTeamStats {
  total: number;
  with_club: number;
  sg: number;
  without_single_club: number;
  with_category: number;
  single_team_clubs: number;
}

export interface ClubActivityStats {
  profile_updates: number;
  team_created: number;
  team_renamed: number;
  team_moved: number;
  referee_reassignments: number;
  sg_membership_changes: number;
}

export interface LeaveRenameStats {
  submitted: number;
  pending: number;
  approved: number;
  rejected: number;
  decided: number;
  approval_rate: number;
  median_decision_hours: number | null;
  with_new_club: number;
  club_changes: number;
  renames: number;
}

export interface ClubManagementWindow {
  activity: ClubActivityStats;
  leave_rename: LeaveRenameStats;
}

export interface PendingBacklogStats {
  total: number;
  older_than_7_days: number;
  older_than_30_days: number;
  oldest_days: number | null;
}

export interface ClubManagementStatsResponse {
  clubs: ClubCoverageStats;
  teams: ClubTeamStats;
  windows: Record<string, ClubManagementWindow>;
  pending_backlog: PendingBacklogStats;
}

export interface FlagFunEventCounts {
  created: number;
  edited: number;
  withdrawn: number;
  blocked: number;
  distinct_teams: number;
  distinct_submitters: number;
}

export interface FlagFunAdoptionStats {
  teams_adopted: number;
  eligible_teams: number;
  adoption_rate: number;
}

export interface FlagFunNameKinds {
  exact_existing: number;
  variant_existing: number;
  new: number;
}

export interface FlagFunFreeTextStats {
  additional_teams_known: number;
  additional_teams_free_text: number;
  additional_referees_known: number;
  additional_referees_free_text: number;
  free_text_share: number;
}

export interface FlagFunLeadTimeStats {
  average_lead_days: number;
  median_lead_days: number | null;
}

export interface FlagFunAssociationBreakdown {
  association_id: number;
  abbr: string;
  name: string;
  created: number;
  edited: number;
  withdrawn: number;
  teams: number;
  withdrawal_rate: number;
}

export interface FlagFunRegistrationWindow {
  events: FlagFunEventCounts;
  withdrawal_rate: number;
  adoption: FlagFunAdoptionStats;
  name_kinds: FlagFunNameKinds;
  variant_rate: number;
  new_rate: number;
  free_text: FlagFunFreeTextStats;
  lead_time: FlagFunLeadTimeStats;
  by_association: FlagFunAssociationBreakdown[];
}

export interface FlagFunRegistrationStatsResponse {
  eligible_teams: number;
  windows: Record<string, FlagFunRegistrationWindow>;
}
