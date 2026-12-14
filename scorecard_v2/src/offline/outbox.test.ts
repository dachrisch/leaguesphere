// Installs the IndexedDB globals idb and the tests rely on (`IDBRequest`,
// `IDBKeyRange`, …). jsdom ships none of them.
import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { openDB } from "idb";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  DB_NAME,
  DB_VERSION,
  OPS_STORE,
  upgradeOutbox,
  type OutboxSchema,
} from "./db";
import { createOutbox, DuplicateOpError } from "./outbox";
import type { PendingOp } from "./types";

function op(overrides: Partial<PendingOp> = {}): PendingOp {
  return {
    id: "op-1",
    gameId: 1,
    kind: "event",
    payload: { name: "Touchdown", player: { jersey: 7 } },
    createdAt: 1_000,
    attempts: 0,
    deviceId: "device-a",
    ...overrides,
  };
}

let outbox = createOutbox();

beforeEach(() => {
  // A fresh factory per test: same database name, empty data, and no handles
  // left over from the previous test.
  vi.stubGlobal("indexedDB", new IDBFactory());
  outbox = createOutbox();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("enqueue and pending", () => {
  it("keeps one game's ops in insertion order", async () => {
    // `createdAt` says the opposite; the queue order is what the official
    // tapped, so `seq` wins.
    await outbox.enqueue(op({ id: "c", createdAt: 300 }));
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200 }));

    const pending = await outbox.pending(1);

    expect(pending.map((entry) => entry.id)).toEqual(["c", "a", "b"]);
  });

  it("breaks a createdAt tie by insertion order, not by id", async () => {
    await outbox.enqueue(op({ id: "b", createdAt: 100 }));
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "b",
      "a",
    ]);
  });

  it("keeps insertion order for two ops queued in the same millisecond", async () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(1_700_000_000_123);
    await outbox.enqueue(op({ id: "second-tap", createdAt: Date.now() }));
    await outbox.enqueue(op({ id: "first-tap", createdAt: Date.now() }));
    now.mockRestore();

    const pending = await outbox.pending(1);

    expect(pending.map((entry) => entry.id)).toEqual(["second-tap", "first-tap"]);
    expect(pending.map((entry) => entry.createdAt)).toEqual([
      1_700_000_000_123, 1_700_000_000_123,
    ]);
    expect(pending.map((entry) => entry.seq)).toEqual([1, 2]);
  });

  it("stamps a monotonic seq per game, starting at 1", async () => {
    await outbox.enqueue(op({ id: "g1-a", gameId: 1 }));
    await outbox.enqueue(op({ id: "g2-a", gameId: 2 }));
    await outbox.enqueue(op({ id: "g1-b", gameId: 1 }));

    expect((await outbox.pending(1)).map((entry) => entry.seq)).toEqual([1, 2]);
    expect((await outbox.pending(2)).map((entry) => entry.seq)).toEqual([1]);
  });

  it("round-trips the payload and the captured device id", async () => {
    await outbox.enqueue(
      op({
        id: "op-payload",
        kind: "delete",
        payload: { sequence: 3, event: [{ name: "Strafe", input: "Holding" }] },
        deviceId: "device-b",
        attempts: 2,
      }),
    );

    const [stored] = await outbox.pending(1);

    expect(stored).toMatchObject({
      id: "op-payload",
      gameId: 1,
      kind: "delete",
      payload: { sequence: 3, event: [{ name: "Strafe", input: "Holding" }] },
      deviceId: "device-b",
      attempts: 2,
      seq: 1,
    });
  });

  it("stores a missing device id as null", async () => {
    await outbox.enqueue(op({ id: "op-no-device", deviceId: undefined }));

    const [stored] = await outbox.pending(1);

    expect(stored?.deviceId).toBeNull();
  });

  it("rejects a duplicate id instead of overwriting the queued op", async () => {
    await outbox.enqueue(op({ id: "op-1", payload: { name: "Touchdown" } }));

    await expect(
      outbox.enqueue(op({ id: "op-1", payload: { name: "Safety (+2)" } })),
    ).rejects.toBeInstanceOf(DuplicateOpError);

    const pending = await outbox.pending(1);
    expect(pending).toHaveLength(1);
    expect(pending[0]?.payload).toEqual({ name: "Touchdown" });
  });

  it("rejects a duplicate id across games too", async () => {
    await outbox.enqueue(op({ id: "op-1", gameId: 1 }));

    await expect(
      outbox.enqueue(op({ id: "op-1", gameId: 2 })),
    ).rejects.toBeInstanceOf(DuplicateOpError);

    expect(await outbox.pending(2)).toEqual([]);
  });

  it("scopes pending to one game and never interleaves two games", async () => {
    await outbox.enqueue(op({ id: "g1-a", gameId: 1, createdAt: 100 }));
    await outbox.enqueue(op({ id: "g2-a", gameId: 2, createdAt: 110 }));
    await outbox.enqueue(op({ id: "g1-b", gameId: 1, createdAt: 120 }));
    await outbox.enqueue(op({ id: "g2-b", gameId: 2, createdAt: 130 }));

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "g1-a",
      "g1-b",
    ]);
    expect((await outbox.pending(2)).map((entry) => entry.id)).toEqual([
      "g2-a",
      "g2-b",
    ]);
  });

  it("returns undefined from peek once the game is empty", async () => {
    expect(await outbox.peek(1)).toBeUndefined();

    await outbox.enqueue(op({ id: "b", createdAt: 200 }));
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));

    // Insertion order wins over `createdAt`: "b" was queued first.
    expect((await outbox.peek(1))?.id).toBe("b");
  });
});

