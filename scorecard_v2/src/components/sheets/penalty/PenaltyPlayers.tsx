import { useTranslation } from "react-i18next";

import JerseyPicker from "../../JerseyPicker";
import type { PenaltySheetState } from "./usePenaltySheet";

/** Who committed it: the UNV numbers as free text, or one jersey. */
export function PenaltyPlayers({ penalty }: { penalty: PenaltySheetState }) {
  const { t } = useTranslation();
  const {
    posting,
    team,
    roster,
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
  } = penalty;
  return (
    <>
      {kind === "unsportsmanlike" ? (
        <>
          <h3 className="sheetsection">
            {t("ui:penalty.players.unsportsmanlikeHeading")}
          </h3>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="penalty-unsportsmanlike">
              {t("ui:penalty.players.numbersLabel")}
            </label>
            <input
              autoComplete="off"
              className="sheetinput"
              disabled={posting}
              id="penalty-unsportsmanlike"
              onChange={(event) => setUnsportsmanlike(event.target.value)}
              placeholder={t("ui:penalty.players.numbersPlaceholder")}
              type="text"
              value={unsportsmanlike}
            />
          </div>
          <p className="sheetnote">
            {t("ui:penalty.players.unsportsmanlikeNote")}
          </p>
          {team === null ? null : teamHistory.length === 0 ? (
            <p className="sheetnote">
              {t("ui:penalty.players.historyEmpty", { team })}
            </p>
          ) : (
            <div className="unsportlist">
              <h4 className="unsportlist-title">
                {t("ui:penalty.players.historyTitle", { team })}
              </h4>
              <ul>
                {teamHistory.map((entry, index) => (
                  <li key={`${entry.half}-${index}`}>
                    {t("ui:penalty.players.historyHalf", { half: entry.half })}:{" "}
                    {entry.text === ""
                      ? t("ui:penalty.players.withoutNumber")
                      : t("ui:penalty.players.number", { number: entry.text })}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {repeatedUnsportsmanlike.length === 0 ? null : (
            <p className="sheetwarn" role="alert">
              {repeatedUnsportsmanlike
                .map(
                  (entry) =>
                    t("ui:penalty.players.repeated", {
                      number: entry.number,
                      prior: entry.prior,
                      next: entry.prior + 1,
                    }),
                )
                .join(" ")}{" "}
              {t("ui:penalty.players.repeatedSuffix")}
            </p>
          )}
        </>
      ) : (
        <>
          <h3 className="sheetsection">
            {kind === "disqualification"
              ? t("ui:penalty.players.jerseyRequired")
              : t("ui:penalty.players.jerseyOptional")}
          </h3>
          {missingJersey ? (
            <p className="sheetwarn" role="alert">
              {t("ui:penalty.players.missingJersey")}
            </p>
          ) : null}
          {roster === null && kind !== "disqualification" ? (
            <p className="sheetnote" role="status">
              {t("ui:penalty.players.rosterLoading")}
            </p>
          ) : roster !== null &&
            options.length === 0 &&
            kind !== "disqualification" ? (
            <p className="sheetnote">
              {t("ui:penalty.players.noRoster")}
            </p>
          ) : (
            <JerseyPicker
              disabled={posting}
              groupLabel={
                kind === "disqualification"
                  ? t("ui:penalty.players.jerseyRequired")
                  : t("ui:penalty.players.jerseyOptional")
              }
              label={t("ui:penalty.players.jerseyLabel")}
              onChange={(next) => {
                setJersey(next);
                setTeamWide(false);
              }}
              optionalLabel={
                kind === "disqualification"
                  ? undefined
                  : t("ui:penalty.players.noNumber")
              }
              optionalSelected={jersey === null && !teamWide}
              players={players}
              trailing={
                kind === "disqualification"
                  ? undefined
                  : {
                      label: t("ui:penalty.players.wholeTeam"),
                      selected: teamWide && jersey === null,
                      onSelect: () => {
                        setJersey(null);
                        setTeamWide(true);
                      },
                    }
              }
              value={jersey}
            />
          )}
        </>
      )}
    </>
  );
}
