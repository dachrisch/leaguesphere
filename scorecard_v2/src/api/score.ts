import { apiPut } from "./client";

/** One cumulative half score; `home`/`away` are the current totals. */
export interface ScoreInput {
  half: 1 | 2;
  home: number;
  away: number;
}

/** The stored halves and the totals after the write. */
export interface ScoreAnswer {
  half: 1 | 2;
  home: number;
  away: number;
  fh: { home: number; away: number };
  sh: { home: number; away: number };
}

/**
 * Write the exact current score for the half the official is in.
 *
 * Online only: a score set is state-replacing and must order against queued
 * events, so this deliberately does not go through the offline outbox.
 */
export function putScore(gameId: number, input: ScoreInput): Promise<ScoreAnswer> {
  return apiPut<ScoreAnswer>(`/api/game/${gameId}/score`, input);
}
