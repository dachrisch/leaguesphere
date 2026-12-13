// The session is the one write path of the tracking screen; these tests pin
// the offline rules the plan calls out.
import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { ApiError, apiDelete, apiGet, apiPost } from "../api/client";
import type { GameLog, GameLogTeam } from "../api/types";
import { createOutbox, type Outbox } from "../offline/outbox";
import { resetSnapshotStore } from "../offline/snapshot";
import { setActorUsername } from "./actor";
import { createGameSession, type GameSession } from "./gameSession";
import { createRuntime, type Runtime } from "./runtime";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    apiGet: vi.fn(),
    apiPost: vi.fn(),
    apiPut: vi.fn(),
    apiDelete: vi.fn(),
  };
});

const apiGetMock = apiGet as unknown as Mock;
const apiPostMock = apiPost as unknown as Mock;
const apiDeleteMock = apiDelete as unknown as Mock;

function team(overrides: Partial<GameLogTeam> = {}): GameLogTeam {
  return {
    id: 1,
    name: "Ravens",
    score: 0,
    firsthalf: { score: 0, entries: [] },
    secondhalf: { score: 0, entries: [] },
    ...overrides,
  };
}

function serverLog(overrides: Partial<GameLog> = {}): GameLog {
  return {
    gameId: 42,
    isFirstHalf: true,
    inPossession: "Ravens",
    events: [],
    home: team(),
    away: team({ id: 2, name: "Wolves" }),
    ...overrides,
  };
}

const WRITE = {
  gameId: 42,
  team: "Ravens",
  half: 1 as const,
  event: [
    { name: "Touchdown", player: 23 },
    { name: "1-Extra-Punkt", player: 23 },
  ],
};

const TURNOVER_WRITE = {
  gameId: 42,
  team: "Ravens",
  half: 1 as const,
  event: [{ name: "Turnover" }],
};

/** One interception entry, spot and return included (meeting 47:15-49:03). */
const INTERCEPTION_WRITE = {
  gameId: 42,
  team: "Ravens",
  half: 1 as const,
  event: [
    {
      name: "Interception",
      player: 11,
      input: "bis B20 · 15 Yards Return",
      payload: { deadBall: 30, returnYards: 15 },
    },
  ],
};

function setOnline(online: boolean): void {
  vi.spyOn(globalThis.navigator, "onLine", "get").mockReturnValue(online);
}

let outbox: Outbox;
let runtime: Runtime;
let session: GameSession;

function makeSession(initialLog: GameLog = serverLog()): GameSession {
  const created = createGameSession({ gameId: 42, initialLog, runtime });
  // A mounted screen always subscribes; the session attaches its runtime
  // listeners on the first subscriber.
  created.subscribe(() => undefined);
  return created;
}

beforeEach(() => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  resetSnapshotStore();
  setActorUsername(null);
  apiGetMock.mockReset();
  apiPostMock.mockReset();
  apiDeleteMock.mockReset();
  outbox = createOutbox();
});

