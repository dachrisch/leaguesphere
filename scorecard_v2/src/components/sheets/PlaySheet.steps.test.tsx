import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { GameLogEventInput, RosterPlayer } from "../../api/types";
import { seriesAt } from "../../app/drive";
import PlaySheet, { resultOptions, type PlayType } from "./PlaySheet";

const ROSTER: RosterPlayer[] = [
  { side: "home", jersey: 7, name: "Meier" },
  { side: "home", jersey: 12, name: "Kern" },
  { side: "away", jersey: 11, name: "Wolf" },
];

type Submit = (events: GameLogEventInput[]) => Promise<void>;

/** The visible state of one wizard step: its progress line and headings. */
function stepState(): string {
  const note = document.querySelector(".sheetnote")?.textContent ?? "";
  const headings = [...document.querySelectorAll("h3.sheetsection")].map(
    (heading) => heading.textContent,
  );
  const preview = document.querySelector(".playpreview")?.textContent;
  return [note, ...headings, ...(preview === undefined ? [] : [`= ${preview}`])].join(
    " | ",
  );
}

/**
 * Walks the wizard with every default from the first step to the save and
 * returns each step it showed plus the events it sent.
 */
async function walk(
  type: PlayType,
  result: Parameters<typeof PlaySheet>[0]["initialResult"],
  pick?: (step: string) => void,
): Promise<{ steps: string[]; events: GameLogEventInput[] }> {
  const onSubmit = vi.fn<Submit>(async () => undefined);
  render(
    <PlaySheet
      drive={seriesAt(20)}
      initialResult={result}
      initialType={type}
      lastQuarterback={12}
      onClose={vi.fn()}
      onSubmit={onSubmit}
      opponentName="Wolves"
      roster={ROSTER}
      side="home"
      teamName="Ravens"
    />,
  );
  const steps: string[] = [];
  for (let guard = 0; guard < 10; guard += 1) {
    const state = stepState();
    steps.push(state);
    pick?.(state);
    if (stepState() !== state) {
      // A tapped jersey answers its step and moves on by itself.
      continue;
    }
    const save = screen.queryByRole("button", { name: "Spielzug speichern" });
    if (save !== null) {
      fireEvent.click(save);
      break;
    }
    fireEvent.click(screen.getByRole("button", { name: "Weiter" }));
  }
  await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
  const events = onSubmit.mock.calls[0][0];
  cleanup();
  return { steps, events };
}

/**
 * N4 FE4 characterization: before the wizard is split into step components,
 * pin every step sequence it walks and the events each walk emits, for every
 * play type and result, with and without the optional jerseys.
 */
describe("PlaySheet steps and payloads (N4 FE4 characterization)", () => {
  it("walks every type and result with the defaults", async () => {
    const walks: Record<string, unknown> = {};
    for (const type of ["pass", "run", "sack"] as const) {
      for (const { value } of resultOptions(type)) {
        walks[`${type}/${value}`] = await walk(type, value);
      }
    }
    expect(walks).toMatchSnapshot();
  });

  it("carries the picked jerseys into the payload", async () => {
    const picks = (state: string): void => {
      if (state.includes("Trikotnummer Verteidiger")) {
        fireEvent.click(screen.getByRole("button", { name: /^Defense 11/ }));
      } else if (/Tackle|Deflection|Ablenkung/.test(state)) {
        fireEvent.click(screen.getByRole("button", { name: /^Defense 11/ }));
      } else if (state.includes("Trikotnummer")) {
        fireEvent.click(screen.getByRole("button", { name: /^Trikot 7/ }));
      }
    };
    const walks: Record<string, unknown> = {};
    for (const [type, result] of [
      ["pass", "gain"],
      ["pass", "incomplete"],
      ["pass", "touchdown"],
      ["pass", "interception"],
      ["run", "gain"],
      ["run", "sack"],
    ] as const) {
      walks[`${type}/${result}`] = (await walk(type, result, picks)).events;
    }
    expect(walks).toMatchSnapshot();
  });

  it("refuses an out-of-roster keypad number on a confirmed passcheck", () => {
    const big: RosterPlayer[] = Array.from({ length: 30 }, (_, index) => ({
      side: "home" as const,
      jersey: index + 1,
      name: `Spieler${index + 1}`,
    }));
    render(
      <PlaySheet
        drive={seriesAt(20)}
        initialResult="gain"
        initialType="run"
        onClose={vi.fn()}
        onSubmit={vi.fn()}
        passcheck
        roster={big}
        side="home"
        teamName="Ravens"
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Weiter" })); // result
    // The player step now uses the keypad (30 players).
    fireEvent.click(screen.getByRole("button", { name: "9" }));
    fireEvent.click(screen.getByRole("button", { name: "9" }));
    expect(screen.getByRole("button", { name: "Weiter" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "7" }));
    expect(screen.getByRole("button", { name: "Weiter" })).toBeEnabled();
    cleanup();
  });
});
