import { useEffect, useMemo, useRef, useState } from "react";

import type { GameRules } from "../../../api/rules";
import { enforceSpot, geometryOf, spotText } from "../../../app/drive";
import { t } from "../../../i18n/translate";
import type { GameLogEventInput, Penalty, RosterPlayer } from "../../../api/types";
import type { PenaltyNextDown } from "../../../app/drive";
import { cachedGet, snapshotKey } from "../../../offline/snapshot";
import { jerseyAllowed, jerseyOptions } from "../../JerseyPicker";
import { errorMessage } from "../errors";
import { yardsValue } from "../yards";
import {
  numbersFromText,
  orderPenalties,
  PENALTY_PAGE,
  penaltyEvent,
  penaltyKind,
  penaltyNextDown,
  penaltyTeam,
  penaltyYardage,
  type UnsportsmanlikeRecord,
} from "./catalogue";

const PENALTIES_PATH = "/api/config/scorecard/penalties";

/**
 * The penalty form's state: the catalogue load, the choice, the team, the
 * yardage and down, the jersey or UNV numbers, and the save. The parts of
 * the form read it; the sheet only frames them.
 */
export function usePenaltySheet({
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
}: {
  teamName: string;
  opponentName: string;
  side: RosterPlayer["side"];
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: the entered jersey must be on it. */
  strict: boolean;
  history: UnsportsmanlikeRecord[];
  rules: GameRules | null;
  ballOn: number | null;
  onSubmit: (events: GameLogEventInput[], team: string) => Promise<void>;
  onClose: () => void;
}) {
  const [penalties, setPenalties] = useState<Penalty[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState<Penalty | null>(null);
  const [team, setTeam] = useState<string | null>(null);
  // Set by a manual team choice: from then on a new penalty no longer
  // re-defaults the team.
  const [teamPicked, setTeamPicked] = useState(false);
  const [yardageText, setYardageText] = useState("0");
  const [yardageLoss, setYardageLoss] = useState(false);
  const [nextDown, setNextDown] = useState<PenaltyNextDown>("repeat");
  const [jersey, setJersey] = useState<number | null>(null);
  /**
   * "Ganzes Team" is a second tile with the same empty jersey. It cannot be a
   * number, so the sheet only needs to know which of the two tiles is pressed.
   */
  const [teamWide, setTeamWide] = useState(false);
  const [unsportsmanlike, setUnsportsmanlike] = useState("");
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // See TouchdownSheet: two synchronous taps must not both reach onSubmit.
  const saving = useRef(false);

  useEffect(() => {
    let active = true;
    // Preloaded: the penalty catalogue is the one list the sheet needs with no
    // network, and it rarely changes.
    cachedGet<Penalty[]>(snapshotKey.penalties(), PENALTIES_PATH)
      .then((list) => {
        if (active) {
          setPenalties(list ?? []);
        }
      })
      .catch((failure: unknown) => {
        if (!active) {
          return;
        }
        setPenalties([]);
        setLoadError(errorMessage(failure, t("ui:penalty.loadError")));
      });
    return () => {
      active = false;
    };
  }, []);

  // The catalogue is what the official opened this sheet for: start typing the
  // name right away instead of hunting for the field first.
  useEffect(() => {
    searchRef.current?.focus({ preventScroll: true });
  }, []);

  /**
   * The list the sheet offers: the definition's rows when the screen has
   * them, the legacy `/penalties` answer otherwise. Same names and order, so
   * a game started on either build is corrected with the same words.
   */
  const catalogue = useMemo<Penalty[] | null>(() => {
    if (rules === null) {
      return penalties;
    }
    return rules.penalties.map((row) => ({
      name: row.name,
      subtext: row.subtext,
      isPenaltyAgainstOpponent: row.side === "defense",
      code: row.code,
      short: row.short,
      name_en: row.name_en,
      aliases: row.aliases,
      yards: row.yards,
      down: row.down,
      enforcement: row.enforcement,
      rule: row.rule,
    }));
  }, [penalties, rules]);
  const loading = catalogue === null;
  const matches = orderPenalties(catalogue ?? [], search);
  const visible = expanded ? matches : matches.slice(0, PENALTY_PAGE);
  const hidden = matches.length - visible.length;

  const geometry = geometryOf(rules);
  const yardageMagnitude = yardsValue(yardageText);
  // A penalty cannot be longer than the field: the old "0-99" offered
  // distances the 50-yard field never has (meeting 2026-11-05, 30:24).
  const yardageTooLong =
    yardageMagnitude !== null && yardageMagnitude > geometry.fieldLength;
  const yardage =
    yardageMagnitude === null || yardageTooLong
      ? null
      : yardageLoss
        ? -Math.abs(yardageMagnitude)
        : yardageMagnitude;
  const spotAfter =
    yardage === null
      ? null
      : spotText(enforceSpot(ballOn, yardage, geometry), geometry);

  const otherSide: RosterPlayer["side"] = side === "home" ? "away" : "home";
  const jerseySide = team === opponentName ? otherSide : side;
  const players =
    roster === null
      ? []
      : roster.filter((player) => player.side === jerseySide);
  const options = jerseyOptions(players);

  const kind = selected === null ? "normal" : penaltyKind(selected);
  const missingJersey = kind === "disqualification" && jersey === null;
  const teamHistory =
    team === null ? [] : history.filter((entry) => entry.team === team);
  const currentNumbers = numbersFromText(unsportsmanlike);
  const repeatedUnsportsmanlike = currentNumbers
    .map((number) => ({
      number,
      prior: teamHistory.filter((entry) => entry.numbers.includes(number))
        .length,
    }))
    .filter((entry) => entry.prior > 0);

  const ready =
    team !== null &&
    selected !== null &&
    yardage !== null &&
    !yardageTooLong &&
    !missingJersey &&
    (jersey === null || jerseyAllowed(players, jersey, strict)) &&
    !posting;

  const pickTeam = (name: string): void => {
    setTeam(name);
    setTeamPicked(true);
    setTeamWide(false);
    const nextSide = name === opponentName ? otherSide : side;
    setJersey((current) =>
      current === null
        ? null
        : (roster ?? []).some(
              (player) =>
                player.side === nextSide && player.jersey === current,
            )
          ? current
          : null,
    );
  };

  const pickPenalty = (penalty: Penalty): void => {
    setSelected(penalty);
    if (!teamPicked) {
      setTeam(penaltyTeam(penalty, teamName, opponentName));
    }
    // The roster changed with the team the flag implies; a number meant for
    // the other side must not survive.
    setJersey(null);
    setTeamWide(false);
    setUnsportsmanlike("");
    const suggested = penaltyYardage(penalty);
    setYardageText(String(Math.abs(suggested)));
    setYardageLoss(suggested < 0);
    setNextDown(penaltyNextDown(penalty));
  };

  /** A typed minus marks a loss; the touch switch sets the same flag. */
  const changeYardage = (raw: string): void => {
    if (raw.includes("-")) {
      setYardageLoss(true);
    }
    setYardageText(raw.replace(/-/g, ""));
  };

  const save = async (): Promise<void> => {
    if (saving.current || !ready || selected === null || team === null) {
      return;
    }
    if (yardage === null) {
      return;
    }
    saving.current = true;
    setPosting(true);
    setError(null);
    try {
      await onSubmit(
        [
          penaltyEvent(
            selected.name,
            jersey,
            yardage,
            nextDown,
            kind === "unsportsmanlike" ? unsportsmanlike : "",
          ),
        ],
        team,
      );
      onClose();
    } catch (failure) {
      saving.current = false;
      setPosting(false);
      setError(errorMessage(failure, t("ui:penalty.saveError")));
    }
  };

  return {
    posting,
    error,
    ready,
    save,
    search,
    setSearch,
    searchRef,
    setExpanded,
    loading,
    loadError,
    matches,
    visible,
    hidden,
    selected,
    pickPenalty,
    team,
    pickTeam,
    teamName,
    opponentName,
    roster,
    strict,
    geometry,
    yardageText,
    yardageLoss,
    setYardageLoss,
    changeYardage,
    yardageTooLong,
    yardage,
    spotAfter,
    nextDown,
    setNextDown,
    kind,
    unsportsmanlike,
    setUnsportsmanlike,
    teamHistory,
    repeatedUnsportsmanlike,
    missingJersey,
    options,
    players,
    jersey,
    setJersey,
    teamWide,
    setTeamWide,
  };
}

export type PenaltySheetState = ReturnType<typeof usePenaltySheet>;
