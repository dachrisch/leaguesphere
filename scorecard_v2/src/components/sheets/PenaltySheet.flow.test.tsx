import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "../../api/client";
import type { GameRules } from "../../api/rules";
import type { GameLogEventInput, Penalty, RosterPlayer } from "../../api/types";
import PenaltySheet, { type UnsportsmanlikeRecord } from "./PenaltySheet";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiGet: vi.fn() };
});

const apiGetMock = apiGet as unknown as Mock;

const PENALTIES: Penalty[] = [
  { name: "Defense Holding", subtext: "BS/1st 10", isPenaltyAgainstOpponent: true },
  { name: "False Start", subtext: "SF 5", isPenaltyAgainstOpponent: false },
  {
    name: "Unsportliches Verhalten Offense",
    subtext: "DB/10 Notiz",
    isPenaltyAgainstOpponent: false,
  },
  { name: "Disqualifikation", subtext: "15", isPenaltyAgainstOpponent: false },
  { name: "Delay of Game", subtext: "LoD 5", isPenaltyAgainstOpponent: false },
];

const ROSTER: RosterPlayer[] = [
  { side: "home", jersey: 7, name: "Meier" },
  { side: "home", jersey: 23, name: "Schulz" },
  { side: "away", jersey: 11, name: "Wolf" },
];

type Submit = (events: GameLogEventInput[], team: string) => Promise<void>;

/** The form as the official sees it: the summary line and the save label. */
function formState(): string {
  const notes = [...document.querySelectorAll(".sheetnote")];
  const summary = notes[notes.length - 1]?.textContent ?? "";
  const save = document.querySelector(".startbtn")?.textContent ?? "";
  const warnings = [...document.querySelectorAll(".sheetwarn")].map(
    (warning) => warning.textContent,
  );
  return [summary, `[${save}]`, ...warnings].join(" | ");
}

const click = (name: string | RegExp): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const type = (name: string, value: string): void => {
  fireEvent.change(screen.getByRole("textbox", { name }), {
    target: { value },
  });
};

async function run(
  actions: (() => void)[],
  options: {
    history?: UnsportsmanlikeRecord[];
    rules?: GameRules | null;
    ballOn?: number | null;
  } = {},
): Promise<{ states: string[]; sent: unknown }> {
  const onSubmit = vi.fn<Submit>(async () => undefined);
  const view = render(
    <PenaltySheet
      ballOn={options.ballOn}
      history={options.history}
      onClose={vi.fn()}
      onSubmit={onSubmit}
      opponentName="Wolves"
      roster={ROSTER}
      rules={options.rules}
      side="home"
      teamName="Ravens"
    />,
  );
  await screen.findByRole("group", { name: "Strafen" });
  const states = [formState()];
  for (const action of actions) {
    action();
    states.push(formState());
  }
  fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
  await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
  view.unmount();
  return { states, sent: onSubmit.mock.calls[0] };
}

beforeEach(() => {
  apiGetMock.mockReset();
  apiGetMock.mockResolvedValue(PENALTIES);
});

/**
 * N4 FE4 characterization: before the penalty sheet is split into its parts,
 * pin how each choice moves the form (summary line, save label, warnings)
 * and the exact write each path emits.
 */
describe("PenaltySheet flows and payloads (N4 FE4 characterization)", () => {
  it("pins each path's form states and write", async () => {
    const flows: Record<string, unknown> = {
      defense: await run([() => click(/^Defense Holding/)], { ballOn: 20 }),
      offenseEdited: await run(
        [
          () => click(/^False Start/),
          () => click("Gewinn"),
          () => type("Yardage (0–50)", "7,5"),
          () => click("First Down"),
          () => click("Trikot 7, Meier"),
        ],
        { ballOn: 20 },
      ),
      teamSwitch: await run([
        () => click(/^False Start/),
        () => click("Trikot 23, Schulz"),
        () =>
          fireEvent.click(
            within(screen.getByRole("group", { name: "Gegen wen?" })).getByRole(
              "button",
              { name: "Wolves" },
            ),
          ),
        () => click("Ganzes Team"),
      ]),
      unsportsmanlike: await run(
        [
          () => click(/^Unsportliches Verhalten Offense/),
          () => type("Nummern als Freitext", "12, 7"),
        ],
        {
          history: [{ team: "Ravens", half: 1, text: "12", numbers: [12] }],
        },
      ),
      disqualification: await run([
        () => click(/^Disqualifikation/),
        () => click("Trikot 23, Schulz"),
      ]),
      lossOfDown: await run([
        () => click(/^Delay of Game/),
        () => click("Wiederholung"),
        () => type("Yardage (0–50)", "-3"),
      ]),
    };
    expect(flows).toMatchSnapshot();
  });
});
