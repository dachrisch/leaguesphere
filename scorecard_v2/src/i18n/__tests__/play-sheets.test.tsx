import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import FieldPositionSheet from "../../components/sheets/FieldPositionSheet";
import SpielzugSheet from "../../components/sheets/SpielzugSheet";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

describe("scorecard_v2 play sheets i18n", () => {
  it("renders the field position sheet in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <FieldPositionSheet
        ballOn={null}
        onClose={() => undefined}
        onSubmit={async () => undefined}
        teamName="Ravens"
      />,
    );

    expect(
      screen.getByRole("button", { name: "Save field position" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "A · own half" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Yard line (0–25)" }),
    ).toBeInTheDocument();
  });

  it("renders the play menu in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <SpielzugSheet
        onClose={() => undefined}
        onPick={() => undefined}
        onPlay={() => undefined}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "More entries" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Game phase" }),
    ).toBeInTheDocument();
  });
});
