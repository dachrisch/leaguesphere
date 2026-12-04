/**
 * One drainer per game: `navigator.locks` across tabs, a module-level
 * guard when the browser has none.
 */

const LOCK_PREFIX = "outbox-";

/**
 * Last-resort single-drainer guard for browsers without `navigator.locks`.
 * Module-level on purpose: two engines constructed in the same tab (a
 * remount, a test harness) still must not send one game's ops twice.
 */
const sharedInFlight = new Map<number, Promise<void>>();

export async function withLock(
  gameId: number,
  run: () => Promise<void>,
): Promise<void> {
  const locks = globalThis.navigator?.locks;
  if (locks === undefined || typeof locks.request !== "function") {
    // No lock manager: fall back to the tab-wide guard so two engines in one
    // tab still cannot send the same game twice.
    const running = sharedInFlight.get(gameId);
    if (running !== undefined) {
      return running;
    }
    const guarded = run().finally(() => {
      sharedInFlight.delete(gameId);
    });
    sharedInFlight.set(gameId, guarded);
    return guarded;
  }
  let acquired = false;
  let failure: unknown = null;
  try {
    await locks.request(
      `${LOCK_PREFIX}${gameId}`,
      { ifAvailable: true },
      async (lock) => {
        if (lock === null) {
          // Another tab owns this game's drain. It will broadcast, and this
          // flush resolves immediately (see `Sync.flush`).
          return;
        }
        acquired = true;
        await run();
      },
    );
  } catch (error) {
    failure = error;
  }
  if (failure === null) {
    return;
  }
  if (acquired) {
    // The drain itself failed; running it again would replay everything.
    return;
  }
  // The lock machinery broke, not the queue: a replay is idempotent, a stuck
  // queue is not.
  await run();
}
