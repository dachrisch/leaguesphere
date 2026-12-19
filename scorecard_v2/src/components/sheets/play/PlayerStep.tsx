import { useTranslation } from "react-i18next";

import JerseyPicker from "../../JerseyPicker";
import type { PlaySheetState } from "./usePlaySheet";

/** The play's own jersey: receiver, runner or the sacked passer. */
export function PlayerStep({ play }: { play: PlaySheetState }) {
  const { t } = useTranslation();
  const {
    type,
    result,
    jersey,
    setJersey,
    posting,
    players,
    step,
    goNext,
    strict,
  } = play;
  return (
    <>
      <h3 className="sheetsection">
        {type === "sack" || result === "sack"
          ? t("ui:play.player.titleSack")
          : step === "qbplayer"
            ? t("ui:play.player.titleReceiver")
            : t("ui:play.player.title")}
      </h3>
      <JerseyPicker
        disabled={posting}
        groupLabel={t("ui:play.player.group")}
        label={t("ui:play.player.label")}
        onChange={setJersey}
        onPick={goNext}
        optionalLabel={t("ui:jersey.withoutNumber")}
        players={players}
        strict={strict}
        value={jersey}
      />
    </>
  );
}
