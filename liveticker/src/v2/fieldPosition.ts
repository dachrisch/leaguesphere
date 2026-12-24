/**
 * A play tick's down/distance/field-spot situation, parsed from the trailing
 * suffix of its `text` written by `scorecard_v2`'s `driveText()`/`spotText()`
 * (e.g. `"2nd & M · A12"` or `"1st & G · M"`, with a German decimal comma
 * possible in the yardage, e.g. `"B4,5"`).
 */
export interface FieldSituation {
  down: number; // 1-4
  goal: boolean; // true = "& G", false = "& M"
  spot: "M" | { side: "A" | "B"; yards: number };
}

const FIELD_POSITION_SUFFIX =
  /(\d+)(?:st|nd|rd|th) & ([GM]) · (M|[AB]\d+(?:,\d+)?)$/;

function parseSpot(raw: string): FieldSituation["spot"] {
  if (raw === "M") {
    return "M";
  }
  const side = raw[0] as "A" | "B";
  const yards = Number(raw.slice(1).replace(",", "."));
  return { side, yards };
}

export function parseFieldPosition(text: string): FieldSituation | null {
  const match = FIELD_POSITION_SUFFIX.exec(text);
  if (!match) {
    return null;
  }
  const [, downRaw, goalRaw, spotRaw] = match;
  return {
    down: Number(downRaw),
    goal: goalRaw === "G",
    spot: parseSpot(spotRaw),
  };
}
