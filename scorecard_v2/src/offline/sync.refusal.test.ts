// Installs the IndexedDB globals idb and the tests rely on (`IDBRequest`,
// `IDBKeyRange`, …). jsdom ships none of them.
import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client";
import { createOutbox, type Outbox } from "./outbox";
import {
  refusalExport,
  refusalNotice,
  refusedGameLabel,
  refusalWhy,
} from "./refusal";
import { createSync, type Sync, type Transport } from "./sync";
import type { PendingOp as Op, StoredOp } from "./types";
import type { Game } from "../api/types";

function op(overrides: Partial<Op> = {}): Op {
  return {
    id: "op-1",
    gameId: 1,
    kind: "event",
    payload: { name: "Touchdown", half: 1 },
    createdAt: 1_000,
    attempts: 0,
    deviceId: "device-a",
    ...overrides,
  };
}

/** The kernel's 403 after a role change (R1-1's shared detail, R64). */
function refusal(): ApiError {
  const detail = "You are not allowed to do this.";
  return new ApiError(403, { detail, action: "game.score", scope: "league:1" }, detail);
}

// Captured before any test installs fake timers: the helpers below need to let
// the real event loop (and therefore fake-indexeddb) make progress.
const realSetTimeout = globalThis.setTimeout;

async function settle(turns = 20): Promise<void> {
  for (let turn = 0; turn < turns; turn += 1) {
    await new Promise<void>((resolve) => {
      realSetTimeout(resolve, 0);
    });
  }
}

let outbox: Outbox;
let syncs: Sync[];

function start(transport: Transport): Sync {
  const sync = createSync(outbox, transport, () => undefined);
  syncs.push(sync);
  return sync;
}

function seen(send: ReturnType<typeof vi.fn>): Op[] {
  return send.mock.calls.map(([sent]) => sent as Op);
}

beforeEach(() => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  outbox = createOutbox();
  syncs = [];
});

afterEach(() => {
  for (const sync of syncs) {
    sync.dispose();
  }
  vi.unstubAllGlobals();
});

