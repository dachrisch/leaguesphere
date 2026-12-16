import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ResultCardButton } from "../components/ResultCardButton";

const gameId = 7;
const cardUrl = () =>
  `${window.location.origin}/liveticker/v2/result-card/${gameId}.png`;

const pngResponse = () => ({
  ok: true,
  blob: async () => new Blob(["png"], { type: "image/png" }),
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function clickButton() {
  render(<ResultCardButton gameId={gameId} />);
  await userEvent.click(
    screen.getByRole("button", { name: "Ergebnis-Karte teilen" }),
  );
}

describe("ResultCardButton", () => {
  it("shares the PNG itself when the browser can share files", async () => {
    const share = vi.fn(async () => undefined);
    const canShare = vi.fn(() => true);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare,
      share,
      clipboard: { writeText: vi.fn() },
    });
    const open = vi.fn();
    vi.stubGlobal("open", open);

    await clickButton();

    expect(canShare).toHaveBeenCalled();
    expect(share).toHaveBeenCalledTimes(1);
    const [payload] = share.mock.calls[0] as unknown as [
      { files: File[]; title: string },
    ];
    expect(payload.files[0].name).toBe(`ergebnis-karte-${gameId}.png`);
    expect(payload.files[0].type).toBe("image/png");
    expect(open).not.toHaveBeenCalled();
  });

  it("opens the card and copies its URL when file sharing is unavailable", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const open = vi.fn();
    vi.stubGlobal("open", open);

    await clickButton();

    expect(open).toHaveBeenCalledWith(cardUrl(), "_blank", "noopener");
    expect(writeText).toHaveBeenCalledWith(cardUrl());
    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
  });

  it("does not share a file the browser refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => false),
      share: vi.fn(async () => undefined),
      clipboard: { writeText: vi.fn(async () => undefined) },
    });
    vi.stubGlobal("open", vi.fn());

    await clickButton();

    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
  });

  it("stays quiet when the share sheet is dismissed", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => true),
      share: vi.fn(async () => {
        throw new DOMException("aborted", "AbortError");
      }),
      clipboard: { writeText: vi.fn() },
    });
    const open = vi.fn();
    vi.stubGlobal("open", open);

    await clickButton();

    expect(open).not.toHaveBeenCalled();
    expect(screen.queryByText("Link kopiert")).not.toBeInTheDocument();
  });

  it("falls back when the native share fails", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      canShare: vi.fn(() => true),
      share: vi.fn(async () => {
        throw new Error("not supported");
      }),
      clipboard: { writeText },
    });
    vi.stubGlobal("open", vi.fn());

    await clickButton();

    expect(writeText).toHaveBeenCalledWith(cardUrl());
    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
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
    vi.stubGlobal("open", vi.fn());

    await clickButton();

    expect(writeText).toHaveBeenCalledWith(cardUrl());
  });

  it("falls back when the card endpoint answers an error", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false })));
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    vi.stubGlobal("open", vi.fn());

    await clickButton();

    expect(writeText).toHaveBeenCalledWith(cardUrl());
  });

  it("copies through execCommand when the clipboard is blocked", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    vi.stubGlobal("open", vi.fn());
    const execCommand = vi.fn(() => true);
    const original = document.execCommand;
    document.execCommand = execCommand;

    await clickButton();

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(await screen.findByText("Link kopiert")).toBeInTheDocument();
    document.execCommand = original;
  });

  it("reports when neither sharing nor copying works", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => pngResponse()));
    vi.stubGlobal("navigator", {
      clipboard: {
        writeText: vi.fn(async () => {
          throw new Error("blocked");
        }),
      },
    });
    vi.stubGlobal("open", vi.fn());
    const original = document.execCommand;
    document.execCommand = vi.fn(() => false);

    await clickButton();

    expect(
      await screen.findByText("Teilen fehlgeschlagen"),
    ).toBeInTheDocument();
    document.execCommand = original;
  });
});
