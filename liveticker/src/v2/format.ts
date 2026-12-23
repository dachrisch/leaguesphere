import { getI18n } from "react-i18next";

import { activeLocale } from "../i18n/locale";
import type { Team } from "./types";

export { activeLocale };

/** The resolved fan-facing team name, with legacy fallbacks for old payloads. */
export function teamDisplayName(
  team: Pick<Team, "display_name" | "name" | "full_name">,
): string {
  return team.display_name?.trim() || team.full_name || team.name;
}

/** Former names of the current-season hint, or "" when there are none. */
export function teamFormerly(
  team: Pick<Team, "formerly">,
): string {
  return team.formerly?.trim() || "";
}

const TIME_ONLY = /^\d{2}:\d{2}$/;

function t(key: string, values?: Record<string, unknown>): string {
  const i18n = getI18n();
  if (!i18n) return key; // pragma: no branch -- i18n is initialized before any render
  return values ? i18n.t(key, values) : i18n.t(key);
}

export function formatClock(value: string | null): string {
  if (!value) return "—";
  if (TIME_ONLY.test(value)) return value;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString(activeLocale(), {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

const BERLIN = "Europe/Berlin";

export function formatBerlinClock(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(activeLocale(), {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: BERLIN,
  }).format(date);
}

export function formatBerlinDate(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(activeLocale(), {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: BERLIN,
  }).format(date);
}

const wordsOf = (value: string): string[] =>
  value.trim().split(/\s+/).filter(Boolean);

const firstTwo = (value: string): string =>
  value.slice(0, 2).toLocaleUpperCase(activeLocale());

function initialsFor(words: string[]): string {
  if (words.length === 0) return "?";
  const last = words[words.length - 1];
  if (last.length >= 2) return firstTwo(last);
  return firstTwo(words.map((word) => word[0]).join(""));
}

/**
 * Two-letter badges from the words that tell the teams apart: a shared prefix
 * ("Demo Wolves" / "Demo Eagles") is skipped, otherwise the last word wins.
 */
export function teamBadges(
  homeName: string,
  awayName: string,
): { home: string; away: string } {
  const homeWords = wordsOf(homeName);
  const awayWords = wordsOf(awayName);
  let prefix = 0;
  while (
    prefix < homeWords.length &&
    prefix < awayWords.length &&
    homeWords[prefix].toLocaleLowerCase(activeLocale()) ===
      awayWords[prefix].toLocaleLowerCase(activeLocale())
  ) {
    prefix += 1;
  }
  const homeDistinct = homeWords.slice(prefix);
  const awayDistinct = awayWords.slice(prefix);
  let home = initialsFor(homeDistinct.length > 0 ? homeDistinct : homeWords);
  let away = initialsFor(awayDistinct.length > 0 ? awayDistinct : awayWords);
  if (home === away) {
    home = initialsFor(homeWords);
    away = initialsFor(awayWords);
  }
  if (home === away) {
    const extra = (awayWords[awayWords.length - 1] ?? "X").slice(2, 3) || "X";
    away = firstTwo(`${away.slice(0, 1)}${extra}`);
  }
  return { home, away };
}

/** The shortest useful team name for a chip: its distinctive last word. */
export function shortTeamName(name: string): string {
  const words = wordsOf(name);
  return words.length > 0 ? words[words.length - 1] : name;
}

export function statusLabel(status: string): string {
  // The status values are API data and stay untranslated; only the labels.
  if (status === "1. Halbzeit") return t("ui:status.firstHalf");
  if (status === "2. Halbzeit") return t("ui:status.secondHalf");
  if (status === "beendet") return t("ui:status.final");
  return status || t("ui:status.scheduled");
}

export function halftimeLabel(
  home: { fh: number | null; sh: number | null },
  away: { fh: number | null; sh: number | null },
  status: string,
): string {
  const parts: string[] = [];
  if (home.fh !== null || away.fh !== null) {
    parts.push(
      t("ui:halves.first", { home: home.fh ?? "–", away: away.fh ?? "–" }),
    );
  }
  const secondHalfStarted = status === "2. Halbzeit" || status === "beendet";
  if (secondHalfStarted && (home.sh !== null || away.sh !== null)) {
    parts.push(
      t("ui:halves.second", { home: home.sh ?? "–", away: away.sh ?? "–" }),
    );
  }
  return parts.join(" · ");
}
