import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { FollowTeamButton } from "../components/FollowTeamButton";

const TEAMS = [
  { id: 1, name: "BBS" },
  { id: 2, name: "VAN" },
];

const config = { enabled: false, vapid_public_key: "" };

describe("FollowTeamButton", () => {
  it("opens and closes the preference sheet", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, json: async () => config })),
    );
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));
    render(<FollowTeamButton teams={TEAMS} />);
    const bell = screen.getByRole("button", { name: "Benachrichtigungen" });
    expect(bell).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(bell);

    expect(bell).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("dialog", { name: "Benachrichtigungen" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Schließen" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
