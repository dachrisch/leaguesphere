import { describe, expect, it } from "vitest";

import { ApiError } from "../../api/client.shared";
import { classify } from "./conflict";

describe("a refused game write (RBAC R3-4, R64)", () => {
  it("is a refusal when the kernel marks the right and scope", () => {
    // `core.authz.errors.REFUSED_DETAIL` plus R4-7's `{action, scope}`: an
    // actor without `game.score` on the game. Signing in again cannot change
    // it, so the queue must not pause and the op is terminal.
    const detail = "You are not allowed to do this.";
    expect(
      classify(
        new ApiError(403, { detail, action: "game.score", scope: "league:1" }, detail),
      ),
    ).toEqual({
      kind: "refused",
      reason: detail,
      action: "game.score",
      scope: "league:1",
    });
  });

  it("keeps today's unmarked 403 retryable (the legacy per-row rule)", () => {
    // `_can_delete_team_log` already answers this with every area off: it is
    // not the kernel's refusal, so the screen must not change for it.
    const detail = "You do not have permission to delete this game log entry.";
    expect(classify(new ApiError(403, { detail }, detail))).toEqual({
      kind: "rejected",
      reason: detail,
    });
    // a marker whose scope is not one the dialog understands is not a refusal
    expect(
      classify(
        new ApiError(403, { detail, action: "game.score", scope: "everything" }, detail),
      ),
    ).toEqual({ kind: "rejected", reason: detail });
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
