import type { GameLogEventInput } from "../../../api/types";
import { t } from "../../../i18n/translate";
import { interceptionEvent } from "../SeriesSheet";
import { yardsText } from "../yards";
import { LABEL, WIRE } from "../../../app/vocabulary";

/**
 * The play wizard's pure parts: the play types and results, the events a
 * play writes and the steps the wizard walks. `PlaySheet` re-exports them.
 */

/** The three scrimmage plays the scorecard records. */
export type PlayType = "pass" | "run" | "sack";

/** What the play produced; the wizard's second step. */
export type PlayResult =
  | "gain"
  | "incomplete"
  | "sack"
  | "touchdown"
  | "safety"
  | "interception";

export const TITLES: Record<PlayType, string> = {
  pass: LABEL.pass,
  run: LABEL.run,
  sack: LABEL.sack,
};

/** The row name of each play type; an incomplete pass has its own. */
const PLAY_WIRES: Record<PlayType, string> = {
  pass: WIRE.pass,
  run: WIRE.run,
  sack: WIRE.sack,
};

/** The row name the event store projects for one play. */
export function playName(type: PlayType, complete: boolean): string {
  if (type === "pass") {
    return complete ? WIRE.pass : WIRE.pass_incomplete;
  }
  return PLAY_WIRES[type];
}

/**
 * The visible text of a play, built once here and sent as the event's `input`
 * so the optimistic row and the server's projection read the same.
 */
export function playInput({
  type,
  complete,
  yards,
  qb,
  defender = null,
  deflection = false,
}: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  defender?: number | null;
  deflection?: boolean;
}): string {
  const parts: string[] = [];
  if (type === "sack") {
    parts.push(yardsText(yards, { loss: true }));
  } else if (type !== "pass" || complete) {
    parts.push(yardsText(yards));
  }
  if (type === "pass" && qb !== null) {
    parts.push(t("ui:play.input.qb", { number: qb }));
  }
  if (defender !== null && type !== "sack") {
    parts.push(
      deflection
        ? t("ui:play.input.deflection", { number: defender })
        : t("ui:play.input.tackle", { number: defender }),
    );
  }
  return parts.join(" · ");
}

/**
 * One play as the event store takes it.
 *
 * `player` is the jersey the play belongs to (receiver, runner, sacked
 * quarterback). `payload` carries the structured record for the statistics
 * that come later: `yards` **signed** (a sack is a loss), `qb` for a pass and
 * `complete` for a pass. `input` is the text the log and the ticker show.
 */
export function playEvent({
  type,
  complete,
  yards,
  qb,
  player,
  defender = null,
  deflection = false,
}: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  player: number | null;
  defender?: number | null;
  deflection?: boolean;
}): GameLogEventInput {
  const payload: Record<string, unknown> = {
    yards: type === "sack" ? -Math.abs(yards) : yards,
  };
  if (type === "pass") {
    payload.complete = complete;
    if (qb !== null) {
      payload.qb = qb;
    }
  }
  if (defender !== null && type !== "sack") {
    // The defender is the *other* team's player; the play's `player` stays the
    // offense's. Both are jersey numbers, the side comes from the event.
    payload.defense = deflection
      ? { player: defender, deflection: true }
      : { player: defender };
  }
  const event: GameLogEventInput = {
    name: playName(type, complete),
    input: playInput({ type, complete, yards, qb, defender, deflection }),
    payload,
  };
  if (player !== null) {
    event.player = player;
  }
  return event;
}

/** An interception as the result of a play, with its return details. */
export interface PlayInterception {
  /** Where the return ended (own-goal-based 0–50), or `null` for a touchback. */
  deadBall: number | null;
  /** Return yards, statistics only. */
  returnYards: number | null;
  /** The defender carried it back for a touchdown. */
  pickSix: boolean;
}

/**
 * The events of one play: the play itself and, when it scored or changed
 * hands, its result row.
 *
 * The touchdown is the **result of the play entry**, not a separate step
 * (meeting 2026-11-05, 53:05). Both rows go in one submission, so they share
 * one `TeamLog.sequence`. A safety and an interception are credited to the
 * **defence**, so they carry `payload.defense: true`; the screen writes them
 * for the opponent (the play itself stays with the offence). A pick six adds
 * the defending team's touchdown.
 *
 * A touchdown counts without a number (IFAF R 8-1-1: the points are the
 * team's, the jersey is detail) — the row then simply names nobody.
 */
