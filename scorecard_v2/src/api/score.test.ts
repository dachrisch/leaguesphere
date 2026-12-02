import { afterEach, describe, expect, it, vi } from "vitest";

import { putScore } from "./score";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("putScore", () => {
  it("puts the cumulative score for the half", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      statusText: "OK",
      headers: new Headers({ "Content-Type": "application/json" }),
      text: async () => JSON.stringify({ home: 20, away: 30 }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    await putScore(7, { half: 2, home: 20, away: 30 });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/game/7/score"),
      expect.objectContaining({ method: "PUT" }),
    );
    const [, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      { body: string },
    ];
    expect(init.body).toBe(
      JSON.stringify({ half: 2, home: 20, away: 30 }),
    );
  });
});
