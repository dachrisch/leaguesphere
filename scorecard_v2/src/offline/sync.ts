/**
 * The sync engine: drains one game's outbox, one op at a time, FIFO.
 *
 * Why it looks like this:
 *
 * - **FIFO and stop-on-transient.** The server rebuilds the log from the order
 *   it receives, so an op is only skipped when the server will never accept it
 *   (`400`/`422` → failed). A network failure or a `5xx` stops the flush and
 *   keeps the rest: reordering a game's events is worse than a late sync.
 * - **Pauses instead of deletions.** `401`, a `403` about the session/CSRF and
 *   a `409` device-lock answer must not destroy a game's events; they pause the
 *   queue until the app calls {@link Sync.resume} (`"device"` also means
 *   read-only). Any other `403` is a refusal (R64: a role change, a reassigned
 *   game, a league switch): it leaves the FIFO for good and is kept for export
 *   instead of wedging the game's queue forever, and it is never replayed. A
 *   device lock is recorded per game, so it never makes another game read-only.
 * - **One drainer.** An in-module promise per game stops a double tap from
 *   sending twice, and `navigator.locks` stops a second tab from draining the
 *   same game. When a browser has no lock manager, a module-level guard shared
 *   by every engine in the tab takes over. The server's `client_id` dedupe is
 *   the last line of defence.
 * - **No spinning.** A stopped flush schedules a capped exponential retry per
 *   game (1 s → 30 s); a `429` with `Retry-After` wins over the backoff. `online`
 *   and a visible tab reset the backoff and retry now.
 * - **Tabs cooperate.** A `BroadcastChannel` tells the other tabs to re-read
 *   the queue (they never share memory, only the IndexedDB rows) and carries a
 *   manual pause, so another tab's `visibilitychange` cannot lift it.
 */
import type { Outbox } from "./outbox";
import { isPauseReason, openChannel, type SyncMessage } from "./sync/channel";
import { classify, statusOf } from "./sync/conflict";
import { withLock } from "./sync/queue";
import { BACKOFF_MAX_MS, BACKOFF_START_MS } from "./sync/retry";
import type {
  Outcome,
  PauseReason,
  Sync,
  SyncCounts,
  SyncState,
  Transport,
} from "./sync/types";
import type { PendingOp } from "./types";

// The public surface: the engine below plus the pieces in `sync/`.
export { CHANNEL_NAME } from "./sync/channel";
export {
  classify,
  DEVICE_LOCK_DETAIL,
  isDeviceLockError,
} from "./sync/conflict";
export type {
  PauseReason,
  Sync,
  SyncCounts,
  SyncState,
  Transport,
} from "./sync/types";

