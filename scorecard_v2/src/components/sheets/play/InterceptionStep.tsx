import { spotText } from "../../../app/drive";
import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The interception: defender, catch spot, return and the dead-ball spot. */
export function InterceptionStep({ play, teamName, opponentName }: { play: PlaySheetState; teamName: string; opponentName: string }) {
  const {
    defender,
    setDefender,
    catchSide,
    setCatchSide,
    catchYards,
    setCatchYards,
    deadBallSide,
    setDeadBallSide,
    deadBallYards,
    setDeadBallYards,
    returnYards,
    setReturnYards,
    pickSix,
    setPickSix,
    posting,
    defenders,
    catchInvalid,
    deadBallInvalid,
    deadBall,
    geometry,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        Trikotnummer Verteidiger (optional)
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel="Trikotnummer Verteidiger"
        label="Defense"
        onChange={setDefender}
        optionalLabel="Ohne Nummer"
        players={defenders}
        value={defender}
      />
      <h3 className="sheetsection">
        Fangstelle und Return (Sicht {teamName})
      </h3>
      <p className="sheetnote">
        A ist die eigene Hälfte des werfenden Teams, B die angegriffene.
        Die App rechnet daraus aus, wo der neue Angriff startet.
      </p>
      <div aria-label="Feldhälfte" className="seg" role="group">
        <button
          aria-pressed={catchSide === "A"}
          className={catchSide === "A" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("A")}
          type="button"
        >
          A · eigene
        </button>
        <button
          aria-pressed={catchSide === "B"}
          className={catchSide === "B" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("B")}
          type="button"
        >
          B · gegnerische
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-catch">
          Gefangen an (0–25)
        </label>
        <input
          autoComplete="off"
          className="sheetinput sheetinput-num"
          disabled={posting}
          id="interception-catch"
          inputMode="decimal"
          onChange={(event) => setCatchYards(event.target.value)}
          pattern="[0-9.,]*"
          type="text"
          value={catchYards}
        />
      </div>
      {catchInvalid ? (
        <p className="sheetwarn" role="alert">
          Die Feldposition liegt zwischen 0 und 25.
        </p>
      ) : null}
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-return">
          Return-Yards (optional)
        </label>
        <input
          autoComplete="off"
          className="sheetinput sheetinput-num"
          disabled={posting}
          id="interception-return"
          inputMode="numeric"
          onChange={(event) => {
            setReturnYards(event.target.value);
            // Return yards and a pick six describe the same run: typing a
            // number means the defender was tackled, not in the endzone.
            if (event.target.value.trim() !== "") {
              setPickSix(false);
            }
          }}
          onFocus={(event) => event.target.select()}
          pattern="[0-9]*"
          type="text"
          value={returnYards}
        />
      </div>
      <h3 className="sheetsection">
        Ball tot bei (optional, Sicht {teamName})
      </h3>
      <div aria-label="Feldhälfte" className="seg" role="group">
        <button
          aria-label="Ball tot: A eigene Hälfte"
          aria-pressed={deadBallSide === "A"}
          className={deadBallSide === "A" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("A")}
          type="button"
        >
          A · eigene
        </button>
        <button
          aria-label="Ball tot: B gegnerische Hälfte"
          aria-pressed={deadBallSide === "B"}
          className={deadBallSide === "B" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("B")}
          type="button"
        >
          B · gegnerische
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-deadball">
          Ball tot bei (0–25)
        </label>
        <input
          autoComplete="off"
          className="sheetinput sheetinput-num"
          disabled={posting || pickSix}
          id="interception-deadball"
          inputMode="decimal"
          onChange={(event) => setDeadBallYards(event.target.value)}
          onFocus={(event) => event.target.select()}
          pattern="[0-9.,]*"
          type="text"
          value={deadBallYards}
        />
      </div>
      {pickSix ? (
        <p className="sheetnote">
          Pick six: Der Ball ist in der Endzone tot, der nächste Angriff
          startet an der eigenen 5 (Touchback).
        </p>
      ) : deadBallInvalid ? (
        <p className="sheetwarn" role="alert">
          Die Feldposition liegt zwischen 0 und 25.
        </p>
      ) : (
        <p className="sheetnote">
          {deadBall === null
            ? "Ohne Angabe: Touchback, der neue Angriff startet an der eigenen 5."
            : `Nächster Ballbesitz: ${opponentName} ab ${spotText(deadBall, geometry)}.`}
        </p>
      )}
      <div aria-label="Pick six" className="seg" role="group">
        <button
          aria-pressed={pickSix}
          className={pickSix ? "sel" : undefined}
          disabled={posting}
          onClick={() => {
            const next = !pickSix;
            setPickSix(next);
            // A touchdown has no return yardage to record.
            if (next) {
              setReturnYards("");
            }
          }}
          type="button"
        >
          Pick six (Touchdown)
        </button>
      </div>
      <p className="sheetnote">
        Interception durch {opponentName}. Der Ballbesitz wechselt im
        Spielverlauf zu {opponentName}.
      </p>
    </>
  );
}
