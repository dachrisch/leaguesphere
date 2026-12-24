import type { Gameday as ApiGameday } from 'ls-client';

export type Side = "home" | "away" | null;

// eslint-disable-next-line no-restricted-syntax -- C3b contract finding (#2748): the feed's team envelope, not `TeamSerializer`.
export interface Team {
  id: number;
  name: string;
  full_name: string;
  /** Resolved fan-facing display name (#3267); optional for old servers. */
  display_name?: string;
  /** Former names for the current-season hint (#3266); optional. */
  formerly?: string;
  score: number | null;
  isInPossession: boolean;
  logo: string | null;
  fh: number | null;
  sh: number | null;
}

export interface Tick {
  text: string;
  type: string;
  team: Side;
  time: string;
  value?: number | null;
}

/** The public notice (or cancellation) of a gameday (F5.2). */
export interface GamedayNotice {
  kind: "info" | "cancel";
  message: string;
}

/** The gameday reference the feed sends (`GamedaySerializer` subset). */
export type Gameday = Required<Pick<ApiGameday, 'id' | 'name' | 'address'>> & {
  notice: GamedayNotice | null;
};

export interface Game {
  gameId: number;
  status: string;
  standing: string;
  stage: string;
  field: number;
  league: string;
  gameday: Gameday;
  time: string;
  scheduled_at: string;
  tick_count: number;
  home: Team;
  away: Team;
  ticks: Tick[];
}

export interface GamedayGroup {
  gameday: Gameday;
  league: string;
  games: Game[];
}
