import type { Game, Tick } from "./types";

/**
 * A game's available data quality, classified from its loaded ticks:
 * - `result`: no ticks at all (`tick_count === 0`) — only a score is known.
 * - `full`: at least one tick is a play-level type (pass/run/sack/field position).
 * - `points`: ticks exist, but none of them are play-level.
 */
export type DataTier = "result" | "points" | "full";

const FULL_TICK_TYPES: ReadonlySet<string> = new Set([
  "pass",
  "pass_incomplete",
  "run",
  "sack",
  "field_position",
]);

function isFullTick(tick: Tick): boolean {
  return FULL_TICK_TYPES.has(tick.type);
}

export function gameDataTier(
  game: Pick<Game, "tick_count" | "ticks">,
): DataTier {
  if (game.tick_count === 0) {
    return "result";
  }
  return game.ticks.some(isFullTick) ? "full" : "points";
}