export function playEvents(options: {
  type: PlayType;
  complete: boolean;
  yards: number;
  qb: number | null;
  player: number | null;
  defender?: number | null;
  deflection?: boolean;
  touchdown?: boolean;
  safety?: boolean;
  interception?: PlayInterception | null;
}): GameLogEventInput[] {
  const play = playEvent(options);
  if (options.interception !== undefined && options.interception !== null) {
    const { deadBall, returnYards, pickSix } = options.interception;
    const interception = interceptionEvent(
      options.defender ?? null,
      deadBall,
      returnYards,
    );
    interception.payload = {
      ...(interception.payload ?? {}),
      defense: true,
    };
    const events = [play, interception];
    if (pickSix) {
      events.push({
        name: WIRE.touchdown,
        ...(options.defender === null || options.defender === undefined
          ? {}
          : { player: options.defender }),
        payload: { defense: true },
      });
    }
    return events;
  }
  if (options.safety === true) {
    return [play, { name: WIRE.safety2, payload: { defense: true } }];
  }
  if (options.touchdown !== true) {
    return [play];
  }
  return [
    play,
    options.player === null
      ? { name: WIRE.touchdown }
      : { name: WIRE.touchdown, player: options.player },
  ];
}

/** The results a play type can produce, in the wizard's order. */
export function resultOptions(type: PlayType): {
  value: PlayResult;
  label: string;
}[] {
  if (type === "pass") {
    return [
      { value: "gain", label: t("ui:play.result.complete") },
      { value: "incomplete", label: t("ui:play.result.incomplete") },
      { value: "sack", label: LABEL.sack },
      { value: "touchdown", label: LABEL.touchdown },
      { value: "safety", label: t("ui:play.result.safety") },
      { value: "interception", label: LABEL.interception },
    ];
  }
  if (type === "run") {
    return [
      { value: "gain", label: t("ui:play.result.gain") },
      { value: "sack", label: LABEL.sack },
      { value: "touchdown", label: LABEL.touchdown },
      { value: "safety", label: t("ui:play.result.safety") },
    ];
  }
  return [
    { value: "gain", label: LABEL.sack },
    { value: "safety", label: t("ui:play.result.safety") },
  ];
}

/**
 * The result step's rows: what the play was first, how it scored or ended
 * second (field report 2026-11-18). Six results in one grid made the operator
 * read every label; two short rows fit a phone and keep each tile a full touch
 * target. The scoring result spells out "Touchdown" instead of the scoreboard's
 * "TD": the field report 2026-12-01 read the abbreviation as a different play.
 */
export function resultRows(type: PlayType): {
  value: PlayResult;
  label: string;
}[][] {
  if (type === "pass") {
    return [
      [
        { value: "gain", label: t("ui:play.result.complete") },
        { value: "incomplete", label: t("ui:play.result.incomplete") },
        { value: "interception", label: LABEL.interception },
      ],
      [
        { value: "touchdown", label: LABEL.touchdown },
        { value: "safety", label: t("ui:play.result.safety") },
        { value: "sack", label: LABEL.sack },
      ],
    ];
  }
  if (type === "run") {
    return [
      [
        { value: "gain", label: t("ui:play.result.gain") },
        { value: "sack", label: LABEL.sack },
      ],
      [
        { value: "touchdown", label: LABEL.touchdown },
        { value: "safety", label: t("ui:play.result.safety") },
      ],
    ];
  }
  return [
    [
      { value: "gain", label: LABEL.sack },
      { value: "safety", label: t("ui:play.result.safety") },
    ],
  ];
}

/** One step of the wizard; sections that do not apply are skipped. */
type Step =
  | "result"
  | "distance"
  | "qb"
  | "qbplayer"
  | "player"
  | "defender"
  | "interception";

export function stepsFor(type: PlayType, result: PlayResult): Step[] {
  // The type is chosen by the tile that opened the wizard (Pass/Run), so the
  // first step is the result. A sack is one of those results, not a type.
  const steps: Step[] = ["result"];
  if (result === "sack") {
    // A sack is a loss behind the line; the sacked passer is the only jersey.
    steps.push("player", "distance");
    return steps;
  }
  if (result === "interception") {
    // The defender's sheet follows; the passer is the only jersey still asked.
    if (type === "pass") {
      steps.push("qb");
    }
    steps.push("interception");
    return steps;
  }
  if (type === "pass") {
    // The quarterback is the same person in 95% of the passes, so the passer
    // and the receiver share one step instead of a second "Weiter".
    steps.push("qbplayer");
    // A touchdown has no tackle to record: the receiver scored.
    if (result !== "touchdown") {
      steps.push("defender");
    }
  } else {
    steps.push("player");
    // A touchdown has no tackle to record: the runner scored.
    if (type !== "sack" && result !== "touchdown") {
      steps.push("defender");
    }
  }
  // The field position comes last (scorer feedback, 2026-11-17): the numbers
  // are typed first, the spot confirms the result — and the preview under it
  // shows the down & distance before the save.
  if (result === "gain" || result === "touchdown" || result === "safety") {
    steps.push("distance");
  }
  return steps;
}
