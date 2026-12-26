import type { Gameday as ApiGameday } from 'ls-client';

export type GameOverviewInfo = {
  officialsTeamName: string;
  games: Game[];
  gamedays: Gameday[];
};

/** The gameday reference in the games overview (`GamedaySerializer` subset). */
export type Gameday = Pick<ApiGameday, 'id' | 'name'>;

export type Roster = Player[];

/** One sideline entry (Trainer, Physio, ...) on the gameday. */
export type SidelineEntry = {
  id: number;
  first_name: string;
  last_name: string;
  pass_number: number;
  role: string;
  present: boolean;
  validationError?: string;
  isBanned?: boolean;
};

export type TeamData = {
  team: Team;
  additionalTeams: Team[];
  official_name: string;
  note: string | null;
};

// eslint-disable-next-line no-restricted-syntax -- C3c contract finding (#2747): the roster response, not `TeamSerializer`.
export type Team = {
  name: string;
  roster: Roster;
  sideline: SidelineEntry[];
  validator: TeamValidator;
};

export type AdditionalTeams = Team[];

export type TeamValidator = {
  max_subs_in_other_leagues?: number;
  minimum_player_strength?: number;
  maximum_player_strength?: number | null;
  max_foreigner_marker_players?: number;
  jerseyNumberBetween?: {
    min: number;
    max: number;
  };
};

export type Player = {
  jersey_number: number;
  id: number;
  first_name: string;
  last_name: string;
  pass_number: number;
  isSelected: boolean;
  foreigner_marker?: boolean;
  has_youth_pass?: boolean;
  validationError?: string;
  isBanned?: boolean;
  isMarkerLimitReached?: boolean;
};

export type jsonTypeTeam = {
  id: string;
  name: string;
  kickoff: string;
  field: number;
  checked: boolean;
}[];

export type Game = {
  gameday_id: number;
  field: number;
  scheduled: string;
  away: apiTeam;
  home: apiTeam;
};

export type GameList = Game[];

export type apiTeam = {
  id: number;
  name: string;
  isChecked: boolean;
  /** False while the team is not known yet ("Gewinner HF1"). */
  isCheckable?: boolean;
};

export type apiTokens = {
  token_key: string;
  user_id: number;
};

export type apiGames = {
  officialsTeamName: string;
  games: [
    {
      id: number;
      field: number;
      scheduled: string;
      officials: number;
      gameday: number;
      away: string;
      home: string;
    }
  ];
};

export type apiGamedays = {
  id: number;
  league_id: number;
  season_id: number;
  date: string;
};

export type apiUsernames = {
  id: number;
  username: string;
};

export type PasscheckVerification = {
  teamId: string;
  gamedayId: string;
  data: {
    official_name: string;
    note: string | null;
    roster: Player[];
    sideline: SidelinePresencePayload[];
  };
};

/** What the PUT writes for one sideline entry. */
export type SidelinePresencePayload = {
  id: number;
  present: boolean;
};
