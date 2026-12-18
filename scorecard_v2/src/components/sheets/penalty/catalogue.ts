import type { GameLogEventInput, Penalty } from "../../../api/types";
import type { PenaltyNextDown } from "../../../app/drive";
import type { LogRow } from "../../EventLog";
import { LABEL, WIRE } from "../../../app/vocabulary";
import { t } from "../../../i18n/translate";

/**
 * The penalty catalogue's pure parts: ordering and search, the defaults a
 * penalty implies, the UNV history and the write. `PenaltySheet`
 * re-exports them.
 */

/** How many penalties the collapsed list shows — v1's suggestion-box limit. */
export const PENALTY_PAGE = 5;

/** The most common penalties keep their configured order at the top. */
export function orderPenalties(
  penalties: Penalty[],
  search: string,
): Penalty[] {
  const matches = filterPenalties(penalties, search);
  if (search.trim() !== "") {
    return [...matches].sort(byName);
  }
  const head = matches.slice(0, PENALTY_PAGE);
  const tail = matches.slice(PENALTY_PAGE).sort(byName);
  return [...head, ...tail];
}

function byName(left: Penalty, right: Penalty): number {
  return left.name.localeCompare(right.name, "de", { sensitivity: "base" });
}

/** Lower-case, no diacritics, no spaces or punctuation. */
function normalised(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

/**
 * Case-insensitive substring match on the penalty name.
 *
 * v1 matched character-by-character with `.*` between them, which turned a
 * single letter into "every penalty containing it somewhere" and made the
 * result depend on the order of the characters. A plain substring is what the
 * official means when they type part of the name. The comparison ignores
 * case, diacritics, spaces and punctuation, so `il kon de` and `il-kon-de`
 * both equal `ilkonde`.
 */
export function filterPenalties(
  penalties: Penalty[],
  search: string,
): Penalty[] {
  const needle = normalised(search);
  if (needle === "") {
    return penalties;
  }
  // The German name is the primary label, but an official also knows the
  // short code (FST, UNV) and often the English name. All of them are the
  // same search index; nothing here decides what is shown.
  return penalties.filter((penalty) => {
    const haystack = [
      penalty.name,
      penalty.short,
      penalty.name_en,
      penalty.code,
      ...(penalty.aliases ?? []),
    ]
      .filter((value): value is string => typeof value === "string")
      .map(normalised)
      .join(" ");
    return haystack.includes(needle);
  });
}

/**
 * The team a penalty is charged to: the opponent when
 * `isPenaltyAgainstOpponent` says the defense committed it, otherwise the
 * possessing team.
 *
 * The flag only supplies the **default**; the official can charge either team
 * afterwards. Nothing re-derives the team from the flag after that.
 */
export function penaltyTeam(
  penalty: Penalty | null,
  teamName: string,
  opponentName: string,
): string | null {
  if (penalty === null) {
    return null;
  }
  return penalty.isPenaltyAgainstOpponent ? opponentName : teamName;
}

/**
 * The yardage the catalogue's `subtext` suggests, signed from the offence's
 * view. A defense penalty gains yards (`BS/1st 10` → +10); an offence penalty
 * loses them (`SF/LoD 5` → -5). No number means no spot change.
 */
export function penaltyYardage(penalty: Penalty): number {
  const magnitude = yardageMagnitude(penalty);
  if (magnitude === 0) {
    return 0;
  }
  return penalty.isPenaltyAgainstOpponent ? magnitude : -magnitude;
}

/**
 * The distance the catalogue suggests, in yards.
 *
 * The definition carries it (`yards`) - including `0` for a foul that only
 * costs a down. An older server has only `subtext`, so the parse stays as the
 * fallback and the sheet behaves exactly as before against it.
 */
function yardageMagnitude(penalty: Penalty): number {
  if (typeof penalty.yards === "number" && Number.isFinite(penalty.yards)) {
    return Math.abs(penalty.yards);
  }
  const match = /(\d+)(?!st)/.exec(penalty.subtext);
  return match === null ? 0 : Number(match[1]);
}

/** The down rule the definition (or, on an older server, `subtext`) gives. */
export function penaltyNextDown(penalty: Penalty): PenaltyNextDown {
  if (penalty.down === "first") {
    return "first_down";
  }
  if (penalty.down === "loss") {
    return "loss_of_down";
  }
  if (penalty.down === "repeat") {
    return "repeat";
  }
  const text = penalty.subtext.toLowerCase();
  if (/\b1st\b/.test(text)) {
    return "first_down";
  }
  if (text.includes("lod")) {
    return "loss_of_down";
  }
  return "repeat";
}

/**
 * What the entry needs beyond the penalty itself.
 *
 * A disqualification (`subtext`/name) must name the player. Unsportsmanlike
 * conduct tracks the numbers as free text because one call can name several
 * people; two UNV against the same number disqualify that person.
 */
export type PenaltyKind = "normal" | "unsportsmanlike" | "disqualification";

export function penaltyKind(penalty: Penalty): PenaltyKind {
  const text = `${penalty.name} ${penalty.subtext}`.toLowerCase();
  if (text.includes("disqualif")) {
    return "disqualification";
  }
  if (text.includes("unsportliches verhalten") && !text.includes("grob")) {
    return "unsportsmanlike";
  }
  return "normal";
}

/** One recorded UNV, as the sheet shows it before the next call. */
export interface UnsportsmanlikeRecord {
  team: string | null;
  half: number;
  /** The free text exactly as entered, or the old single jersey. */
  text: string;
  numbers: number[];
}

/** Every two-digit number in a free-text UNV note, unique and in order. */
export function numbersFromText(text: string): number[] {
  const numbers: number[] = [];
  for (const match of text.matchAll(/\d+/g)) {
    const number = Number(match[0]);
    if (number >= 0 && number <= 99 && !numbers.includes(number)) {
      numbers.push(number);
    }
  }
  return numbers;
}

function isUnsportsmanlikeName(name: string | null): boolean {
  if (name === null) {
    return false;
  }
  const text = name.toLowerCase();
  return text.includes("unsportliches verhalten") && !text.includes("grob");
}

/**
 * A `Strafe` row as one UNV record, or `null` for every other row.
 *
 * The old app stored a single `player`; newer rows carry the free text in
 * `payload.unsportsmanlike`. Reading both keeps a game that was started on the
 * previous build usable after the update.
 */
export function unsportsmanlikeRecord(row: LogRow): UnsportsmanlikeRecord | null {
  if (row.isDeleted || row.event !== WIRE.penalty || !isUnsportsmanlikeName(row.input)) {
    return null;
  }
  const raw = row.payload?.unsportsmanlike;
  const text =
    typeof raw === "string"
      ? raw.trim()
      : row.player === null
        ? ""
        : String(row.player);
  return {
    team: row.team,
    half: row.half,
    text,
    numbers: numbersFromText(text),
  };
}

/**
 * Payload of one penalty: the event name is always `Strafe`, the picked
 * penalty travels as `input`, and the jersey is optional ("ganzes Team").
 *
 * `yardage` is signed from the offence's view and `nextDown` is one of
 * `repeat`, `first_down` or `loss_of_down`; the drive engine reads both.
 * `unsportsmanlike` is the optional free-text number list of one UNV entry.
 */
export function penaltyEvent(
  name: string,
  jersey: number | null,
  yardage: number,
  nextDown: PenaltyNextDown,
  unsportsmanlike = "",
): GameLogEventInput {
  const event: GameLogEventInput = {
    name: WIRE.penalty,
    input: name,
    payload: { yardage, nextDown },
  };
  const note = unsportsmanlike.trim();
  if (note !== "") {
    (event.payload as Record<string, unknown>).unsportsmanlike = note;
  }
  if (jersey !== null) {
    event.player = jersey;
  }
  return event;
}

export function nextDownLabel(value: PenaltyNextDown): string {
  if (value === "first_down") {
    return LABEL.first_down;
  }
  if (value === "loss_of_down") {
    return t("ui:penalty.nextDown.lossOfDown");
  }
  return t("ui:penalty.nextDown.repeat");
}

/**
 * The down labels as a record for `PenaltySheet`; the getters translate when a
 * label is read, because `t()` needs the active instance (module load is too
 * early: the bundle initialises i18n after its imports).
 */
export const NEXT_DOWN_LABELS: Record<PenaltyNextDown, string> = {
  get repeat() {
    return nextDownLabel("repeat");
  },
  get first_down() {
    return nextDownLabel("first_down");
  },
  get loss_of_down() {
    return nextDownLabel("loss_of_down");
  },
};
