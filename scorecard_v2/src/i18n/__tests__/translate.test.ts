import { describe, expect, it, vi } from "vitest";
import { getI18n } from "react-i18next";

import { activeLocale, t } from "../translate";

vi.mock("react-i18next", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-i18next")>();
  return { ...actual, getI18n: vi.fn(actual.getI18n) };
});

describe("t", () => {
  it("returns the key before an i18n instance exists", () => {
    // react-i18next types getI18n as always returning an instance, but it
    // returns undefined until the app initializes i18n; exercise that fallback.
    vi.mocked(getI18n).mockReturnValueOnce(
      undefined as unknown as ReturnType<typeof getI18n>,
    );

    expect(t("ui:shell.back")).toBe("ui:shell.back");
  });

  it("translates without options", () => {
    expect(t("ui:shell.back")).toBe("Zurück");
  });

  it("interpolates options", () => {
    expect(t("ui:shell.clock", { time: "13:30" })).toBe("13:30 Uhr");
  });
});

describe("activeLocale", () => {
  it("falls back to German before an instance exists", () => {
    vi.mocked(getI18n).mockReturnValueOnce(
      undefined as unknown as ReturnType<typeof getI18n>,
    );

    expect(activeLocale()).toBe("de-DE");
  });

  it("falls back to German for an unsupported language", async () => {
    await getI18n()?.changeLanguage("fr");
    try {
      expect(activeLocale()).toBe("de-DE");
    } finally {
      await getI18n()?.changeLanguage("de");
    }
  });

  it("follows the active language and falls back to German", async () => {
    expect(activeLocale()).toBe("de-DE");
    await getI18n()?.changeLanguage("en");
    try {
      expect(activeLocale()).toBe("en-GB");
    } finally {
      await getI18n()?.changeLanguage("de");
    }
  });
});
