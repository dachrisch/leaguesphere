import { useTranslation } from "react-i18next";

import type { GameRules } from "../../api/rules";
import type { GameLogEventInput, RosterPlayer } from "../../api/types";
import { NEXT_DOWN_KEYS, type UnsportsmanlikeRecord } from "./penalty/catalogue";
import { PenaltyChoice } from "./penalty/PenaltyChoice";
import { PenaltyPlayers } from "./penalty/PenaltyPlayers";
import { PenaltyTeam } from "./penalty/PenaltyTeam";
import { PenaltyYardage } from "./penalty/PenaltyYardage";
import { usePenaltySheet } from "./penalty/usePenaltySheet";
import Sheet from "./Sheet";
import { LABEL } from "../../app/vocabulary";

export {
  filterPenalties,
  numbersFromText,
  orderPenalties,
  PENALTY_PAGE,
  penaltyEvent,
  penaltyKind,
  penaltyNextDown,
  penaltyTeam,
  penaltyYardage,
  unsportsmanlikeRecord,
  type PenaltyKind,
  type UnsportsmanlikeRecord,
} from "./penalty/catalogue";

interface PenaltySheetProps {
  /** Possession team — the write's team unless the official overrides it. */
  teamName: string;
  /** The other team; the default for a defense penalty. */
  opponentName: string;
  /** Side of the possession team. */
  side: RosterPlayer["side"];
  /**
   * Both sides as loaded from `GET /api/game/<id>/roster`, `null` while the
   * request is still running. The jersey chips follow the **picked** team.
   */
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: the entered jersey must be on it. */
  strict?: boolean;
  /**
   * Every UNV already on the board, both teams. The sheet filters it to the
   * team the new penalty is charged to and warns when that call is the second
   * UNV for a number.
   */
  history?: UnsportsmanlikeRecord[];
  /**
   * The sport definition, so the catalogue's yardages and down rules come
   * from the rulebook rather than from parsing `subtext`. Optional: the sheet
   * still works while it is loading or missing.
   */
  rules?: GameRules | null;
  /**
   * The spot the ball is on, from the drive engine. The sheet shows where the
   * penalty leaves it - half distance included, which is what the official
   * announces on the field.
   */
  ballOn?: number | null;
  /**
   * Writes the event for the picked team and resolves once the server
   * answered. Rejects on failure — the sheet stays open and shows the message.
   */
  onSubmit: (events: GameLogEventInput[], team: string) => Promise<void>;
  onClose: () => void;
}

/**
 * Penalty entry: which penalty, against whom, how many yards, which down
 * follows, optionally which player.
 *
 * The catalogue is configuration, not game data, so the sheet loads it itself
 * when it opens — the tracking screen stays about one game. Until it settles
 * the list shows a loading note instead of an empty "no penalties" list that
 * would read as a server without penalties.
 *
 * The team picker starts empty and is filled from the selected penalty's
 * `isPenaltyAgainstOpponent` flag. Once the official picks a team by hand the
 * flag no longer moves it: the flag is a default, not a mapping. A jersey of
 * the previously picked team is dropped when the team changes, so a Ravens
 * number can never be sent with Wolves.
 *
 * Yardage and the next-down rule are prefilled from the catalogue's `subtext`
 * (`1st 10` → first down, `LoD 5` → loss of down, otherwise repeat), and both
 * stay editable: the official knows whether the spot really moves.
 */
export default function PenaltySheet({
  teamName,
  opponentName,
  side,
  roster,
  strict = false,
  history = [],
  rules = null,
  ballOn = null,
  onSubmit,
  onClose,
}: PenaltySheetProps) {
  const { t } = useTranslation();
  const penalty = usePenaltySheet({
    teamName,
    opponentName,
    side,
    roster,
    strict,
    history,
    rules,
    ballOn,
    onSubmit,
    onClose,
  });
  const {
    posting,
    error,
    ready,
    save,
    selected,
    team,
    missingJersey,
    yardage,
    spotAfter,
    nextDown,
    kind,
    unsportsmanlike,
  } = penalty;

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={
        <button
          className="startbtn"
          disabled={!ready}
          onClick={() => void save()}
          type="button"
        >
          {posting
            ? t("ui:penalty.save.saving")
            : selected === null
              ? t("ui:penalty.save.pickPenalty")
              : team === null /* pragma: no branch -- picking a penalty always sets its team */
                ? t("ui:penalty.save.pickTeam")
                : missingJersey
                  ? t("ui:penalty.save.pickNumber")
                  : t("ui:penalty.save.save")}
        </button>
      }
      onClose={onClose}
      title={LABEL.penalty}
      wide
    >
      {/* One column on a phone; on a desktop the choice sits beside the
          details, so the whole form fits without scrolling. */}
      <div className="penaltygrid">
        <div className="penaltycol">
          <PenaltyChoice penalty={penalty} />
        </div>
        <div className="penaltycol">
          <PenaltyTeam penalty={penalty} />

          <PenaltyYardage penalty={penalty} />

          <PenaltyPlayers penalty={penalty} />
        </div>
      </div>

      <p className="sheetnote">
        {selected === null
          ? t("ui:penalty.summary.empty")
          : t("ui:penalty.summary.line", {
              name: selected.name,
              team: team ?? "–", // pragma: no branch -- a selected penalty always has a team
              yards: yardage ?? 0,
              spot:
                spotAfter === null
                  ? ""
                  : t("ui:penalty.summary.spot", { spot: spotAfter }),
              nextDown: t(NEXT_DOWN_KEYS[nextDown]),
              number:
                kind === "unsportsmanlike" && unsportsmanlike.trim() !== ""
                  ? t("ui:penalty.summary.number", {
                      number: unsportsmanlike.trim(),
                    })
                  : "",
            })}
      </p>
    </Sheet>
  );
}