describe("remove", () => {
  it("takes the op out of the queue and hands the next one to peek", async () => {
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200 }));

    await outbox.remove("a");

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual(["b"]);
    expect((await outbox.peek(1))?.id).toBe("b");
  });

  it("ignores an id that is already gone", async () => {
    await expect(outbox.remove("nope")).resolves.toBeUndefined();
  });
});

describe("markFailed and retry", () => {
  it("moves the op out of the FIFO but keeps it with a reason", async () => {
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));

    await outbox.markFailed("a", "Ungültiger Eintrag.");

    expect(await outbox.pending(1)).toEqual([]);
    expect(await outbox.peek(1)).toBeUndefined();
    const failed = await outbox.failed(1);
    expect(failed).toHaveLength(1);
    expect(failed[0]).toMatchObject({
      id: "a",
      failed: true,
      failedReason: "Ungültiger Eintrag.",
    });
    expect(failed[0]?.failedAt).toEqual(expect.any(Number));
  });

  it("does not block the ops behind a failed one", async () => {
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200 }));

    await outbox.markFailed("a", "HTTP 422");

    expect((await outbox.peek(1))?.id).toBe("b");
    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual(["b"]);
  });

  it("keeps the failure scoped to its game", async () => {
    await outbox.enqueue(op({ id: "g1", gameId: 1 }));
    await outbox.enqueue(op({ id: "g2", gameId: 2 }));

    await outbox.markFailed("g1", "HTTP 400");

    expect(await outbox.failed(1)).toHaveLength(1);
    expect(await outbox.failed(2)).toEqual([]);
    expect((await outbox.pending(2)).map((entry) => entry.id)).toEqual(["g2"]);
  });

  it("puts a retried op back at its original FIFO position", async () => {
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200 }));
    await outbox.markFailed("a", "HTTP 422");

    await outbox.retry("a");

    expect(await outbox.failed(1)).toEqual([]);
    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "a",
      "b",
    ]);
  });

  it("counts one attempt per failure in the same write", async () => {
    await outbox.enqueue(op({ id: "a", attempts: 0 }));

    await outbox.markFailed("a", "HTTP 500");
    await outbox.markFailed("a", "HTTP 500");

    expect((await outbox.failed(1))[0]?.attempts).toBe(2);
    expect((await outbox.get("a"))?.attempts).toBe(2);
  });

  it("keeps the attempts an enqueuer stamped until a failure increments them", async () => {
    await outbox.enqueue(op({ id: "a", attempts: 3 }));

    expect((await outbox.peek(1))?.attempts).toBe(3);

    await outbox.markFailed("a", "HTTP 422");

    expect((await outbox.failed(1))[0]?.attempts).toBe(4);
  });

  it("ignores a failure or retry for an id that is gone", async () => {
    await expect(outbox.markFailed("nope", "HTTP 400")).resolves.toBeUndefined();
    await expect(outbox.retry("nope")).resolves.toBeUndefined();
  });
});

describe("get and gameIds", () => {
  it("returns a stored row by id, failed or pending", async () => {
    await outbox.enqueue(op({ id: "a" }));
    expect(await outbox.get("a")).toMatchObject({ id: "a", failed: false });

    await outbox.markFailed("a", "HTTP 422");
    expect(await outbox.get("a")).toMatchObject({ id: "a", failed: true });

    expect(await outbox.get("nope")).toBeUndefined();
  });

  it("lists every game with a row, pending or failed, once", async () => {
    await outbox.enqueue(op({ id: "g1-a", gameId: 1 }));
    await outbox.enqueue(op({ id: "g1-b", gameId: 1 }));
    await outbox.enqueue(op({ id: "g2-a", gameId: 2 }));
    await outbox.markFailed("g1-a", "HTTP 422");

    expect((await outbox.gameIds()).sort()).toEqual([1, 2]);
    expect((await createOutbox().gameIds()).sort()).toEqual([1, 2]);
  });

  it("reports no games for an empty queue", async () => {
    expect(await outbox.gameIds()).toEqual([]);
  });
});

