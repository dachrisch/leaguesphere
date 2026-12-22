import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CALENDAR_HINT, CalendarButton } from "../components/CalendarButton";

const URL = "https://leaguesphere.app/liveticker/calendar/gameday/2.ics";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CalendarButton", () => {
  it("links to the feed and explains where to paste it", () => {
    render(<CalendarButton url={URL} />);

    const link = screen.getByRole("link", { name: "Kalender abonnieren" });
    expect(link).toHaveAttribute("href", URL);
    expect(screen.getByText(CALENDAR_HINT)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Link kopieren" }),
    ).toBeInTheDocument();
  });

  it("uses an explicit label for the link", () => {
    render(<CalendarButton url={URL} label="Eigener Kalender" />);

    expect(
      screen.getByRole("link", { name: "Eigener Kalender" }),
    ).toHaveAttribute("href", URL);
  });

  it("can omit the hint", () => {
    render(<CalendarButton url={URL} hint={false} />);

    expect(screen.queryByText(CALENDAR_HINT)).not.toBeInTheDocument();
  });

  it("copies the subscription URL", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    render(<CalendarButton url={URL} />);
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(writeText).toHaveBeenCalledWith(URL);
    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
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

    render(<CalendarButton url={URL} />);
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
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

    render(<CalendarButton url={URL} />);
    await userEvent.click(screen.getByRole("button", { name: "Link kopieren" }));

    expect(
      await screen.findByText("Kopieren fehlgeschlagen"),
    ).toBeInTheDocument();
    document.execCommand = original;
  });

  it("renders the icon form as a single labelled link", () => {
    render(<CalendarButton url={URL} variant="icon" />);

    expect(screen.getByRole("link", { name: "Kalender abonnieren" })).toHaveAttribute(
      "href",
      URL,
    );
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText(CALENDAR_HINT)).not.toBeInTheDocument();
    expect(document.querySelector(".lt-calendar-glyph")).not.toBeNull();
  });
});
