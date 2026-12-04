// N4 FE5 characterization: pins the sync engine's hard spots before
// `sync.ts` is split into `offline/sync/` (queue, transport, retry/backoff,
// conflict): the outbox order across a retry, the idempotent resubmission of
// the very same op, `status === 0` as "not delivered, retry", the device-lock
// answer and the device id the transport turns into the lock header, the
// `429` backoff and an offline -> online flush.
import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client";
import { createOutbox, type Outbox } from "./outbox";
import {
  DEVICE_LOCK_DETAIL,
  classify,
  createSync,
  type Sync,
  type Transport,
} from "./sync";
import type { PendingOp as Op } from "./types";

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

const offline = (): ApiError =>
  new ApiError(0, null, "Keine Verbindung zum Server.");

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

/** What the transport saw, without the attempt counter the outbox bumps. */
function seen(send: ReturnType<typeof vi.fn<Transport["send"]>>) {
  return send.mock.calls.map(([sent]) => ({
    id: sent.id,
    gameId: sent.gameId,
    kind: sent.kind,
    payload: sent.payload,
    deviceId: sent.deviceId,
  }));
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
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("sync engine hard spots (N4 FE5 characterization)", () => {
  it("resends the identical op, in outbox order, after status 0", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    let failing = true;
    const send = vi.fn<Transport["send"]>(async (sent: Op) => {
      if (sent.id === "b" && failing) {
        failing = false;
        // A TypeError from fetch carries no status at all: also "status 0".
        throw new TypeError("Failed to fetch");
      }
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a", createdAt: 100 }));
    await outbox.enqueue(op({ id: "b", createdAt: 200, payload: { n: 2 } }));
    await outbox.enqueue(op({ id: "c", createdAt: 300 }));

    await sync.flush(1);
    expect(sync.state()).toMatchObject({ pending: 2, failed: 0, paused: "offline" });
    expect(sync.sendingOp(1)).toBeNull();
    // Queued while the engine backs off: it goes behind the stopped op.
    await outbox.enqueue(op({ id: "d", createdAt: 400 }));

    await vi.advanceTimersByTimeAsync(1_000);
    await settle();

    const calls = seen(send);
    expect(calls.map((call) => call.id)).toEqual(["a", "b", "b", "c", "d"]);
    // The replay is the same op: same id (the server's client_id), payload
    // and device, so the server applies it at most once.
    expect(calls[2]).toEqual(calls[1]);
    expect(calls[1]).toEqual({
      id: "b",
      gameId: 1,
      kind: "event",
      payload: { n: 2 },
      deviceId: "device-a",
    });
    expect(await outbox.pending(1)).toEqual([]);
    expect(sync.state()).toMatchObject({ pending: 0, failed: 0, paused: null });
  });

  it("classifies every status-less failure as not delivered", () => {
    for (const error of [
      offline(),
      new TypeError("Failed to fetch"),
      new DOMException("aborted", "AbortError"),
      { status: "500" },
      { status: Number.NaN },
      null,
      "kaputt",
    ]) {
      expect(classify(error)).toEqual({ kind: "transient", reason: "offline" });
    }
  });

  it("pauses one game on the device lock and resends its op unchanged on resume", async () => {
    let locked = true;
    const send = vi.fn<Transport["send"]>(async (sent: Op) => {
      if (sent.gameId === 1 && locked) {
        throw new ApiError(
          409,
          { detail: DEVICE_LOCK_DETAIL, device_id: "device-b" },
          DEVICE_LOCK_DETAIL,
        );
      }
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "g1", gameId: 1, deviceId: "device-a" }));
    await outbox.enqueue(op({ id: "g2", gameId: 2, deviceId: null }));

    await sync.flush(1);
    await sync.flush(2);

    expect(sync.pausedFor(1)).toBe("device");
    expect(sync.pausedFor(2)).toBeNull();
    expect((await outbox.pending(1)).map((entry) => entry.id)).toEqual(["g1"]);
    expect(await outbox.failed(1)).toEqual([]);
    expect(await outbox.pending(2)).toEqual([]);

    locked = false;
    await sync.resume(1);

    // The device id the op was queued with reaches the transport untouched:
    // the transport sends it as the lock header, so a replay after a take
    // over still names the device that recorded it.
    expect(seen(send).map((call) => [call.id, call.deviceId])).toEqual([
      ["g1", "device-a"],
      ["g2", null],
      ["g1", "device-a"],
    ]);
    expect(await outbox.pending(1)).toEqual([]);
    expect(sync.pausedFor(1)).toBeNull();
  });

  it("treats 423 and a 409 without the lock as a rejection, not a pause", () => {
    expect(classify(new ApiError(423, { detail: "Gesperrt." }, "Gesperrt."))).toEqual({
      kind: "rejected",
      reason: "Gesperrt.",
    });
    expect(classify(new ApiError(409, { detail: "Konflikt." }, "Konflikt."))).toEqual({
      kind: "rejected",
      reason: "Konflikt.",
    });
    expect(
      classify(new ApiError(409, { device_id: "device-b" }, undefined)),
    ).toEqual({ kind: "device" });
  });

  it("reads a 429's hint from retryAfterMs, retryAfter or the header only", () => {
    const busy = (extra: Record<string, unknown>) =>
      classify(Object.assign(new ApiError(429, null, "Zu viele Anfragen."), extra));
    expect(busy({})).toEqual({
      kind: "transient",
      reason: "server",
      retryAfterMs: undefined,
    });
    expect(busy({ retryAfter: 5 })).toMatchObject({ retryAfterMs: 5_000 });
    expect(busy({ retryAfterMs: 1_500 })).toMatchObject({ retryAfterMs: 1_500 });
    expect(busy({ headers: { "retry-after": "2" } })).toMatchObject({
      retryAfterMs: 2_000,
    });
    // ls-client's `retryAfterSeconds` is not one of them: the scorecard's
    // ApiError drops it, and the engine falls back to its own backoff.
    expect(busy({ retryAfterSeconds: 7 })).toMatchObject({
      retryAfterMs: undefined,
    });
  });

  it("backs a 429 off by its hint, and by the exponential step without one", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const hints = [{ retryAfter: 3 }, {}];
    const send = vi.fn<Transport["send"]>(async () => {
      const hint = hints.shift();
      if (hint !== undefined) {
        throw Object.assign(new ApiError(429, null, "Zu viele Anfragen."), hint);
      }
    });
    const sync = start({ send });
    await outbox.enqueue(op({ id: "a" }));

    await sync.flush(1);
    expect(sync.state().paused).toBeNull();
    await vi.advanceTimersByTimeAsync(2_999);
    await settle();
    expect(send).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    await settle();
    expect(send).toHaveBeenCalledTimes(2);
    // The second 429 has no hint: the backoff is on its second step (2 s).
    await vi.advanceTimersByTimeAsync(1_999);
    await settle();
    expect(send).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(1);
    await settle();
    expect(send).toHaveBeenCalledTimes(3);
    expect(await outbox.pending(1)).toEqual([]);
  });

  it("holds the queue offline and flushes every game in order when back online", async () => {
    const send = vi.fn<Transport["send"]>(async () => undefined);
    const sync = start({ send });
    globalThis.dispatchEvent(new Event("offline"));
    expect(sync.state().paused).toBe("offline");

    await outbox.enqueue(op({ id: "a1", gameId: 1, createdAt: 100 }));
    await outbox.enqueue(op({ id: "b1", gameId: 2, createdAt: 150 }));
    await outbox.enqueue(op({ id: "a2", gameId: 1, createdAt: 200 }));
    await sync.flush(1);
    await sync.flush(2);
    expect(send).not.toHaveBeenCalled();
    expect(sync.state()).toMatchObject({ pending: 3, paused: "offline" });

    globalThis.dispatchEvent(new Event("online"));
    await settle();

    const ids = seen(send).map((call) => call.id);
    expect([...ids].sort()).toEqual(["a1", "a2", "b1"]);
    expect(ids.filter((id) => id.startsWith("a"))).toEqual(["a1", "a2"]);
    expect(await outbox.pending(1)).toEqual([]);
    expect(await outbox.pending(2)).toEqual([]);
    expect(sync.state()).toMatchObject({ pending: 0, paused: null });
  });
});
