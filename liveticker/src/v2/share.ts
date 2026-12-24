import { copyText } from "./clipboard";
import { teamDisplayName } from "./format";
import type { Game } from "./types";
import { resultCardUrl, tickerPath } from "./urlState";

export type ShareOutcome = "shared" | "copied" | "failed" | "cancelled";

export function gameLink(game: Game | null): string {
  return game
    ? window.location.origin +
        tickerPath({ gameday: game.gameday.id, gameId: game.gameId })
    : window.location.origin + window.location.pathname;
}

export function gameShareTitle(game: Game | null, fallback: string): string {
  return game
    ? `${teamDisplayName(game.home)} – ${teamDisplayName(game.away)} · ${fallback}`
    : fallback;
}

function isAbort(reason: unknown): boolean {
  return reason instanceof DOMException && reason.name === "AbortError";
}

/** Share a game deep link (or an explicit URL / the current page), copying when sharing fails. */
export async function shareLink(
  game: Game | null,
  title: string,
  explicitUrl?: string,
): Promise<ShareOutcome> {
  const url = explicitUrl ?? gameLink(game);
  if (navigator.share) {
    try {
      await navigator.share({ title, url });
      return "shared";
    } catch (reason) {
      if (isAbort(reason)) return "cancelled";
    }
  }
  return (await copyText(url)) ? "copied" : "failed";
}

/** Fetch the card so the share sheet can attach the actual image. */
async function loadCardFile(url: string, gameId: number): Promise<File | null> {
  try {
    const response = await fetch(url);
    if (!response.ok) return null;
    const blob = await response.blob();
    return new File([blob], `ergebnis-karte-${gameId}.png`, {
      type: "image/png",
    });
  } catch {
    return null;
  }
}

/** Share the result PNG, falling back to copying its URL. */
export async function shareResultImage(
  gameId: number,
  title: string,
): Promise<ShareOutcome> {
  const url = resultCardUrl(gameId);
  const file = await loadCardFile(url, gameId);
  if (file !== null && navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title });
      return "shared";
    } catch (reason) {
      if (isAbort(reason)) return "cancelled";
    }
  }
  return (await copyText(url)) ? "copied" : "failed";
}
