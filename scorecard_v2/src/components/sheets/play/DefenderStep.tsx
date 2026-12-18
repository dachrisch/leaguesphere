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
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {type === "pass" && result === "incomplete"
          ? t("ui:play.defender.headingDeflection", { opponent: opponentName })
          : t("ui:play.defender.headingTackle", { opponent: opponentName })}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel={t("ui:play.defender.group")}
        label={t("ui:play.defender.label")}
        onChange={setDefender}
        onPick={goNext}
        optionalLabel={t("ui:play.common.noNumber")}
        players={defenders}
        value={defender}
      />
    </>
  );
}
