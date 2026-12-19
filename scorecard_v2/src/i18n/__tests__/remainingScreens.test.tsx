import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import EventLog from "../../components/EventLog";
import PlaySheet from "../../components/sheets/PlaySheet";
import GameList from "../../screens/GameList";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

describe("remaining screens in English", () => {
  it("renders the event log in English", async () => {
    await i18n.changeLanguage("en");
    render(<EventLog rows={[]} />);

    expect(
      screen.getByRole("heading", { name: "Game log" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Points only" }),
    ).toBeInTheDocument();
    expect(screen.getByText("No entries yet")).toBeInTheDocument();
    expect(screen.getByText("Newest first")).toBeInTheDocument();
  });

  it("renders the game list in English", async () => {
    await i18n.changeLanguage("en");
    render(<GameList games={[]} onResume={vi.fn()} onSelect={vi.fn()} />);

    expect(screen.getByText("Games")).toBeInTheDocument();
    expect(screen.getByText("No games for this gameday")).toBeInTheDocument();
  });

  it("renders the play shell in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <PlaySheet
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        roster={[]}
        side="home"
        teamName="Ravens"
      />,
    );

    expect(screen.getByText("Play · Ravens")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Result" }),
    ).toBeInTheDocument();
  });
});
