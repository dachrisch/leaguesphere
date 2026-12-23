import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CalendarButton } from "../components/CalendarButton";

const URL = "https://leaguesphere.app/liveticker/calendar/gameday/2.ics";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function openMenu() {
  render(<CalendarButton url={URL} />);
  const trigger = screen.getByRole("button", { name: "Kalender abonnieren" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  return trigger;
}

describe("CalendarButton", () => {
  it("offers subscribe, copy and the phone hint in one popover", async () => {
    const trigger = await openMenu();

    expect(trigger).toHaveTextContent("Kalender");
    expect(
      screen.getByRole("link", { name: "Kalender abonnieren" }),
    ).toHaveAttribute("href", URL);
    expect(
      screen.getByRole("button", { name: "Link kopieren" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Im Handy-Kalender „Abonnieren“ wählen und den Link einfügen.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("closes after choosing an action and returns focus to the trigger", async () => {
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn(async () => undefined) } });
    const trigger = await openMenu();

    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("copies the subscription URL", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(writeText).toHaveBeenCalledWith(URL);
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
  });

  it("falls back to execCommand when the clipboard is blocked", async () => {
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    const execCommand = vi.fn(() => true);
    const original = document.execCommand;
    document.execCommand = execCommand;

    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
    document.execCommand = original;
  });

  it("reports when copying is not possible at all", async () => {
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    const original = document.execCommand;
    document.execCommand = vi.fn(() => false);

    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(screen.getByRole("status")).toHaveTextContent(
      "Kopieren fehlgeschlagen",
    );
    document.execCommand = original;
  });
});