afterEach(() => {
  session?.dispose();
  runtime?.dispose();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("offline writes", () => {
  beforeEach(() => {
    setOnline(false);
    runtime = createRuntime({ outbox });
    session = makeSession();
  });

  it("queues an event as envelopes and shows it optimistically", async () => {
    const shown = await session.writeEvent(WRITE);

    expect(apiPostMock).not.toHaveBeenCalled();
    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("event");
    // The queue holds events, not the sheets' play description.
    expect(pending[0].payload).toEqual({
      events: [
        { type: "score", code: "touchdown", side: "home", player: 23, period: 1 },
        { type: "score", code: "pat1", side: "home", player: 23, period: 1 },
      ],
    });
    expect(shown.home.score).toBe(7);
    expect(shown.events?.[0].event).toBe("1-Extra-Punkt");
    await expect(session.counts()).resolves.toEqual({
      pending: 1,
      failed: 0,
      refused: 0,
    });
  });

  it("removes a queued op on undo and never calls DELETE", async () => {
    const shown = await session.writeEvent(WRITE);
    const localId = shown.events?.[0].id ?? 0;

    const reverted = await session.undo({ undo_of: 1 }, localId);

    expect(apiDeleteMock).not.toHaveBeenCalled();
    await expect(outbox.pending(42)).resolves.toEqual([]);
    expect(reverted.home.score).toBe(0);
    expect(reverted.events).toEqual([]);
  });

  it("stores the signed-in username on a queued op", async () => {
    setActorUsername("anna");
    await session.writeEvent(TURNOVER_WRITE);

    const [queued] = await outbox.pending(42);
    // The outbox must remember who recorded it: the delivering session may
    // belong to another user by the time it goes out.
    expect(queued.recordedBy).toBe("anna");
  });

  it("removes the linked possession flip with the queued entry", async () => {
    // A turnover writes the row and, because the ball changes hands, a second
    // possession op. Undo must take both, not just the row the official sees.
    const shown = await session.writeEvent(TURNOVER_WRITE);
    const origin = session.lastOpId();
    expect(origin).not.toBeNull();
    await session.setPossession("Wolves", origin ?? undefined);
    const localId = shown.events?.[0].id ?? 0;

    const pendingBefore = await outbox.pending(42);
    expect(pendingBefore.map((entry) => entry.kind)).toEqual([
      "event",
      "possession",
    ]);
    expect(pendingBefore[1].originId).toBe(origin);

    const reverted = await session.undo({ undo_of: 1 }, localId);

    await expect(outbox.pending(42)).resolves.toEqual([]);
    expect(reverted.inPossession).toBe("Ravens");
    expect(apiPostMock).not.toHaveBeenCalled();
  });

  it("removes a queued interception together with its flip and its detail", async () => {
    // The interception is credited to the defender, so the ball goes to the
    // other team; undoing the one entry must take the row, the flip and the
    // payload (spot, return yards) with it.
    const shown = await session.writeEvent(INTERCEPTION_WRITE);
    const origin = session.lastOpId();
    await session.setPossession("Wolves", origin ?? undefined);
    const row = shown.events?.[0];
    expect(row?.event).toBe("Interception");
    // the visible text rides with the payload now; the spot and return stay
    expect(row?.payload).toEqual({
      input: "bis B20 · 15 Yards Return",
      deadBall: 30,
      returnYards: 15,
    });

    const reverted = await session.undo({ undo_of: 1 }, row?.id ?? 0);

    await expect(outbox.pending(42)).resolves.toEqual([]);
    expect(reverted.events).toEqual([]);
    expect(reverted.inPossession).toBe("Ravens");
  });

  it("keeps the server log separate from the optimistic one", async () => {
    const shown = await session.writeEvent(TURNOVER_WRITE);
    const origin = session.lastOpId() ?? undefined;
    await session.setPossession("Wolves", origin);

    expect(shown.inPossession).toBe("Ravens");
    expect(session.getLog().inPossession).toBe("Wolves");
    // The read-only view shows the official score, not the queued delta.
    expect(session.getServerLog().inPossession).toBe("Ravens");
    expect(session.getServerLog().events).toEqual([]);
  });

  it("keeps a manual possession change made after the entry", async () => {
    const shown = await session.writeEvent(TURNOVER_WRITE);
    const origin = session.lastOpId() ?? undefined;
    await session.setPossession("Wolves", origin);
    // The official corrects the side by hand before undoing the turnover.
    await session.setPossession("Ravens");
    const waiting = await outbox.pending(42);
    const manual = waiting[waiting.length - 1];
    expect(manual?.kind).toBe("possession");
    expect(manual?.originId).toBeNull();

    const localId = shown.events?.[0].id ?? 0;
    await session.undo({ undo_of: 1 }, localId);

    const left = await outbox.pending(42);
    expect(left.map((entry) => entry.id)).toEqual([manual?.id]);
    expect(left[0].kind).toBe("possession");
    expect(session.getLog().inPossession).toBe("Ravens");
  });

  it("queues a possession restore after a delivered turnover's flip", async () => {
    // Drain stopped between the entry and its flip: the row is on the server,
    // the flip is still queued. Undoing the row must correct the entry *and*
    // leave the ball where the entry found it, after the queued flip runs.
    const entry = serverLog({
      inPossession: "Wolves",
      events: [
        {
          id: 11,
          sequence: 1,
          seq: 4,
          team: "Ravens",
          event: "Turnover",
          player: null,
          input: null,
          half: 1,
          cop: true,
          isDeleted: false,
          time: "2026-11-05T10:00:00Z",
        },
      ],
    });
    session.dispose();
    session = makeSession(entry);

    await session.writeEvent(TURNOVER_WRITE);
    const origin = session.lastOpId() ?? undefined;
    await session.setPossession("Wolves", origin);
    // Only the entry left the outbox; the flip is still waiting.
    if (origin !== undefined) {
      await outbox.remove(origin);
    }
    expect((await outbox.pending(42)).map((op) => op.kind)).toEqual([
      "possession",
    ]);

    const reverted = await session.undo(
      { undo_of: 4 },
      undefined,
      { restorePossessionTo: "Ravens" },
    );

    const pending = await outbox.pending(42);
    expect(pending.map((op) => op.kind)).toEqual([
      "possession",
      "correction",
      "possession",
    ]);
    expect(reverted.inPossession).toBe("Ravens");
  });

  it("queues possession and half-time as events", async () => {
    await session.setPossession("Wolves");
    await session.halftime();

    const pending = await outbox.pending(42);
    expect(pending.map((entry) => entry.kind)).toEqual([
      "possession",
      "halftime",
    ]);
    expect(pending.map((entry) => entry.payload)).toEqual([
      { events: [{ type: "possession", code: "away", side: "away" }] },
      { events: [{ type: "period", code: "half_time", side: null }] },
    ]);
    expect(session.getLog().inPossession).toBe("Wolves");
    expect(session.getLog().isFirstHalf).toBe(false);
    expect(apiPostMock).not.toHaveBeenCalled();
  });

  it("queues a correction for a stored row", async () => {
    await session.undo({ undo_of: 4 });

    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("correction");
    expect(pending[0].payload).toEqual({
      events: [{ type: "correction", code: "undo", payload: { undo_of: 4 } }],
    });
    expect(apiDeleteMock).not.toHaveBeenCalled();
  });

  it("keeps the legacy delete for a row no event wrote", async () => {
    await session.undo({ team_log_id: 9 });

    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("delete");
    expect(pending[0].payload).toEqual({ team_log_id: 9 });
    expect(apiDeleteMock).not.toHaveBeenCalled();
  });
});

describe("online writes", () => {
  beforeEach(() => {
    setOnline(true);
    runtime = createRuntime({ outbox });
    session = makeSession();
  });

  it("appends the envelopes and adopts the log it reads back", async () => {
    apiPostMock.mockResolvedValue({ state: {}, cursor: 2 });
    apiGetMock.mockResolvedValue(serverLog({ home: team({ score: 7 }) }));

    const shown = await session.writeEvent(WRITE);

    expect(apiPostMock).toHaveBeenCalledTimes(1);
    const [path, body] = apiPostMock.mock.calls[0] as [string, Record<string, unknown>];
    expect(path).toBe("/api/game/42/events");
    expect(body).toEqual({
      events: [
        { type: "score", code: "touchdown", side: "home", player: 23, period: 1 },
        { type: "score", code: "pat1", side: "home", player: 23, period: 1 },
      ],
      client_id: expect.any(String),
    });
    expect((body.client_id as string).length).toBeGreaterThan(20);
    // The append answers `{state, cursor}`; the rows (and their `seq`) only
    // arrive with the read.
    expect(apiGetMock).toHaveBeenCalledWith("/api/gamelog/42");
    expect(shown.home.score).toBe(7);
    await expect(outbox.pending(42)).resolves.toEqual([]);
  });

  it("queues a write whose log read was lost, under the id the server knows", async () => {
    apiGetMock.mockRejectedValue(new ApiError(500, null, "Der Verlauf klemmt."));

    const shown = await session.writeEvent(WRITE);

    const sentId = (apiPostMock.mock.calls[0][1] as { client_id: string })
      .client_id;
    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].id).toBe(sentId);
    expect(shown.home.score).toBe(7);
  });

  it("queues the write with the same client id when the append was not delivered", async () => {
    apiPostMock.mockRejectedValue(new ApiError(0, null, "Keine Verbindung"));

    const shown = await session.writeEvent(WRITE);

    const sentId = (apiPostMock.mock.calls[0][1] as { client_id: string })
      .client_id;
    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].id).toBe(sentId);
    expect(pending[0].attempts).toBe(1);
    expect(shown.home.score).toBe(7);
  });

  it("keeps a rejected write out of the queue and surfaces the detail", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(400, { detail: "Bad payload" }, "Bad payload"),
    );

    await expect(session.writeEvent(WRITE)).rejects.toThrow("Bad payload");
    await expect(outbox.pending(42)).resolves.toEqual([]);
  });

  it("switches the app to read-only on a device-lock answer", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(
        409,
        {
          detail: "Dieses Spiel läuft auf einem anderen Gerät.",
          device_id: "device-b",
        },
        "Dieses Spiel läuft auf einem anderen Gerät.",
      ),
    );

    await expect(session.writeEvent(WRITE)).rejects.toThrow(
      "anderen Gerät",
    );
    expect(runtime.sync.stateFor(42).paused).toBe("device");
  });

  it("sends the correction and the possession restore for a stored turnover", async () => {
    const row = {
      id: 11,
      sequence: 1,
      seq: 4,
      team: "Ravens",
      event: "Turnover",
      player: null,
      input: null,
      half: 1,
      cop: true,
      isDeleted: false,
      time: "2026-11-05T10:00:00Z",
    };
    apiGetMock
      .mockResolvedValueOnce(
        serverLog({ inPossession: "Wolves", events: [row] }),
      )
      .mockResolvedValueOnce(
        serverLog({ inPossession: "Ravens", events: [{ ...row, isDeleted: true }] }),
      );

    await session.undo(
      { undo_of: 4 },
      undefined,
      { restorePossessionTo: "Ravens" },
    );

    expect(apiPostMock).toHaveBeenCalledTimes(2);
    expect(apiPostMock).toHaveBeenNthCalledWith(1, "/api/game/42/events", {
      events: [{ type: "correction", code: "undo", payload: { undo_of: 4 } }],
      client_id: expect.any(String),
    });
    expect(apiPostMock).toHaveBeenNthCalledWith(2, "/api/game/42/events", {
      events: [{ type: "possession", code: "home", side: "home" }],
      client_id: expect.any(String),
    });
    expect(session.getLog().inPossession).toBe("Ravens");
  });

  it("re-reads the log through the snapshot-backed refresh", async () => {
    apiGetMock.mockResolvedValue(serverLog({ inPossession: "Wolves" }));

    const fresh = await session.refresh();

    expect(apiGetMock).toHaveBeenCalledWith("/api/gamelog/42");
    expect(fresh.inPossession).toBe("Wolves");
  });

  it("starts from server rows even if handed the optimistic view", async () => {
    // The finalise screen shows the optimistic log; coming back must not turn
    // its synthetic rows into base data.
    const optimistic = serverLog({
      events: [
        {
          id: -1,
          sequence: 1,
          team: "Ravens",
          event: "First Down",
          player: null,
          input: null,
          half: 1,
          cop: false,
          isDeleted: false,
          time: "2026-10-26T12:00:00Z",
        },
      ],
    });
    session = makeSession(optimistic);

    await vi.waitFor(() => expect(session.getLog().events).toEqual([]));
  });
});

