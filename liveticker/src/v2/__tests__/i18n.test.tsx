import { render, screen } from "@testing-library/react";
import { afterAll, describe, expect, it } from "vitest";

import i18n from "../../i18n/testConfig";
import { NoLive } from "../components/NoLive";
import { TopBar } from "../components/TopBar";

describe("liveticker renders in both languages", () => {
  afterAll(async () => {
    await i18n.changeLanguage("de");
  });

  it("renders the no-live lead in German by default", () => {
    render(<NoLive next={null} now={new Date()} />);

    expect(screen.getByText("Kein Spiel läuft")).toBeInTheDocument();
    expect(screen.getByText("Nächstes Spiel")).toBeInTheDocument();
  });

  it("renders the no-live lead in English", async () => {
    await i18n.changeLanguage("en");

    render(<NoLive next={null} now={new Date()} />);

    expect(screen.getByText("No game running")).toBeInTheDocument();
    expect(screen.getByText("Next game")).toBeInTheDocument();
  });

  it("renders the live count from the catalog", async () => {
    await i18n.changeLanguage("en");

    render(<TopBar league="" gamedayName="" liveCount={2} shareGame={null} />);

    expect(screen.getByText("2 LIVE")).toBeInTheDocument();
    expect(screen.getAllByText("Liveticker")).not.toHaveLength(0);
  });
});
