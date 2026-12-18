import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "../../api/client";
import type { Penalty, RosterPlayer } from "../../api/types";
import EditSheet from "../../components/sheets/EditSheet";
import PenaltySheet from "../../components/sheets/PenaltySheet";
import i18n from "../testConfig";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiGet: vi.fn() };
});

const apiGetMock = apiGet as unknown as Mock;

const PENALTIES: Penalty[] = [
  {
    name: "Holding Defense",
    subtext: "10 Yards",
    isPenaltyAgainstOpponent: true,
  },
  {
    name: "Unsportliches Verhalten Offense",
    subtext: "15 Yards",
    isPenaltyAgainstOpponent: false,
  },
];

const ROSTER: RosterPlayer[] = [
  { side: "home", jersey: 7, name: "Meier" },
  { side: "away", jersey: 11, name: "Wolf" },
];

beforeEach(() => {
  apiGetMock.mockReset();
  apiGetMock.mockResolvedValue(PENALTIES);
});

afterEach(async () => {
  await i18n.changeLanguage("de");
});

describe("scorecard_v2 edit and penalty i18n", () => {
  it("renders the edit sheet in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <EditSheet
        event="Auszeit"
        half={2}
        input="03:05"
        jersey={null}
        onClose={() => undefined}
        onSubmit={async () => undefined}
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(screen.getByText("Ravens · 2nd half")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Minutes" })).toHaveValue("03");
    expect(screen.getByRole("textbox", { name: "Seconds" })).toHaveValue("05");
    expect(
      screen.getByRole("button", { name: "Save change" }),
    ).toBeInTheDocument();
  });

  it("renders a play correction in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <EditSheet
        event="Pass"
        half={1}
        input={null}
        jersey={7}
        onClose={() => undefined}
        onSubmit={async () => undefined}
        opponentName="Wolves"
        payload={{ yards: 8, complete: true }}
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Gain / loss" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Loss" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Yards" })).toHaveValue("8");
    expect(
      screen.getByRole("heading", { name: "Tackle Wolves (optional)" }),
    ).toBeInTheDocument();
  });

  it("renders the penalty form in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <PenaltySheet
        onClose={() => undefined}
        onSubmit={async () => undefined}
        opponentName="Wolves"
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(
      await screen.findByRole("searchbox", { name: "Search penalty" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("group", { name: "Against whom?" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("group", { name: "Next down" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Penalties" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Repeat" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Whole team" }),
    ).toBeInTheDocument();
  });
});