describe("clear", () => {
  it("drops pending and failed ops of one game and leaves the other alone", async () => {
    await outbox.enqueue(op({ id: "g1-a", gameId: 1, createdAt: 100 }));
    await outbox.enqueue(op({ id: "g1-b", gameId: 1, createdAt: 200 }));
    await outbox.enqueue(op({ id: "g2-a", gameId: 2 }));
    await outbox.markFailed("g1-a", "HTTP 422");

    await outbox.clear(1);

    expect(await outbox.pending(1)).toEqual([]);
    expect(await outbox.failed(1)).toEqual([]);
    expect((await outbox.pending(2)).map((entry) => entry.id)).toEqual(["g2-a"]);
  });

  it("accepts clearing a game that has no ops", async () => {
    await expect(outbox.clear(99)).resolves.toBeUndefined();
  });

  it("clears every game on logout", async () => {
    await outbox.enqueue(op({ id: "g1-a", gameId: 1 }));
    await outbox.enqueue(op({ id: "g2-a", gameId: 2 }));
    await outbox.markFailed("g2-a", "HTTP 400");

    await outbox.clearAll();

    await expect(outbox.gameIds()).resolves.toEqual([]);
    expect(await outbox.pending(1)).toEqual([]);
    expect(await outbox.failed(2)).toEqual([]);
  });
});

describe("legacy and broken rows", () => {
  /** Writes a row the way an older app version (or a by-hand repair) left it. */
  async function writeRaw(record: Record<string, unknown>): Promise<void> {
    const db = await openDB<OutboxSchema>(DB_NAME, DB_VERSION, {
      upgrade: upgradeOutbox,
    });
    await db.put(OPS_STORE, record as never);
    db.close();
  }

  function legacy(overrides: Record<string, unknown> = {}) {
    return {
      id: "legacy",
      gameId: 1,
      kind: "event",
      payload: {},
      createdAt: 100,
      failed: false,
      failedReason: null,
      failedAt: null,
      ...overrides,
    };
  }

  it("orders rows without a seq by createdAt, oldest first", async () => {
    await writeRaw(legacy({ id: "late", createdAt: 300 }));
    await writeRaw(legacy({ id: "early", createdAt: 100 }));

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "early",
      "late",
    ]);
  });

  it("puts a seq-less row before a stamped one and breaks a tie by id", async () => {
    // One row with a seq, one without: the stamp does not decide, createdAt does.
    await writeRaw(legacy({ id: "b", seq: 9, createdAt: 100 }));
    await writeRaw(legacy({ id: "a", createdAt: 100 }));

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "a",
      "b",
    ]);
  });

  it("ignores a row whose game id is not a number", async () => {
    await writeRaw(legacy({ id: "broken", gameId: "eins" }));
    await writeRaw(legacy({ id: "fine", gameId: 2 }));

    expect(await outbox.gameIds()).toEqual([2]);
  });

  it("counts a failure of a row that never carried an attempt count", async () => {
    await writeRaw(legacy({ id: "legacy" }));

    await outbox.markFailed("legacy", "HTTP 422");

    expect((await outbox.failed(1))[0]?.attempts).toBe(1);
  });
});

describe("the injected factory", () => {
  it("rethrows a non-ConstraintError from the write unchanged", async () => {
    const failure = new Error("Platte voll");
    const broken = createOutbox(async () => {
      throw failure;
    });

    await expect(broken.enqueue(op({ id: "a" }))).rejects.toBe(failure);
  });

  it("rethrows an error that is not an object", async () => {
    const broken = createOutbox(async () => {
      throw "kaputt";
    });

    await expect(broken.enqueue(op({ id: "a" }))).rejects.toBe("kaputt");
  });

  it("rethrows a write failure inside the transaction unchanged", async () => {
    // The store rejects with something that is not an object: `errorName` has
    // no name to match, so the original value travels on.
    const broken = createOutbox(async () => {
      const tx = {
        store: {
          index: () => ({ getAll: async () => [] }),
          add: () => {
            throw "kaputt";
          },
        },
        done: Promise.resolve(),
      };
      return { transaction: () => tx } as never;
    });

    await expect(broken.enqueue(op({ id: "a" }))).rejects.toBe("kaputt");
  });

  it("rethrows an object error with a name that is not a string", async () => {
    const failure = { name: 42, message: "kaputt" };
    const broken = createOutbox(async () => {
      const tx = {
        store: {
          index: () => ({ getAll: async () => [] }),
          add: () => {
            throw failure;
          },
        },
        done: Promise.resolve(),
      };
      return { transaction: () => tx } as never;
    });

    await expect(broken.enqueue(op({ id: "a" }))).rejects.toBe(failure);
  });

  it("retries a failed open instead of caching the failure", async () => {
    const failure = new Error("kein Zugriff");
    let attempts = 0;
    const flaky = createOutbox(() => {
      attempts += 1;
      if (attempts === 1) {
        return Promise.reject(failure);
      }
      return openDB<OutboxSchema>(DB_NAME, DB_VERSION, {
        upgrade: upgradeOutbox,
      });
    });

    await expect(flaky.pending(1)).rejects.toBe(failure);

    await expect(flaky.pending(1)).resolves.toEqual([]);
    expect(attempts).toBe(2);
  });
});