export function createSync(
  outbox: Outbox,
  transport: Transport,
  onChange: (state: SyncState) => void,
): Sync {
  const knownGames = new Set<number>();
  const inFlight = new Map<number, Promise<void>>();
  const channel = openChannel();

  let paused: PauseReason | null =
    globalThis.navigator?.onLine === false ? "offline" : null;
  // A device lock is per game: game A held by another device must not turn
  // game B read-only or stall B's queue. `paused` stays the app-wide pause
  // (offline, expired session) and is the fallback for an unscoped device
  // pause ("this whole device is read-only").
  const devicePauses = new Map<number, PauseReason>();
  /** The op each game's drain is sending right now (undo guard). */
  const sending = new Map<number, string>();
  // A pause the app asked for (`pause()`) is only lifted by `resume()`; the
  // ones the engine detects itself are retried by the backoff and `online`.
  // It is sticky across tabs: a manual pause carries `manual: true` on the
  // channel so another tab's visibility retry cannot lift it.
  let manualPause = false;
  // Counted, not a flag: two games (or two `flushAll` callers) can be in
  // flight at once and the state must stay "syncing" until the last one ends.
  let activeFlushes = 0;
  let last: SyncState = {
    pending: 0,
    failed: 0,
    refused: 0,
    syncing: false,
    paused,
  };
  // One retry timer per game: game 1 backing off after a 503 must not be
  // cancelled by a successful flush of game 2.
  const retries = new Map<
    number,
    { timer: ReturnType<typeof setTimeout> | null; step: number }
  >();
  let disposed = false;

  function isSyncing(): boolean {
    return activeFlushes > 0;
  }

  /** The pause that blocks one game: its own device lock first, then the app. */
  function pausedFor(gameId: number): PauseReason | null {
    return devicePauses.get(gameId) ?? paused;
  }

  async function totals(): Promise<SyncCounts> {
    let pending = 0;
    let failed = 0;
    let refused = 0;
    for (const gameId of knownGames) {
      const [waiting, rejected, blocked] = await Promise.all([
        outbox.pending(gameId),
        outbox.failed(gameId),
        outbox.refused(gameId),
      ]);
      pending += waiting.length;
      failed += rejected.length;
      refused += blocked.length;
    }
    return { pending, failed, refused };
  }

  async function emit(): Promise<void> {
    if (disposed) {
      return;
    }
    try {
      const counts = await totals();
      last = { ...counts, syncing: isSyncing(), paused };
    } catch {
      // A status listener must not break a flush; the counts simply stay one
      // step behind until the next emit succeeds.
      last = { ...last, syncing: isSyncing(), paused };
    }
    try {
      onChange(last);
    } catch {
      // A throwing subscriber is the subscriber's problem.
    }
  }

  function broadcast(message: SyncMessage): void {
    if (disposed || channel === null) {
      return;
    }
    try {
      channel.postMessage(message);
    } catch {
      // Other tabs are gone or the channel was closed mid-flight.
    }
  }

  function setPaused(reason: PauseReason | null, announce = true): void {
    if (paused === reason) {
      return;
    }
    paused = reason;
    if (announce) {
      broadcast(
        reason === null
          ? { type: "resumed" }
          : { type: "paused", reason, manual: manualPause },
      );
    }
    void emit();
  }

  /**
   * The server answered that another device holds `gameId`. Only that game
   * stops; the other games' queues are untouched and keep draining.
   */
  function pauseDevice(gameId: number): void {
    if (devicePauses.get(gameId) === "device") {
      // A second op of the same game found the same lock: report the blocked
      // queue instead of announcing the same pause twice.
      void emit();
      return;
    }
    devicePauses.set(gameId, "device");
    broadcast({ type: "paused", reason: "device", gameId });
    void emit();
  }

  /** Drop one game's timer but keep its backoff step. */
  function clearRetryTimer(gameId: number): void {
    const entry = retries.get(gameId);
    if (entry !== undefined && entry.timer !== null) {
      clearTimeout(entry.timer);
      entry.timer = null;
    }
  }

  /** Drop every timer and every backoff step (`online`, `resume`, `dispose`). */
  function clearRetries(): void {
    for (const entry of retries.values()) {
      if (entry.timer !== null) {
        clearTimeout(entry.timer);
      }
    }
    retries.clear();
  }

  function scheduleRetry(
    gameId: number,
    retryAfterMs?: number,
  ): void {
    if (disposed) {
      return;
    }
    const entry = retries.get(gameId);
    if (entry !== undefined && entry.timer !== null) {
      return;
    }
    const step = (entry?.step ?? 0) + 1;
    const backoff = Math.min(
      BACKOFF_START_MS * 2 ** (step - 1),
      BACKOFF_MAX_MS,
    );
    // A server telling us when to come back (`429` + `Retry-After`) beats our
    // own guess, but never waits longer than the cap.
    const delay =
      retryAfterMs !== undefined
        ? Math.min(Math.max(retryAfterMs, 0), BACKOFF_MAX_MS)
        : backoff;
    const timer = setTimeout(() => {
      const current = retries.get(gameId);
      if (current !== undefined) {
        current.timer = null;
      }
      if (disposed) {
        return;
      }
      // An offline pause the engine set itself is only a report; a manual one
      // belongs to the app and has to survive the retry.
      if (paused === "offline" && !manualPause) {
        setPaused(null);
      }
      if (pausedFor(gameId) !== null) {
        return;
      }
      void flush(gameId);
    }, delay);
    retries.set(gameId, { timer, step });
  }

  async function attempt(op: PendingOp): Promise<Outcome> {
    sending.set(op.gameId, op.id);
    let result: unknown;
    try {
      result = await transport.send(op);
    } catch (error) {
      sending.delete(op.gameId);
      // Undoing something that is already gone is a successful replay: the
      // server answers 404 once another tab (or an earlier attempt whose
      // answer was lost) deleted the row or the game.
      if (op.kind === "delete" && statusOf(error) === 404) {
        await outbox.remove(op.id);
        broadcast({ type: "changed", gameId: op.gameId });
        return { kind: "sent" };
      }
      const verdict = classify(error);
      if (verdict.kind === "transient") {
        if (verdict.reason === "offline") {
          setPaused("offline");
        }
        return {
          kind: "stopped",
          reason: verdict.reason,
          retryAfterMs: verdict.retryAfterMs,
        };
      }
      if (verdict.kind === "auth") {
        setPaused("auth");
        return { kind: "paused" };
      }
      if (verdict.kind === "device") {
        // Only this game is held: the others keep draining.
        pauseDevice(op.gameId);
        return { kind: "paused" };
      }
      if (verdict.kind === "refused") {
        // Terminal (R64): kept on the device for export, never sent again.
        await outbox.markRefused(op.id, verdict.reason, {
          action: verdict.action,
          scope: verdict.scope,
        });
        broadcast({ type: "changed", gameId: op.gameId });
        return { kind: "refused" };
      }
      await outbox.markFailed(op.id, verdict.reason);
      broadcast({ type: "changed", gameId: op.gameId });
      return { kind: "rejected" };
    }
    try {
      // A duplicate `client_id` is answered with `200` and the current log, so
      // a replayed op resolves like a fresh one and is removed here.
      await outbox.remove(op.id);
    } finally {
      // The undo guard must see "in flight" until the row is really gone.
      sending.delete(op.gameId);
    }
    // Publish only now: while the op was still queued, the screen's optimistic
    // replay would add this answer to a queue that still contains it.
    transport.landed?.(op, result);
    broadcast({ type: "changed", gameId: op.gameId });
    return { kind: "sent" };
  }

  async function drain(gameId: number): Promise<void> {
    if (disposed) {
      return;
    }
    // Only this game's pending timer is moot; another game may still be
    // backing off.
    clearRetryTimer(gameId);
    let stopped: { reason: "offline" | "server"; retryAfterMs?: number } | null =
      null;
    while (!disposed && pausedFor(gameId) === null) {
      const op = await outbox.peek(gameId);
      if (op === undefined) {
        break;
      }
      const outcome = await attempt(op);
      if (outcome.kind === "sent") {
        retries.delete(gameId);
      } else if (outcome.kind === "stopped") {
        stopped = {
          reason: outcome.reason,
          retryAfterMs: outcome.retryAfterMs,
        };
        break;
      } else if (outcome.kind === "paused") {
        break;
      }
      await emit();
    }
    if (stopped !== null) {
      scheduleRetry(gameId, stopped.retryAfterMs);
    }
  }

  async function flush(gameId: number): Promise<void> {
    knownGames.add(gameId);
    if (disposed) {
      return;
    }
    if (pausedFor(gameId) !== null) {
      // Report the blocked queue instead of silently doing nothing, so a badge
      // that was mounted after the pause still shows the right count.
      await emit();
      return;
    }
    const running = inFlight.get(gameId);
    if (running !== undefined) {
      return running;
    }
    const run = (async () => {
      activeFlushes += 1;
      await emit();
      try {
        await withLock(gameId, () => drain(gameId));
      } catch {
        // IndexedDB is gone or the drain threw; the rows stay queued and the
        // next `online`/`flush` picks them up.
      } finally {
        activeFlushes -= 1;
        inFlight.delete(gameId);
        await emit();
      }
    })();
    inFlight.set(gameId, run);
    await run;
  }

  async function flushAll(): Promise<void> {
    // Read the store first: a reloaded tab (or another tab's enqueue) has
    // games the engine never flushed, and the boot flush must not race the
    // constructor's own `gameIds()` read. A failed read still drains what the
    // engine already knows.
    try {
      for (const gameId of await outbox.gameIds()) {
        knownGames.add(gameId);
      }
    } catch {
      // IndexedDB unavailable: fall back to the games this engine saw.
    }
    await Promise.all([...knownGames].map((gameId) => flush(gameId)));
  }

  function onOnline(): void {
    if (disposed) {
      return;
    }
    retryNow();
  }

  function onOffline(): void {
    if (disposed) {
      return;
    }
    // Never downgrade an auth/device pause: that explanation is still true.
    if (paused === null || paused === "offline") {
      setPaused("offline");
    }
  }

  function onVisible(): void {
    if (disposed || globalThis.document?.visibilityState !== "visible") {
      return;
    }
    retryNow();
  }

  /**
   * The network may be back (an `online` event, or a throttled background tab
   * being shown): drop the engine's own offline pause, forget the backoff and
   * try every game now.
   */
  function retryNow(): void {
    if (paused === "offline" && !manualPause) {
      setPaused(null);
    }
    clearRetries();
    void flushAll();
  }

  function onMessage(data: unknown): void {
    if (disposed || typeof data !== "object" || data === null) {
      return;
    }
    const message = data as Partial<SyncMessage>;
    if (message.type === "changed" && typeof message.gameId === "number") {
      knownGames.add(message.gameId);
      void emit();
      return;
    }
    if (message.type === "paused" && isPauseReason(message.reason)) {
      if (
        message.reason === "device" &&
        typeof message.gameId === "number"
      ) {
        // A device lock is one game's answer, never the other tab's whole app.
        if (message.manual === true) {
          manualPause = true;
        }
        devicePauses.set(message.gameId, "device");
        void emit();
        return;
      }
      // A pause the user asked for belongs to the whole app, not one tab: keep
      // it manual here too, or this tab's visibility retry would lift it and
      // broadcast `resumed` back.
      if (message.manual === true) {
        manualPause = true;
      }
      setPaused(message.reason, false);
      return;
    }
    if (message.type === "resumed") {
      // Another tab's app resumed (re-login, staff unlock): the queue is shared,
      // so the local pause --- including a manual one --- goes with it.
      manualPause = false;
      if (typeof message.gameId === "number") {
        if (devicePauses.delete(message.gameId)) {
          void emit();
        }
        return;
      }
      devicePauses.clear();
      setPaused(null, false);
    }
  }

  if (channel !== null) {
    channel.onmessage = (event: MessageEvent) => {
      onMessage(event.data);
    };
  }
  const listens = typeof globalThis.addEventListener === "function";
  if (listens) {
    globalThis.addEventListener("online", onOnline);
    globalThis.addEventListener("offline", onOffline);
  }
  const document_ = globalThis.document;
  const watchesVisibility =
    typeof document_?.addEventListener === "function";
  if (watchesVisibility) {
    document_.addEventListener("visibilitychange", onVisible);
  }

  // A reload has no memory of the games it drained, but IndexedDB does: without
  // this, `state().pending` would read 0 until the app flushed a game. Failure
  // is fine — the first `flush` registers the game anyway.
  void outbox
    .gameIds()
    .then((gameIds) => {
      if (disposed || gameIds.length === 0) {
        return;
      }
      for (const gameId of gameIds) {
        knownGames.add(gameId);
      }
      return emit();
    })
    .catch(() => undefined);

  return {
    flush,

    flushAll,

    async counts(gameId: number): Promise<SyncCounts> {
      const [waiting, rejected, blocked] = await Promise.all([
        outbox.pending(gameId),
        outbox.failed(gameId),
        outbox.refused(gameId),
      ]);
      return {
        pending: waiting.length,
        failed: rejected.length,
        refused: blocked.length,
      };
    },

    refresh(): void {
      void emit();
    },

    state(): SyncState {
      return { ...last, syncing: isSyncing(), paused };
    },

    stateFor(gameId: number): SyncState {
      return { ...last, syncing: isSyncing(), paused: pausedFor(gameId) };
    },

    pausedFor,

    sendingOp(gameId: number): string | null {
      return sending.get(gameId) ?? null;
    },

    pause(reason: PauseReason = "offline", gameId?: number): void {
      manualPause = true;
      clearRetries();
      if (reason === "device" && gameId !== undefined) {
        devicePauses.set(gameId, "device");
        broadcast({ type: "paused", reason, gameId, manual: true });
        void emit();
        return;
      }
      // An unscoped device pause means the whole device is read-only; the
      // app-wide pause is the safe answer when no game names the conflict.
      setPaused(reason);
    },

    async resume(gameId?: number): Promise<void> {
      manualPause = false;
      clearRetries();
      if (gameId === undefined) {
        devicePauses.clear();
        setPaused(null);
        await flushAll();
        return;
      }
      if (devicePauses.delete(gameId)) {
        broadcast({ type: "resumed", gameId });
      }
      // A re-login or a staff unlock lifts the app-wide pause for every game;
      // each game still checks its own device pause before draining.
      setPaused(null);
      await flush(gameId);
    },

    dispose(): void {
      disposed = true;
      clearRetries();
      if (listens) {
        globalThis.removeEventListener("online", onOnline);
        globalThis.removeEventListener("offline", onOffline);
      }
      if (watchesVisibility) {
        document_.removeEventListener("visibilitychange", onVisible);
      }
      if (channel !== null) {
        channel.onmessage = null;
        try {
          channel.close();
        } catch {
          // Already closed.
        }
      }
    },
  };
}