describe("undo guards", () => {
  it("never drops an op that is being sent right now", async () => {
    setOnline(false);
    runtime = createRuntime({ outbox });
    session = makeSession();
    const shown = await session.writeEvent(WRITE);
    const localId = shown.events?.[0].id ?? 0;
    const [op] = await outbox.pending(42);

    setOnline(true);
    const gate: { release?: () => void } = {};
    apiPostMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          gate.release = () => resolve(serverLog({ home: team({ score: 7 }) }));
        }),
    );
    const flushing = runtime.sync.resume();
    await vi.waitFor(() => expect(runtime.sync.sendingOp(42)).toBe(op.id));

    // Removing the row now would hide an entry the server is about to create.
    await expect(session.undo({ undo_of: 1 }, localId)).rejects.toThrow(
      "gerade übertragen",
    );
    await expect(outbox.get(op.id)).resolves.toBeDefined();

    gate.release?.();
    await flushing;
    await vi.waitFor(async () => expect(outbox.get(op.id)).resolves.toBeUndefined());
  });

  it("sends nothing for a synthetic row whose op is gone", async () => {
    setOnline(true);
    runtime = createRuntime({ outbox });
    session = makeSession();

    // A negative id is a local replay id, never a `TeamLog` pk: sending it as
    // `team_log_id` would be a request for a row that cannot exist.
    await session.undo({ team_log_id: -5 }, -5);

    expect(apiDeleteMock).not.toHaveBeenCalled();
    expect(await outbox.pending(42)).toEqual([]);
  });
});

