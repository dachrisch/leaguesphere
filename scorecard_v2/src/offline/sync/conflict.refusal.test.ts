import { describe, expect, it } from "vitest";

import { ApiError } from "../../api/client.shared";
import { classify } from "./conflict";

describe("a refused game write (RBAC R3-4)", () => {
  it("is terminal, not a lost session", () => {
    // `core.authz.errors.REFUSED_DETAIL`: an actor without `game.score` on the
    // game. Signing in again cannot change it, so the queue must not pause.
    const detail = "You are not allowed to do this.";
    expect(classify(new ApiError(403, { detail }, detail))).toEqual({
      kind: "rejected",
      reason: detail,
    });
  });
});
