/**
 * What a refused offline op looks like to the official (R64).
 *
 * A 403 after a role change, a reassigned game or a league switch is terminal:
 * the op stays out of the queue, is never sent again, and is kept on the
 * device. These pure helpers name it (with the game it belongs to and the
 * active league around it) and turn it into the export the official hands on —
 * nothing here touches IndexedDB or React, so the wording and the payload are
 * tested without a browser.
 */
import type { Game } from "../api/types";
import { opLabel } from "./opLabel";
import type { StoredOp } from "./types";

/** "1 Eintrag verweigert" / "3 Einträge verweigert". */
export function refusalNotice(count: number): string {
  return count === 1 ? "1 Eintrag verweigert" : `${count} Einträge verweigert`;
}

/**
 * Why the queue holds refused entries, in one sentence: a new sign-in does not
 * help, so the official must not wait for the strip to clear by itself.
 */
export const REFUSAL_WHY =
  "Der Server hat diese Einträge nach einer Rechteänderung abgelehnt. " +
  "Sie werden nicht erneut gesendet.";

/** The least a games list must carry to name a refused op's game. */
export type RefusedGame = Pick<Game, "id" | "home" | "away">;

function teamLabel(name: string | null | undefined): string {
  return name !== null && name !== undefined && name.trim() !== "" ? name : "–";
}

function gameOf(
  op: StoredOp,
  games: readonly RefusedGame[],
): RefusedGame | undefined {
  return games.find((game) => game.id === op.gameId);
}

/**
 * The game a refused op belongs to: "Ravens – Wolves" from the gameday's
 * loaded list, or "Spiel #42" for a game that list does not hold (another
 * gameday), so the row is never anonymous.
 */
export function refusedGameLabel(
  op: StoredOp,
  games: readonly RefusedGame[] = [],
): string {
  const game = gameOf(op, games);
  if (game === undefined) {
    return `Spiel #${op.gameId}`;
  }
  return `${teamLabel(game.home)} – ${teamLabel(game.away)}`;
}

export interface RefusalExportOptions {
  /** The games the calling screen has loaded (names the game per op). */
  games?: readonly RefusedGame[];
  /**
   * The active league of the screen (the gameday's league). Only applied to
   * ops whose game is in {@link RefusalExportOptions.games}: a refusal from
   * another gameday must not claim the wrong tenant.
   */
  league?: string | null;
}

/** One exported refusal, as JSON: what the official keeps or hands on. */
export interface RefusalExportRow {
  gameId: number;
  game: string;
  league: string | null;
  kind: string;
  label: string;
  payload: unknown;
  reason: string | null;
  refusedAt: number | null;
  recordedBy: string | null;
  deviceId: string | null;
}

/**
 * The refused ops as a JSON document, one row per op. The browser keeps the
 * rows regardless; this is the copy that survives the device (export, a
 * printed report, a support ticket).
 */
export function refusalExport(
  ops: readonly StoredOp[],
  { games = [], league = null }: RefusalExportOptions = {},
): string {
  const rows: RefusalExportRow[] = ops.map((op) => ({
    gameId: op.gameId,
    game: refusedGameLabel(op, games),
    league: gameOf(op, games) === undefined ? null : (league ?? null),
    kind: op.kind,
    label: opLabel(op.kind),
    payload: op.payload,
    reason: op.refusedReason ?? op.failedReason ?? null,
    refusedAt: op.refusedAt ?? null,
    recordedBy: op.recordedBy ?? null,
    deviceId: op.deviceId ?? null,
  }));
  return JSON.stringify(rows, null, 2);
}