describe("a refused op (R64)", () => {
  it("leaves the FIFO, keeps its reason and is listed apart from failures", async () => {
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200 }));

    await outbox.markRefused("a", "Keine Berechtigung.", {
      action: "game.score",
      scope: "team:7",
    });

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual(["b"]);
    expect(await outbox.failed(1)).toEqual([]);
    const [refused] = await outbox.refused(1);
    expect(refused).toMatchObject({
      id: "a",
      refused: true,
      refusedReason: "Keine Berechtigung.",
      refusedAction: "game.score",
      refusedScope: "team:7",
    });
    expect(refused.failed).toBe(false);
    expect(refused.refusedAt).toEqual(expect.any(Number));
  });

  it("is never put back into the FIFO by a retry", async () => {
    await outbox.enqueue(op({ id: "a" }));
    await outbox.markRefused("a", "Keine Berechtigung.");

    await outbox.retry("a");

    expect(await outbox.pending(1)).toEqual([]);
    const [refused] = await outbox.refused(1);
    expect(refused.id).toBe("a");
    // a refusal without the named right keeps no link
    expect(refused.refusedAction ?? null).toBeNull();
  });

  it("stays retryable for a payload the server rejected", async () => {
    await outbox.enqueue(op({ id: "a" }));
    await outbox.markFailed("a", "HTTP 422");

    await outbox.retry("a");

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual(["a"]);
    expect(await outbox.refused(1)).toEqual([]);
  });

  it("ignores a retry for a row that is gone", async () => {
    await expect(outbox.retry("ghost")).resolves.toBeUndefined();
    expect(await outbox.pending(1)).toEqual([]);
  });

  it("lists the refusals of every game, for the export", async () => {
    await outbox.enqueue(op({ id: "a2", gameId: 2, createdAt: 10 }));
    await outbox.enqueue(op({ id: "a1", gameId: 1, createdAt: 20 }));
    await outbox.enqueue(op({ id: "a1b", gameId: 1, createdAt: 25 }));
    await outbox.enqueue(op({ id: "ok", gameId: 1, createdAt: 30 }));
    await outbox.markRefused("a2", "Rechte geändert.");
    await outbox.markRefused("a1b", "Rechte geändert.");
    await outbox.markRefused("a1", "Rechte geändert.");

    // Game first, then the tap order inside it.
    expect((await outbox.refusedAll()).map((entry) => entry.id)).toEqual([
      "a1",
      "a1b",
      "a2",
    ]);
  });

  it("keeps a refused row across a reload", async () => {
    await outbox.enqueue(op({ id: "a" }));
    await outbox.markRefused("a", "Rechte geändert.");

    expect(
      (await createOutbox().refused(1)).map((entry) => entry.id),
    ).toEqual(["a"]);
  });
});

describe("shared storage", () => {
  it("shows a second connection the ops the first one enqueued", async () => {
    const otherTab = createOutbox();

    await outbox.enqueue(op({ id: "from-tab-a", createdAt: 100 }));

    expect((await otherTab.pending(1)).map((entry) => entry.id)).toEqual([
      "from-tab-a",
    ]);

    await otherTab.enqueue(op({ id: "from-tab-b", createdAt: 200 }));
    await outbox.markFailed("from-tab-a", "HTTP 400");

    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual([
      "from-tab-b",
    ]);
    expect((await outbox.failed(1)).map((entry) => entry.id)).toEqual([
      "from-tab-a",
    ]);
  });

  it("keeps the queue across a reload (a new connection, same database)", async () => {
    await outbox.enqueue(op({ id: "survivor" }));

    expect(
      (await createOutbox().pending(1)).map((entry) => entry.id),
    ).toEqual(["survivor"]);
  });

  it("uses an injected database factory instead of the shared database", async () => {
    const injected = createOutbox(() =>
      openDB<OutboxSchema>("scorecard-v2-injected", DB_VERSION, {
        upgrade: upgradeOutbox,
      }),
    );

    await injected.enqueue(op({ id: "only-injected" }));

    expect((await injected.pending(1)).map((entry) => entry.id)).toEqual([
      "only-injected",
    ]);
    expect(await outbox.pending(1)).toEqual([]);
  });
});
