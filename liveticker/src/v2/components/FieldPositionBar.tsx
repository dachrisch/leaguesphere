import { useTranslation } from "react-i18next";

import { gameDataTier } from "../dataTier";
import {
  parseFieldPosition,
  type FieldSituation,
} from "../fieldPosition";
import { teamDisplayName } from "../format";
import { isLive } from "../selectors";
import type { Game, Tick } from "../types";

const FIELD_LENGTH = 100;

interface LatestPlay {
  team: "home" | "away";
  situation: FieldSituation;
}

/** The latest tick (from the front) that both names a team and has a
 *  parseable down/distance/spot suffix -- ticks arrive newest-first (the
 *  backend orders by `-created_time`, see `liveticker_service.py`), so
 *  index 0 is the most recent one. An older `field_position` row or any
 *  non-play tick further in is skipped instead of breaking the bar. */
function findLatestPlay(ticks: Tick[]): LatestPlay | null {
  for (let i = 0; i < ticks.length; i += 1) {
    const tick = ticks[i];
    if (!tick.team) {
      continue;
    }
    const situation = parseFieldPosition(tick.text);
    if (!situation) {
      continue;
    }
    return { team: tick.team, situation };
  }
  return null;
}

/** The spot as an x-coordinate on a 0-100 field, `A` anchored to the left
 *  goal line and `B` to the right one -- same convention `drive.ts`'s
 *  `spotText()` encodes the other way around. */
function spotToX(spot: FieldSituation["spot"]): number {
  if (spot === "M") {
    return FIELD_LENGTH / 2;
  }
  return spot.side === "A" ? spot.yards : FIELD_LENGTH - spot.yards;
}

function spotLabel(spot: FieldSituation["spot"]): string {
  return spot === "M" ? "M" : `${spot.side}${spot.yards}`;
}

/** Live full-tier ball-position bar: down & distance, the current spot, the
 *  possessing team and an SVG field with the ball marker. Home is always
 *  drawn attacking right (a fixed display convention -- the feed carries no
 *  "real side" field to derive it from), so the goal line it is driving
 *  toward is on the right regardless of which team actually has the ball. */
export function FieldPositionBar({ game }: { game: Game }) {
  const { t } = useTranslation();

  if (!isLive(game) || gameDataTier(game) !== "full") {
    return null;
  }

  const play = findLatestPlay(game.ticks);
  if (!play) {
    return null;
  }

  const { team, situation } = play;
  const possessingTeam = team === "home" ? game.home : game.away;
  const ballX = spotToX(situation.spot);
  const attacksRight = team === "home";
  const lineToGainX = attacksRight
    ? FIELD_LENGTH - 8
    : 8;

  const ordinalSuffix =
    situation.down === 1
      ? "1st"
      : situation.down === 2
        ? "2nd"
        : situation.down === 3
          ? "3rd"
          : `${situation.down}th`;
  const downText = `${ordinalSuffix} & ${situation.goal ? "G" : "M"}`;

  return (
    <section className="lt-field-bar" aria-label={t("ui:fieldBar.aria")}>
      <p className="lt-field-situation">
        {downText} · {spotLabel(situation.spot)}
      </p>
      <p className="lt-field-team">{teamDisplayName(possessingTeam)}</p>
      <svg
        className="lt-field-svg"
        height="56"
        role="img"
        aria-label={t("ui:fieldBar.aria")}
      >
        <rect
          className="lt-field-turf"
          x="0"
          y="0"
          width="100%"
          height="56"
        />
        <rect
          className="lt-field-no-run-zone-home"
          x="0"
          y="0"
          width="8%"
          height="56"
        />
        <rect
          className="lt-field-no-run-zone-away"
          x="92%"
          y="0"
          width="8%"
          height="56"
        />
        {situation.goal && (
          <line
            className="lt-field-line-to-gain"
            x1={`${lineToGainX}%`}
            x2={`${lineToGainX}%`}
            y1="0"
            y2="56"
          />
        )}
        <circle className="lt-field-ball" cx={`${ballX}%`} cy="28" r="5" />
      </svg>
    </section>
  );
}
