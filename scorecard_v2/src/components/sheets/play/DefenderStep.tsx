import { useTranslation } from "react-i18next";

import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The tackler, or the defender who deflected an incomplete pass. */
export function DefenderStep({ play, opponentName }: { play: PlaySheetState; opponentName: string }) {
  const { t } = useTranslation();
  const {
    type,
    result,
    defender,
    setDefender,
    posting,
    defenders,
    goNext,
    strict,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {type === "pass" && result === "incomplete"
          ? t("ui:play.defender.deflection", { opponent: opponentName })
          : t("ui:play.defender.tackle", { opponent: opponentName })}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel={t("ui:play.defender.group")}
        label={t("ui:jersey.defense")}
        onChange={setDefender}
        onPick={goNext}
        optionalLabel={t("ui:jersey.withoutNumber")}
        players={defenders}
        strict={strict}
        value={defender}
      />
    </>
  );
}
