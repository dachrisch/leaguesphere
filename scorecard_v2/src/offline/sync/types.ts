import type { PendingOp } from "../types";

/** The sync engine's public contract; `sync.ts` re-exports it. */

export interface Transport {
  /**
   * Rejects with an `ApiError`-shaped error; resolves with the server's answer
   * (a log payload for a log write, `undefined` for the rest). The queue does
   * not interpret the answer — it hands it back to {@link Transport.landed}.
   */
  send(op: PendingOp): Promise<unknown>;
  /**
   * The op is gone from the queue: publish what `send` resolved with.
   *
   * Deliberately separate from {@link Transport.send}: publishing inside the
   * request lets the screen adopt the server's log while the op is still
   * queued, and the optimistic replay then adds it a second time (a doubled
   * score for one frame).
   */
  landed?(op: PendingOp, result: unknown): void;
}

export interface SyncState {
  /** Ops still waiting to be delivered, across every game this engine drained. */
  pending: number;
  /** Ops the server rejected; they need a retry or a drop. */
  failed: number;
  /**
   * Ops the server refused after a role change (R64): terminal, kept on the
   * device for export, never replayed. They need no action from the official.
   */
  refused: number;
  syncing: boolean;
  /**
   * The pause blocking the game in question (see {@link Sync.stateFor}), or the
   * app-wide pause for {@link Sync.state}. `device` is per game.
   */
  paused: "offline" | "auth" | "device" | null;
}

export type PauseReason = NonNullable<SyncState["paused"]>;

export interface SyncCounts {
  pending: number;
  failed: number;
  /** Terminal 403 refusals (R64); never sent again. */
  refused: number;
}

export interface Sync {
  /**
   * Drain one game. Resolves when the flush stopped, never rejects.
   *
   * "Resolves" is not "drained": if another tab holds the game's lock this
   * returns immediately without sending anything — that tab drains and
   * broadcasts `changed`. A caller that needs the final queue state (the
   * finalise guard) must read {@link Sync.counts}, not trust this promise.
   */
  flush(gameId: number): Promise<void>;
  /** Drain every game this engine has seen (used by `online`). */
  flushAll(): Promise<void>;
  /**
   * The queue of one game, read from IndexedDB — unlike {@link Sync.state} it
   * is correct after a reload. The finalise guard in Task 20 consumes this.
   */
  counts(gameId: number): Promise<SyncCounts>;
  /**
   * Re-read the queue and publish the counts after a direct outbox change
   * (an undo removing its row, the badge dropping a rejected one). Cheap: it
   * only re-reads the games the engine already knows.
   */
  refresh(): void;
  /** The engine-wide state, for a badge that is not tied to one game. */
  state(): SyncState;
  /**
   * The state as it applies to one game. A device lock is per game, so game B
   * must keep syncing (and stay writable) while game A is read-only.
   */
  stateFor(gameId: number): SyncState;
  /** The pause blocking one game, if any (`null` when it may drain). */
  pausedFor(gameId: number): PauseReason | null;
  /**
   * The op the engine is sending for a game right now, or `null`. The session
   * needs it: undoing a synthetic row whose op is in flight must not remove it
   * locally, or the row would vanish on screen but stay on the server.
   */
  sendingOp(gameId: number): string | null;
  /**
   * Stop sending. `offline`/`auth` are app-wide; a `device` pause belongs to
   * one game (another device holds it) and takes its id.
   */
  pause(reason?: PauseReason, gameId?: number): void;
  /**
   * Clear a pause and drain again (after a re-login, or a staff unlock). With a
   * `gameId` only that game's device pause goes; the app-wide pauses are
   * lifted either way, because a re-login unlocks every game.
   */
  resume(gameId?: number): Promise<void>;
  /** Remove listeners, timers and the channel. The queue itself survives. */
  dispose(): void;
}

export type Outcome =
  | { kind: "sent" }
  | { kind: "rejected" }
  | { kind: "refused" }
  | { kind: "stopped"; reason: "offline" | "server"; retryAfterMs?: number }
  | { kind: "paused" };
