import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type Mock,
} from "vitest";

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
  { name: "Holding", subtext: "10 Yards", isPenaltyAgainstOpponent: false },
  { name: "Offside", subtext: "5 Yards", isPenaltyAgainstOpponent: true },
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

describe("edit and penalty sheets in English", () => {
  it("renders the edit sheet in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <EditSheet
        event="Auszeit"
        half={2}
        input="03:05"
        jersey={null}
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(screen.getByText("Ravens · half 2")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Save change" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Minutes" })).toHaveValue("03");
    expect(screen.getByRole("textbox", { name: "Seconds" })).toHaveValue("05");
  });

  it("renders the penalty sheet in English", async () => {
    const user = userEvent.setup();
    await i18n.changeLanguage("en");
    render(
      <PenaltySheet
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        opponentName="Wolves"
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Search penalty" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("group", { name: "Against whom?" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Choose penalty" }),
    ).toBeInTheDocument();

    const list = await screen.findByRole("group", { name: "Penalties" });
    await user.click(within(list).getByRole("button", { name: /Holding/ }));

    expect(
      screen.getByText(
        "Holding · against Ravens · -10 yards · to A2,5 · Repeat",
      ),
    ).toBeInTheDocument();
    const nextDown = screen.getByRole("group", { name: "Next down" });
    expect(
      within(nextDown).getByRole("button", { name: "First Down" }),
    ).toBeInTheDocument();
    expect(
      within(nextDown).getByRole("button", { name: "Loss of Down" }),
    ).toBeInTheDocument();
  });

  it("names an old UNV history entry without a number", async () => {
    const user = userEvent.setup();
    await i18n.changeLanguage("en");
    render(
      <PenaltySheet
        history={[{ team: "Ravens", half: 1, text: "", numbers: [] }]}
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        opponentName="Wolves"
        roster={ROSTER}
        side="home"
        teamName="Ravens"
      />,
    );

    const list = await screen.findByRole("group", { name: "Penalties" });
    await user.click(
      within(list).getByRole("button", { name: /Unsportliches Verhalten/ }),
    );

    expect(screen.getByText("Half 1: no number")).toBeInTheDocument();
  });
});
