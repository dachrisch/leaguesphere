import JerseyPicker from "../../JerseyPicker";
import type { PenaltySheetState } from "./usePenaltySheet";

/** Who committed it: the UNV numbers as free text, or one jersey. */
export function PenaltyPlayers({ penalty }: { penalty: PenaltySheetState }) {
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
          <h3 className="sheetsection">Trikotnummer(n) (optional)</h3>
          <div className="sheetfield">
            <label className="sheetlabel" htmlFor="penalty-unsportsmanlike">
              Nummern als Freitext
            </label>
            <input
              autoComplete="off"
              className="sheetinput"
              disabled={posting}
              id="penalty-unsportsmanlike"
              onChange={(event) => setUnsportsmanlike(event.target.value)}
              placeholder="z. B. 12, 7 oder 12 7"
              type="text"
              value={unsportsmanlike}
            />
          </div>
          <p className="sheetnote">
            Mehrere Nummern mit Komma oder Leerzeichen. Zwei UNV derselben
            Nummer bedeuten automatisch Disqualifikation.
          </p>
          {team === null ? null : teamHistory.length === 0 ? (
            <p className="sheetnote">
              Noch kein Unsportliches Verhalten für {team} erfasst.
            </p>
          ) : (
            <div className="unsportlist">
              <h4 className="unsportlist-title">Bisher für {team}</h4>
              <ul>
                {teamHistory.map((entry, index) => (
                  <li key={`${entry.half}-${index}`}>
                    Halbzeit {entry.half}:{" "}
                    {entry.text === "" ? "ohne Nummer" : `Nr. ${entry.text}`}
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
                    `Nr. ${entry.number} hat bereits ${entry.prior} UNV – dieser Eintrag wäre der ${entry.prior + 1}.`,
                )
                .join(" ")}{" "}
              Damit ist die Person automatisch disqualifiziert.
            </p>
          )}
        </>
      ) : (
        <>
          <h3 className="sheetsection">
            {kind === "disqualification"
              ? "Trikotnummer (Pflicht)"
              : "Trikotnummer (optional)"}
          </h3>
          {missingJersey ? (
            <p className="sheetwarn" role="alert">
              Bei einer Disqualifikation ist die Trikotnummer Pflicht.
            </p>
          ) : null}
          {roster === null && kind !== "disqualification" ? (
            <p className="sheetnote" role="status">
              Kader lädt …
            </p>
          ) : roster !== null &&
            options.length === 0 &&
            kind !== "disqualification" ? (
            <p className="sheetnote">
              Kein Kader geladen – die Strafe wird für das ganze Team
              gespeichert.
            </p>
          ) : (
            <JerseyPicker
              disabled={posting}
              groupLabel={
                kind === "disqualification"
                  ? "Trikotnummer (Pflicht)"
                  : "Trikotnummer (optional)"
              }
              label="Trikot"
              onChange={(next) => {
                setJersey(next);
                setTeamWide(false);
              }}
              optionalLabel={
                kind === "disqualification" ? undefined : "Ohne Nummer"
              }
              optionalSelected={jersey === null && !teamWide}
              players={players}
              trailing={
                kind === "disqualification"
                  ? undefined
                  : {
                      label: "Ganzes Team",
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
