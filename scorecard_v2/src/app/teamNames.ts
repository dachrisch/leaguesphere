/**
 * One team name for every scorecard screen.
 *
 * The game row carries the resolved fan display names (`home_display` /
 * `away_display`, #3267); the games list already prefers them. The game log
 * still names the teams by `Team.name` (the short result name), so the
 * preparation card, scoring board, log rows and result would show another name
 * for the same team — #3493.
 *
 * Decorate the log once at the boundary where it enters the app: the side
 * names, every event row's `team` and the stored possession all use the same
 * display string afterwards, while the write paths still resolve their side
 * against those names. The original short name is kept on the team as an
 * internal alias for a legacy queued op from a build before the decoration.
 */
import type { Game, GameLog, GameLogTeam } from "../api/types";

export interface TeamDisplayNames {
  home: string | null;
  away: string | null;
}

/** The original short name, kept only while the log is on this device. */
interface DecoratedTeam extends GameLogTeam {
  short_name?: string | null;
}

function clean(value: string | null | undefined): string | null {
  const text = value?.trim();
  return text === undefined || text === "" ? null : text;
}

/** The name the games list shows for both teams, or the description fallback. */
export function teamDisplayNames(
  game: Pick<Game, "home" | "away" | "home_display" | "away_display">,
): TeamDisplayNames {
  return {
    home: clean(game.home_display) ?? clean(game.home),
    away: clean(game.away_display) ?? clean(game.away),
  };
}

function decorateTeam(
  team: GameLogTeam,
  wanted: string | null,
): { team: GameLogTeam; names: string[]; idName: string | null } {
  const current = team as DecoratedTeam;
  const previousShort = current.short_name ?? null;
  // A nameless side stays nameless: the game row cannot resolve a placeholder
  // the log itself does not name.
  const shown = team.name === null ? null : (wanted ?? team.name);
  const alias = previousShort ?? (shown !== team.name ? team.name : null);
  const next: DecoratedTeam =
    shown === team.name
      ? current
      : {
          ...team,
          name: shown,
          short_name: alias,
        };
  const names = [team.name, previousShort, shown].filter(
    (name): name is string => typeof name === "string" && name.trim() !== "",
  );
  const idName = team.id === null ? null : String(team.id);
  return { team: next, names, idName };
}

function matches(token: string, names: string[], idName: string | null): boolean {
  const needle = token.trim().toLowerCase();
  if (needle === "") {
    return false;
  }
  if (idName !== null && token.trim() === idName) {
    return true;
  }
  return names.some((name) => name.trim().toLowerCase() === needle);
}

function remapName(
  value: string | null | undefined,
  home: { names: string[]; idName: string | null; shown: string | null },
  away: { names: string[]; idName: string | null; shown: string | null },
): string | null | undefined {
  if (typeof value !== "string") {
    return value;
  }
  if (home.shown !== null && matches(value, home.names, home.idName)) {
    return home.shown;
  }
  if (away.shown !== null && matches(value, away.names, away.idName)) {
    return away.shown;
  }
  return value;
}

/**
 * Replace the log's short team names with the game's display names.
 *
 * Idempotent: decorating an already decorated log (or one read back from the
 * device's snapshot) leaves the displayed names unchanged.
 */
export function withTeamDisplayNames(
  log: GameLog,
  names: TeamDisplayNames | null | undefined,
): GameLog {
  if (names === null || names === undefined) {
    return log;
  }
  const home = decorateTeam(log.home, names.home);
  const away = decorateTeam(log.away, names.away);
  const homeRef = {
    names: home.names,
    idName: home.idName,
    shown: home.team.name,
  };
  const awayRef = {
    names: away.names,
    idName: away.idName,
    shown: away.team.name,
  };
  const inPossession = remapName(log.inPossession, homeRef, awayRef);
  const events = log.events?.map((event) => {
    const team = remapName(event.team, homeRef, awayRef);
    return team === event.team ? event : { ...event, team: team as string | null };
  });
  const changed =
    home.team !== log.home ||
    away.team !== log.away ||
    inPossession !== log.inPossession ||
    events !== undefined &&
      events.some((event, index) => event !== log.events?.[index]);
  if (!changed) {
    return log;
  }
  return {
    ...log,
    home: home.team,
    away: away.team,
    ...(inPossession === log.inPossession ? {} : { inPossession }),
    ...(events === undefined ? {} : { events }),
  };
}
