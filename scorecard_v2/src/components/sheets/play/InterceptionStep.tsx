import { useTranslation } from "react-i18next";

import { spotText } from "../../../app/drive";
import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The interception: defender, catch spot, return and the dead-ball spot. */
export function InterceptionStep({ play, teamName, opponentName }: { play: PlaySheetState; teamName: string; opponentName: string }) {
  const { t } = useTranslation();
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
    strict,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {t("ui:play.interception.playerTitle")}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel={t("ui:play.interception.playerGroup")}
        label={t("ui:jersey.defense")}
        onChange={setDefender}
        optionalLabel={t("ui:jersey.withoutNumber")}
        players={defenders}
        strict={strict}
        value={defender}
      />
      <h3 className="sheetsection">
        {t("ui:play.interception.catchTitle", { team: teamName })}
      </h3>
      <p className="sheetnote">
        {t("ui:play.interception.catchNote")}
      </p>
      <div aria-label={t("ui:field.half")} className="seg" role="group">
        <button
          aria-pressed={catchSide === "A"}
          className={catchSide === "A" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("A")}
          type="button"
        >
          {t("ui:field.own")}
        </button>
        <button
          aria-pressed={catchSide === "B"}
          className={catchSide === "B" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("B")}
          type="button"
        >
          {t("ui:field.opponent")}
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-catch">
          {t("ui:play.interception.catchLabel")}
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
          {t("ui:play.interception.spotInvalid")}
        </p>
      ) : null}
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-return">
          {t("ui:play.interception.returnLabel")}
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
        {t("ui:play.interception.deadBallTitle", { team: teamName })}
      </h3>
      <div aria-label={t("ui:field.half")} className="seg" role="group">
        <button
          aria-label={t("ui:play.interception.deadBallOwn")}
          aria-pressed={deadBallSide === "A"}
          className={deadBallSide === "A" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("A")}
          type="button"
        >
          {t("ui:field.own")}
        </button>
        <button
          aria-label={t("ui:play.interception.deadBallOpponent")}
          aria-pressed={deadBallSide === "B"}
          className={deadBallSide === "B" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("B")}
          type="button"
        >
          {t("ui:field.opponent")}
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-deadball">
          {t("ui:play.interception.deadBallLabel")}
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
          {t("ui:play.interception.pickSixNote")}
        </p>
      ) : deadBallInvalid ? (
        <p className="sheetwarn" role="alert">
          {t("ui:play.interception.spotInvalid")}
        </p>
      ) : (
        <p className="sheetnote">
          {deadBall === null
            ? t("ui:play.interception.touchback")
            : t("ui:play.interception.nextPossession", {
                team: opponentName,
                // `deadBall` is set here, so the spot always has a label.
                spot: spotText(deadBall, geometry)!,
              })}
        </p>
      )}
      <div aria-label={t("ui:play.interception.pickSixGroup")} className="seg" role="group">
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
          {t("ui:play.interception.pickSix")}
        </button>
      </div>
      <p className="sheetnote">
        {t("ui:play.interception.resultNote", { team: opponentName })}
      </p>
    </>
  );
}