describe("flush", () => {
  it("never shows a flushed write twice", async () => {
    // The answer is published while the op is still queued if `send` publishes:
    // the session then replays the pending touchdown on top of the server's
    // score and the screen flashes the double count.
    setOnline(false);
    runtime = createRuntime({ outbox });
    session = makeSession();
    const scores: number[] = [];
    session.subscribe((shown) => scores.push(shown.home.score));

    await session.writeEvent(WRITE);
    expect(session.getLog().home.score).toBe(7);

    setOnline(true);
    apiGetMock.mockResolvedValue(serverLog({ home: team({ score: 7 }) }));
    await runtime.sync.resume();

    await vi.waitFor(() => expect(session.getLog().home.score).toBe(7));
    await vi.waitFor(async () =>
      expect(await outbox.pending(42)).toEqual([]),
    );
    // 14 would be the queued touchdown added a second time.
    expect(scores).not.toContain(14);
  });

  it("drains the queue in tap order and adopts the last server log", async () => {
    setOnline(false);
    runtime = createRuntime({ outbox });
    session = makeSession();

    await session.writeEvent({
      gameId: 42,
      team: "Ravens",
      half: 1,
      event: [{ name: "First Down" }],
    });
    await session.setPossession("Wolves");

    setOnline(true);
    apiGetMock.mockResolvedValue(serverLog({ inPossession: "Ravens" }));
    const finalLog = serverLog({
      inPossession: "Wolves",
      home: team({ score: 0 }),
      events: [
        {
          id: 99,
          sequence: 1,
          team: "Ravens",
          event: "First Down",
          player: null,
          input: null,
          half: 1,
          cop: false,
          isDeleted: false,
          time: "2026-10-26T12:00:00Z",
        },
      ],
    });

    await runtime.sync.resume();
    // The last server payload wins.
    expect(apiPostMock).toHaveBeenCalledTimes(2);
    expect(apiPostMock.mock.calls[0][0]).toBe("/api/game/42/events");
    expect(apiPostMock.mock.calls[0][1]).toEqual({
      events: [{ type: "series", code: "first_down", side: "home", player: null, period: 1 }],
      client_id: expect.any(String),
    });
    expect(apiPostMock.mock.calls[1][1]).toEqual({
      events: [{ type: "possession", code: "away", side: "away" }],
      client_id: expect.any(String),
    });
    await expect(outbox.pending(42)).resolves.toEqual([]);
    // The replay is rebuilt after the drain, so the optimistic row is gone.
    await vi.waitFor(() => expect(session.getLog().events).toEqual([]));

    // A later server answer for the game is adopted as authority.
    runtime.publishLog(42, finalLog);
    expect(session.getLog().events?.[0].id).toBe(99);
    expect(session.getLog().inPossession).toBe("Wolves");
  });
});

