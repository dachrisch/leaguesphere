import type { Game, Side, Tick } from "./types";

export interface TeamGameStats {
  firstDowns: number;
  penalties: number;
  turnovers: number;
  timeouts: number;
}

const COUNTED_TYPES: Record<keyof TeamGameStats, string> = {
  firstDowns: "first_down",
  penalties: "penalty",
  turnovers: "turnover",
  timeouts: "timeout",
};

function emptyStats(): TeamGameStats {
  return { firstDowns: 0, penalties: 0, turnovers: 0, timeouts: 0 };
}

function countForSide(ticks: readonly Tick[], side: Side): TeamGameStats {
  const stats = emptyStats();
  for (const tick of ticks) {
    if (tick.team !== side) {
      continue;
    }
    for (const key of Object.keys(COUNTED_TYPES) as (keyof TeamGameStats)[]) {
      if (tick.type === COUNTED_TYPES[key]) {
        stats[key] += 1;
      }
    }
  }
  return stats;
}

export function gameStats(
  game: Pick<Game, "ticks">,
): { home: TeamGameStats; away: TeamGameStats } {
  return {
    home: countForSide(game.ticks, "home"),
    away: countForSide(game.ticks, "away"),
  };
}
