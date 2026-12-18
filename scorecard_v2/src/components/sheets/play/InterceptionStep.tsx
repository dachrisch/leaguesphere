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
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {t("ui:play.interception.playerHeading")}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel={t("ui:play.interception.playerGroup")}
        label={t("ui:play.defender.label")}
        onChange={setDefender}
        optionalLabel={t("ui:play.common.noNumber")}
        players={defenders}
        value={defender}
      />
      <h3 className="sheetsection">
        {t("ui:play.interception.catchHeading", { team: teamName })}
      </h3>
      <p className="sheetnote">
        {t("ui:play.interception.catchNote")}
      </p>
      <div aria-label={t("ui:play.common.halfGroup")} className="seg" role="group">
        <button
          aria-pressed={catchSide === "A"}
          className={catchSide === "A" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("A")}
          type="button"
        >
          {t("ui:play.common.halfOwn")}
        </button>
        <button
          aria-pressed={catchSide === "B"}
          className={catchSide === "B" ? "sel" : undefined}
          disabled={posting}
          onClick={() => setCatchSide("B")}
          type="button"
        >
          {t("ui:play.common.halfOpponent")}
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-catch">
          {t("ui:play.interception.caughtAt")}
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
          {t("ui:play.common.fieldPositionRange")}
        </p>
      ) : null}
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-return">
          {t("ui:play.interception.returnYards")}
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
        {t("ui:play.interception.deadBallHeading", { team: teamName })}
      </h3>
      <div aria-label={t("ui:play.common.halfGroup")} className="seg" role="group">
        <button
          aria-label={t("ui:play.interception.deadBallOwnAria")}
          aria-pressed={deadBallSide === "A"}
          className={deadBallSide === "A" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("A")}
          type="button"
        >
          {t("ui:play.common.halfOwn")}
        </button>
        <button
          aria-label={t("ui:play.interception.deadBallOpponentAria")}
          aria-pressed={deadBallSide === "B"}
          className={deadBallSide === "B" ? "sel" : undefined}
          disabled={posting || pickSix}
          onClick={() => setDeadBallSide("B")}
          type="button"
        >
          {t("ui:play.common.halfOpponent")}
        </button>
      </div>
      <div className="sheetfield">
        <label className="sheetlabel" htmlFor="interception-deadball">
          {t("ui:play.interception.deadBallAt")}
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
          {t("ui:play.common.fieldPositionRange")}
        </p>
      ) : (
        <p className="sheetnote">
          {deadBall === null
            ? t("ui:play.interception.touchbackNote")
            : t("ui:play.interception.nextPossession", {
                opponent: opponentName,
                spot: spotText(deadBall, geometry),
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
        {t("ui:play.interception.byOpponent", { opponent: opponentName })}
      </p>
    </>
  );
}