describe("the not-delivered fallbacks", () => {
  beforeEach(() => {
    setOnline(true);
    runtime = createRuntime({ outbox });
    session = makeSession();
  });

  it("queues a legacy delete the network never delivered", async () => {
    apiDeleteMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await session.undo({ sequence: 3 });

    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("delete");
    expect(pending[0].payload).toEqual({ sequence: 3 });
  });

  it("refuses a possession change for a team that is not in the log", async () => {
    // The envelope names a side, not a name: an unknown team would either be
    // guessed or silently dropped, so it is a client error before any request.
    await expect(session.setPossession("Fremde")).rejects.toThrow(
      "gehört nicht zu diesem Spiel",
    );
    await expect(outbox.pending(42)).resolves.toEqual([]);
    expect(apiPostMock).not.toHaveBeenCalled();
  });

  it("queues a possession change the network never delivered", async () => {
    apiPostMock.mockRejectedValue(new ApiError(0, null, "Keine Verbindung"));

    await session.setPossession("Wolves");

    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("possession");
    expect(pending[0].payload).toEqual({
      events: [{ type: "possession", code: "away", side: "away" }],
    });
  });

  it("queues a half-time the network never delivered", async () => {
    apiPostMock.mockRejectedValue(new ApiError(0, null, "Keine Verbindung"));

    await session.halftime();

    const pending = await outbox.pending(42);
    expect(pending).toHaveLength(1);
    expect(pending[0].kind).toBe("halftime");
    // The replay already flips the half and adds the marker row.
    expect(session.getLog().isFirstHalf).toBe(false);
  });

  it("keeps a rejected possession change out of the queue", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(400, { detail: "Team unbekannt." }, "Team unbekannt."),
    );

    await expect(session.setPossession("Wolves")).rejects.toThrow(
      "Team unbekannt.",
    );
    await expect(outbox.pending(42)).resolves.toEqual([]);
  });

  it("keeps a rejected half-time out of the queue", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(409, { detail: "Keine Halbzeit." }, "Keine Halbzeit."),
    );

    await expect(session.halftime()).rejects.toThrow("Keine Halbzeit.");
    await expect(outbox.pending(42)).resolves.toEqual([]);
  });

  it("pauses the queue on an expired session", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(401, { detail: "Anmeldung abgelaufen." }, "Anmeldung abgelaufen."),
    );

    await expect(session.writeEvent(WRITE)).rejects.toThrow("abgelaufen");
    expect(runtime.sync.state().paused).toBe("auth");
  });

  it("answers a refresh offline from the local view", async () => {
    const before = session.getLog();
    setOnline(false);

    await expect(session.refresh()).resolves.toBe(before);
    expect(apiGetMock).not.toHaveBeenCalled();
  });
});

