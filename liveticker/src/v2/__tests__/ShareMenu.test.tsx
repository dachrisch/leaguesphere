import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ShareMenu } from "../components/ShareMenu";
import { game } from "./fixture";

const gameId = game.gameId;
const cardUrl = () =>
  `${window.location.origin}/liveticker/v2/result-card/${gameId}.png`;
const gameLink = () =>
  `${window.location.origin}/liveticker/v2/gameday/2/game/1/`;

const pngResponse = () => ({
  ok: true,
  blob: async () => new Blob(["png"], { type: "image/png" }),
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState({}, "", "/");
});

async function openMenu() {
  render(<ShareMenu game={game} />);
  const trigger = screen.getByRole("button", { name: "Ticker teilen" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  return trigger;
}

async function clickEntry(name: string) {
  const trigger = await openMenu();
  await userEvent.click(screen.getByRole("button", { name }));
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveFocus();
}

describe("ShareMenu", () => {
  it("offers share link, share result image and a real open-image link", async () => {
    await openMenu();

    expect(
      screen.getByRole("button", { name: "Link teilen" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Ergebnis-Karte teilen" }),
    ).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Ergebnis-Karte öffnen" });
    expect(link).toHaveAttribute("href", cardUrl());
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener");
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("keeps one live status region mounted after the menu closes", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await clickEntry("Link teilen");

    const statuses = screen.getAllByRole("status");
    expect(statuses).toHaveLength(1);
    expect(statuses[0]).toHaveTextContent("Link kopiert");
    expect(screen.queryByRole("button", { name: "Link teilen" })).toBeNull();
  });

  it("shares the game deep link through the Web Share API", async () => {
    window.history.replaceState({}, "", "/liveticker/v2/gameday/2/game/1/");
    const share = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { share, clipboard: { writeText: vi.fn() } });

    await clickEntry("Link teilen");

    expect(share).toHaveBeenCalledTimes(1);
    expect(share).toHaveBeenCalledWith({
      title: "Walldorf Wanderers – Düsseldorf Firecats · Liveticker",
      url: gameLink(),
    });
    expect(screen.getByRole("status")).toHaveTextContent("Geteilt");
  });

  it("falls back to copying the game link when Web Share is unavailable", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await clickEntry("Link teilen");

    expect(writeText).toHaveBeenCalledWith(gameLink());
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

    await clickEntry("Link teilen");

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
    document.execCommand = original;
  });

  it("falls back to copying when the native share fails", async () => {
    const share = vi.fn(async () => {
      throw new Error("not supported");
    });
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { share, clipboard: { writeText } });

    await clickEntry("Link teilen");

    expect(writeText).toHaveBeenCalledWith(gameLink());
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
  });

  it("stays quiet when the link share sheet is dismissed", async () => {
    const writeText = vi.fn();
    vi.stubGlobal("navigator", {
      share: vi.fn(async () => {
        throw new DOMException("aborted", "AbortError");
      }),
      clipboard: { writeText },
    });

    await clickEntry("Link teilen");

    expect(writeText).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("reports when neither link sharing nor copying works", async () => {
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    const original = document.execCommand;
    document.execCommand = vi.fn(() => false);

    await clickEntry("Link teilen");

    expect(screen.getByRole("status")).toHaveTextContent(
      "Teilen fehlgeschlagen",
    );
    document.execCommand = original;
  });

  it("shares the PNG itself when the browser can share files", async () => {
    const share = vi.fn(async () => undefined);
    const canShare = vi.fn(() => true);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare,
      share,
      clipboard: { writeText: vi.fn() },
    });

    await clickEntry("Ergebnis-Karte teilen");

    expect(canShare).toHaveBeenCalled();
    expect(share).toHaveBeenCalledTimes(1);
    const [payload] = share.mock.calls[0] as unknown as [
      { files: File[]; title: string },
    ];
    expect(payload.files[0].name).toBe(`ergebnis-karte-${gameId}.png`);
    expect(payload.files[0].type).toBe("image/png");
    expect(payload.title).toBe("Ergebnis-Karte · Liveticker");
    expect(screen.getByRole("status")).toHaveTextContent("Geteilt");
  });

  it("copies the card URL when file sharing is unavailable", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await clickEntry("Ergebnis-Karte teilen");

    expect(writeText).toHaveBeenCalledWith(cardUrl());
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
  });

  it("does not share a file the browser refuses", async () => {
    const share = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => false),
      share,
      clipboard: { writeText: vi.fn(async () => undefined) },
    });

    await clickEntry("Ergebnis-Karte teilen");

    expect(share).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
  });

  it("stays quiet when the image share sheet is dismissed", async () => {
    const writeText = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => true),
      share: vi.fn(async () => {
        throw new DOMException("aborted", "AbortError");
      }),
      clipboard: { writeText },
    });

    await clickEntry("Ergebnis-Karte teilen");

    expect(writeText).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("falls back to copying when the image native share fails", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => true),
      share: vi.fn(async () => {
        throw new Error("not supported");
      }),
      clipboard: { writeText },
    });

    await clickEntry("Ergebnis-Karte teilen");

    expect(writeText).toHaveBeenCalledWith(cardUrl());
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
  });

  it("falls back when the card cannot be fetched", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("offline");
      }),
    );
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await clickEntry("Ergebnis-Karte teilen");

    expect(writeText).toHaveBeenCalledWith(cardUrl());
  });

  it("falls back when the card endpoint answers an error", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false })));
    vi.stubGlobal("navigator", { clipboard: { writeText } });

    await clickEntry("Ergebnis-Karte teilen");

    expect(writeText).toHaveBeenCalledWith(cardUrl());
  });

  it("copies the card URL through execCommand when the clipboard is blocked", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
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

    await clickEntry("Ergebnis-Karte teilen");

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(screen.getByRole("status")).toHaveTextContent("Link kopiert");
    document.execCommand = original;
  });

  it("reports when neither image sharing nor copying works", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    const original = document.execCommand;
    document.execCommand = vi.fn(() => false);

    await clickEntry("Ergebnis-Karte teilen");

    expect(screen.getByRole("status")).toHaveTextContent(
      "Teilen fehlgeschlagen",
    );
    document.execCommand = original;
  });

  it("clears the feedback after 2.5s while the live region stays mounted", async () => {
    vi.useFakeTimers();
    try {
      const writeText = vi.fn(async () => undefined);
      vi.stubGlobal("navigator", { clipboard: { writeText } });
      render(<ShareMenu game={game} />);
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Ticker teilen" }));
      });
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Link teilen" }));
      });

      const status = screen.getByRole("status");
      expect(status).toHaveTextContent("Link kopiert");

      act(() => {
        vi.advanceTimersByTime(2500);
      });

      expect(status).toBeInTheDocument();
      expect(status).toHaveTextContent("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("changes the live region text when the same link is copied twice", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const trigger = await openMenu();

    await userEvent.click(screen.getByRole("button", { name: "Link teilen" }));
    const status = screen.getByRole("status");
    const first = status.textContent;
    expect(first?.replace(/\u200B/g, "")).toBe("Link kopiert");

    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole("button", { name: "Link teilen" }));
    const second = status.textContent;

    expect(second?.replace(/\u200B/g, "")).toBe("Link kopiert");
    expect(second).not.toBe(first);
  });
});
