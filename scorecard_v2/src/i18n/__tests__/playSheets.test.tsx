import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import FieldPositionSheet from "../../components/sheets/FieldPositionSheet";
import QuarterbackSheet from "../../components/sheets/QuarterbackSheet";
import SpielzugSheet from "../../components/sheets/SpielzugSheet";
import { resultOptions } from "../../components/sheets/play/events";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

describe("play sheets in English", () => {
  it("renders the Spielzug sheet in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <SpielzugSheet onClose={vi.fn()} onPick={vi.fn()} onPlay={vi.fn()} />,
    );

    expect(
      screen.getByRole("heading", { name: "More entries" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Game phase" }),
    ).toBeInTheDocument();
  });

  it("renders the field position sheet in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <FieldPositionSheet
        ballOn={null}
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        teamName="Ravens"
      />,
    );

    expect(screen.getByText("Field position · Ravens")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Save field position" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Yard line (0–25)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "M · Midfield" }),
    ).toBeInTheDocument();
  });

  it("renders the quarterback sheet in English", async () => {
    await i18n.changeLanguage("en");
    render(
      <QuarterbackSheet
        onClose={vi.fn()}
        onSubmit={vi.fn(async () => undefined)}
        roster={[{ side: "home", jersey: 7, name: "Meier" }]}
        side="home"
        teamName="Ravens"
        value={7}
      />,
    );

    expect(screen.getByText("QB · Ravens")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save QB" })).toBeInTheDocument();
    expect(
      screen.getByText(/The default quarterback of Ravens/),
    ).toBeInTheDocument();
  });

  it("translates the result labels", async () => {
    await i18n.changeLanguage("en");

    expect(resultOptions("run")[0]?.label).toBe("Gain");
  });
});
