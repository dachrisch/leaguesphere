/**
 * TypeScript types for Game Progress Dashboard
 */

export interface GameResult {
  fh: number | null;
  sh: number | null;
  pa: number | null;
}

export interface GameInfo {
  id: number;
  field: number;
  scheduled: string;
  status: string;
  gameStarted: string | null;
  gameFinished: string | null;
  gameresult: GameResult | null;
}

export interface GamedayProgress {
  id: number;
  name: string;
  date: string;
  start: string;
  status: string;
  computed_status?: string;
  league: number;
  league_display: string;
  season: number;
  season_display: string;
  games: GameInfo[];
}

export interface ClubOption {
  id: number;
  name: string;
  slug: string;
}

export interface ClubMetricsWindow {
  start: string;
  end: string;
}

export interface UpcomingVenueGameday {
  id: number;
  name: string;
  date: string;
  start: string;
  league: number;
  league_display: string;
  season: number;
  season_display: string;
}

export interface RefereeCoverage {
  games: number;
  required_positions: number;
  assigned_positions: number;
  fully_covered_games: number;
  coverage_rate: number;
  license_checked_games: number;
  license_compliant_games: number;
}

export interface ClubInWindowMetrics {
  upcoming_gamedays: UpcomingVenueGameday[];
  live_games: number;
  recent_results: number;
  referee_coverage: RefereeCoverage;
}

export type ClubCategoryKey = 'adults' | 'women' | 'youth' | 'unknown';

export interface ClubCategoryRow {
  key: ClubCategoryKey;
  teams: number;
  players: number;
  sideline: number;
}

export interface ClubSeasonAggregates {
  categories: ClubCategoryRow[];
  referees: number;
  games_played: number;
  wins: number;
  losses: number;
  ties: number;
  points_scored: number;
  points_conceded: number;
}

export interface ClubMetricsClub {
  id: number;
  name: string;
  slug: string;
  season: { id: number; name: string } | null;
  in_window: ClubInWindowMetrics;
  season_aggregates: ClubSeasonAggregates;
}

export interface ClubMetricsResponse {
  window: ClubMetricsWindow;
  clubs: ClubOption[];
  club: ClubMetricsClub | null;
}

export interface GamedayStats {
  total: number;
  played: number;
  live: number;
  pending: number;
  percentComplete: number;
}

export interface GamedayWithStats extends GamedayProgress {
  stats: GamedayStats;
  minutesUntilStart?: number;
  isStale?: boolean;
}

export type GamedayCategory = 'live' | 'soon' | 'today' | 'recent' | 'upcoming';

export interface GameProgressState {
  loading: boolean;
  error: Error | null;
  gamedays: GamedayProgress[];

  // Categorized groupings
  live: GamedayWithStats[];
  soon: GamedayWithStats[];
  today: GamedayWithStats[];
  recent: GamedayWithStats[];
  upcoming: GamedayWithStats[];

  // Metadata
  totalLiveGames: number;
  totalPlayedGamesToday: number;
  todayGamedayCount: number;
}

export const GameStatus = {
  PLANNED: 'Geplant',
  IN_PROGRESS: 'Gestartet',
  COMPLETED: 'beendet',
  FIRST_HALF: '1. Halbzeit',
  SECOND_HALF: '2. Halbzeit',
} as const;

type GameStatusValue = (typeof GameStatus)[keyof typeof GameStatus];

// Statuses that mean a game is live right now. The live scoreboard flow
// (GameinfoWrapper) writes '1. Halbzeit' / '2. Halbzeit', while the REST PATCH
// flow writes 'Gestartet'. All three must be treated as in progress.
export const LIVE_STATUSES: readonly GameStatusValue[] = [
  GameStatus.IN_PROGRESS,
  GameStatus.FIRST_HALF,
  GameStatus.SECOND_HALF,
];
