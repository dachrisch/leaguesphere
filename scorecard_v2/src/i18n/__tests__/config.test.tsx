import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import AppHeader from "../../components/AppHeader";
import i18n from "../testConfig";

afterEach(async () => {
  await i18n.changeLanguage("de");
});

describe("scorecard_v2 i18n", () => {
  it("renders the shell in English and keeps <html lang> in step", async () => {
    await i18n.changeLanguage("en");

    render(<AppHeader onBack={() => undefined} title="Title" />);

    expect(screen.getByRole("button", { name: "Back" })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
  });

  it("stays German by default", async () => {
    render(<AppHeader onBack={() => undefined} title="Title" />);

    expect(screen.getByRole("button", { name: "Zurück" })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("de");
  });
});
