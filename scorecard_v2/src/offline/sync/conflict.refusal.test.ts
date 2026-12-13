import { describe, expect, it } from "vitest";

import { ApiError } from "../../api/client.shared";
import { classify } from "./conflict";

describe("a refused game write (RBAC R3-4, R64)", () => {
  it("is a refusal, not a lost session", () => {
    // `core.authz.errors.REFUSED_DETAIL` plus the refusal's right and scope:
    // an actor without `game.score` on the game. Signing in again cannot
    // change it, so the queue must not pause.
    const detail = "You are not allowed to do this.";
    expect(
      classify(
        new ApiError(403, { detail, action: "game.score", scope: "league:1" }, detail),
      ),
    ).toEqual({ kind: "refused", reason: detail });
  });

  it("still pauses on the answers only a new sign-in can fix", () => {
    expect(classify(new ApiError(401, { detail: "Anmeldung abgelaufen." }))).toEqual(
      { kind: "auth" },
    );
    expect(
      classify(new ApiError(403, { detail: "CSRF verification failed." })),
    ).toEqual({ kind: "auth" });
  });
});