describe("listener lifecycle", () => {
  beforeEach(() => {
    setOnline(false);
    runtime = createRuntime({ outbox });
  });

  it("detaches the runtime listeners with the last subscriber", async () => {
    session = createGameSession({ gameId: 42, initialLog: serverLog(), runtime });
    const unsubscribe = session.subscribe(() => undefined);

    unsubscribe();

    // Publishing after the last subscriber is harmless: nothing listens.
    expect(() => runtime.publishLog(42, serverLog())).not.toThrow();
    expect(session.getLog().inPossession).toBe("Ravens");
  });

  it("can be disposed twice", () => {
    session = makeSession();

    expect(() => {
      session.dispose();
      session.dispose();
    }).not.toThrow();
  });
});

describe("the successful direct writes", () => {
  beforeEach(() => {
    setOnline(true);
    runtime = createRuntime({ outbox });
    session = makeSession();
  });

  it("adopts the whole log the legacy delete answered with", async () => {
    apiDeleteMock.mockResolvedValue(
      serverLog({ home: team({ score: 0 }), inPossession: "Wolves" }),
    );

    const shown = await session.undo({ sequence: 1 });

    expect(apiDeleteMock).toHaveBeenCalledWith("/api/gamelog/42", {
      sequence: 1,
    });
    expect(shown.inPossession).toBe("Wolves");
    expect(session.getLog().inPossession).toBe("Wolves");
  });

  it("keeps a rejected delete out of the queue", async () => {
    apiDeleteMock.mockRejectedValue(
      new ApiError(403, { detail: "Nicht dein Eintrag." }, "Nicht dein Eintrag."),
    );

    await expect(session.undo({ sequence: 1 })).rejects.toThrow(
      "Nicht dein Eintrag.",
    );
    await expect(outbox.pending(42)).resolves.toEqual([]);
  });

  it("flips the half only once the log says so", async () => {
    apiPostMock.mockResolvedValue({ state: {}, cursor: 3 });
    apiGetMock.mockResolvedValue(serverLog({ isFirstHalf: false }));

    await session.halftime();

    expect(apiPostMock).toHaveBeenCalledWith("/api/game/42/events", {
      events: [{ type: "period", code: "half_time", side: null }],
      client_id: expect.any(String),
    });
    expect(session.getLog().isFirstHalf).toBe(false);
  });

  it("keeps the first half when the half-time was refused", async () => {
    apiPostMock.mockRejectedValue(
      new ApiError(409, { detail: "Keine Halbzeit." }, "Keine Halbzeit."),
    );

    await expect(session.halftime()).rejects.toThrow("Keine Halbzeit.");
    expect(session.getLog().isFirstHalf).toBe(true);
  });
});

describe("a reloaded queue", () => {
  it("rebuilds the view from the rows a previous tab left", async () => {
    runtime = createRuntime({ outbox });
    await outbox.enqueue({
      id: "left-over",
      gameId: 42,
      kind: "event",
      payload: {
        events: [
          { type: "series", code: "first_down", side: "home", period: 1 },
        ],
      },
      createdAt: 1,
      attempts: 0,
      deviceId: "device-a",
    });
    setOnline(false);
    session = createGameSession({ gameId: 42, initialLog: serverLog(), runtime });

    await vi.waitFor(() =>
      expect(session.getLog().events?.map((event) => event.event)).toContain(
        "First Down",
      ),
    );
  });

  it("keeps the base log when the queue cannot be read", async () => {
    runtime = createRuntime({ outbox });
    const failure = vi
      .spyOn(outbox, "pending")
      .mockRejectedValue(new Error("IndexedDB weg"));
    setOnline(false);

    session = createGameSession({ gameId: 42, initialLog: serverLog(), runtime });

    await vi.waitFor(() => expect(failure).toHaveBeenCalled());
    expect(session.getLog().events).toEqual([]);
  });
});