describe("a refused offline op (R64)", () => {
  it("is marked terminal, not failed, and the queue keeps draining", async () => {
    const send = vi.fn<Transport["send"]>(async (sent: Op) => {
      if (sent.id === "undo") {
        throw refusal();
      }
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "undo", kind: "delete", payload: { team_log_id: 9 } }));
    await outbox.enqueue(op({ id: "next", createdAt: 200 }));

    await sync.flush(1);

    // The op behind the refusal is still sent: a refusal is not a pause.
    expect(seen(send).map((sent) => sent.id)).toEqual(["undo", "next"]);
    expect(await outbox.pending(1)).toEqual([]);
    expect(await outbox.failed(1)).toEqual([]);
    expect((await outbox.refused(1)).map((entry) => entry.id)).toEqual(["undo"]);
    expect(sync.state()).toMatchObject({
      pending: 0,
      failed: 0,
      refused: 1,
      paused: null,
    });
  });

  it("is never replayed, however often the device retries", async () => {
    const send = vi.fn<Transport["send"]>(async (sent: Op) => {
      if (sent.id === "a") {
        throw refusal();
      }
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a" }));

    await sync.flush(1);
    expect(seen(send).map((sent) => sent.id)).toEqual(["a"]);

    // Every path that would send again: the manual retry, a flush of the
    // game, the boot flush, a resume and the browser coming back online.
    await outbox.retry("a");
    await sync.flush(1);
    await sync.flushAll();
    await sync.resume();
    globalThis.dispatchEvent(new Event("online"));
    await settle();

    expect(seen(send).map((sent) => sent.id)).toEqual(["a"]);
    const kept = await outbox.get("a");
    expect(kept).toMatchObject({ refused: true });
    expect((await outbox.refused(1)).map((entry) => entry.id)).toEqual(["a"]);
  });

  it("counts pending, failed and refused per game", async () => {
    const sync = start({ send: async () => undefined });
    await outbox.enqueue(op({ id: "a", gameId: 1, createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", gameId: 1, createdAt: 200 }));
    await outbox.enqueue(op({ id: "c", gameId: 1, createdAt: 300 }));
    await outbox.enqueue(op({ id: "d", gameId: 2 }));
    await outbox.markFailed("b", "HTTP 422");
    await outbox.markRefused("c", "Rechte geändert.");

    await expect(sync.counts(1)).resolves.toEqual({
      pending: 1,
      failed: 1,
      refused: 1,
    });
    await expect(sync.counts(2)).resolves.toEqual({
      pending: 1,
      failed: 0,
      refused: 0,
    });
  });

  it("counts the refusal for the game and for the whole engine", async () => {
    const send = vi.fn<Transport["send"]>(async () => {
      throw refusal();
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a" }));
    await outbox.enqueue(op({ id: "b", gameId: 2 }));

    await sync.flushAll();

    await expect(sync.counts(1)).resolves.toEqual({
      pending: 0,
      failed: 0,
      refused: 1,
    });
    expect(sync.state()).toMatchObject({ refused: 2, paused: null });
  });

  it("keeps an unmarked 403 retryable, unlike the kernel's refusal", async () => {
    // The legacy per-row rule answers 403 with a detail but no `{action,
    // scope}`: with every area off that is all a device meets, and its screen
    // must stay as it is (ablehnt + retry).
    const reason = "You do not have permission to delete this game log entry.";
    const send = vi.fn<Transport["send"]>(async () => {
      throw new ApiError(403, { detail: reason }, reason);
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a", kind: "delete", payload: { team_log_id: 9 } }));

    await sync.flush(1);

    expect((await outbox.failed(1)).map((entry) => entry.id)).toEqual(["a"]);
    expect(await outbox.refused(1)).toEqual([]);

    send.mockResolvedValue(undefined);
    await outbox.retry("a");
    await sync.flush(1);
    expect(seen(send).map((sent) => sent.id)).toEqual(["a", "a"]);
  });

  it("keeps a payload rejection retryable, unlike the refusal", async () => {
    const send = vi.fn<Transport["send"]>(async () => {
      throw new ApiError(422, { event: ["Unbekanntes Ereignis."] }, "Unbekanntes Ereignis.");
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a" }));

    await sync.flush(1);

    expect((await outbox.failed(1)).map((entry) => entry.id)).toEqual(["a"]);
    expect(await outbox.refused(1)).toEqual([]);
    send.mockResolvedValue(undefined);
    await outbox.retry("a");
    await sync.flush(1);
    expect(seen(send).map((sent) => sent.id)).toEqual(["a", "a"]);
  });
});

describe("the refusal notice (R64)", () => {
  const games: Pick<Game, "id" | "home" | "away">[] = [
    { id: 1, home: "Ravens", away: "Wolves" },
    { id: 2, home: null, away: "Bears" },
  ];

  function stored(overrides: Partial<StoredOp> = {}): StoredOp {
    return {
      ...op(overrides),
      seq: 1,
      failed: false,
      failedReason: null,
      failedAt: null,
      refused: true,
      refusedReason: "Rechte geändert.",
      refusedAt: 1_700_000_000_000,
      ...overrides,
    } as StoredOp;
  }

  it("names the count in singular and plural", () => {
    expect(refusalNotice(1)).toBe("1 Eintrag verweigert");
    expect(refusalNotice(3)).toBe("3 Einträge verweigert");
    expect(refusalWhy()).toContain("nicht erneut gesendet");
  });

  it("names the game a refused op belongs to", () => {
    expect(refusedGameLabel(stored(), games)).toBe("Ravens – Wolves");
    expect(refusedGameLabel(stored({ gameId: 2 }), games)).toBe("– – Bears");
    // A game from another day is not in this gameday's list.
    expect(refusedGameLabel(stored({ gameId: 9 }), games)).toBe("Spiel #9");
  });

  it("exports the game, league, payload and reason, and no league it cannot prove", () => {
    const text = refusalExport(
      [stored(), stored({ id: "b", gameId: 9 })],
      { games, league: "Landesliga" },
    );
    const rows = JSON.parse(text) as Record<string, unknown>[];

    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({
      gameId: 1,
      game: "Ravens – Wolves",
      league: "Landesliga",
      kind: "event",
      reason: "Rechte geändert.",
      refusedAt: 1_700_000_000_000,
      deviceId: "device-a",
    });
    expect(rows[0].payload).toEqual({ name: "Touchdown", half: 1 });
    // A foreign game's league is unknown here: never claim the wrong tenant.
    expect(rows[1]).toMatchObject({ gameId: 9, game: "Spiel #9", league: null });
  });

  it("exports a known game without a league, and a row without a reason", () => {
    const rows = JSON.parse(
      refusalExport(
        [
          stored({
            refusedReason: null,
            failedReason: null,
            refusedAt: null,
            recordedBy: undefined,
            deviceId: undefined,
          }),
        ],
        { games },
      ),
    ) as Record<string, unknown>[];

    expect(rows[0]).toMatchObject({
      game: "Ravens – Wolves",
      league: null,
      reason: null,
      refusedAt: null,
      recordedBy: null,
      deviceId: null,
    });
  });

  it("falls back to a failure reason on a row a refusal replaced", () => {
    const rows = JSON.parse(
      refusalExport([stored({ refusedReason: null, failedReason: "HTTP 422" })]),
    ) as Record<string, unknown>[];
    expect(rows[0]).toMatchObject({ reason: "HTTP 422" });
  });

  it("exports without a games list or a league", () => {
    const rows = JSON.parse(
      refusalExport([stored({ gameId: 4 })], {}),
    ) as Record<string, unknown>[];
    expect(rows[0]).toMatchObject({ game: "Spiel #4", league: null });
  });
});
