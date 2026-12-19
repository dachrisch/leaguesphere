import { useTranslation } from "react-i18next";

import QuarterbackPick from "../../QuarterbackPick";
import type { PlaySheetState } from "./usePlaySheet";

/** The passer: alone on an interception, with the receiver otherwise. */
export function QuarterbackStep({ play }: { play: PlaySheetState }) {
  const { t } = useTranslation();
  const {
    qb,
    setQb,
    posting,
    step,
    goNext,
    qbMissing,
    roster,
    side,
    strict,
  } = play;
  return (
    <>
      <h3 className="sheetsection">{t("ui:play.quarterback.title")}</h3>
      <QuarterbackPick
        disabled={posting}
        onChange={setQb}
        onPick={step === "qb" ? goNext : undefined}
        roster={roster}
        side={side}
        strict={strict}
        value={qb}
      />
      {qbMissing ? (
        <p className="sheetwarn" role="alert">
          {t("ui:play.quarterback.missing")}
        </p>
      ) : null}
    </>
  );
}
