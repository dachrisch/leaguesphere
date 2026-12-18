import { useTranslation } from "react-i18next";

import type { PenaltySheetState } from "./usePenaltySheet";

/** The charged team; the penalty's flag only sets the default. */
export function PenaltyTeam({ penalty }: { penalty: PenaltySheetState }) {
  const { t } = useTranslation();
  const {
    posting,
    team,
    pickTeam,
    teamName,
    opponentName,
  } = penalty;
  return (
    <>
      <h3 className="sheetsection">{t("ui:penalty.team.heading")}</h3>
      <div
        aria-label={t("ui:penalty.team.heading")}
        className="teampick"
        role="group"
      >
        <button
          aria-pressed={team === teamName}
          className={team === teamName ? "teampickbtn sel" : "teampickbtn"}
          disabled={posting}
          onClick={() => pickTeam(teamName)}
          type="button"
        >
          {teamName}
        </button>
        <button
          aria-pressed={team === opponentName}
          className={team === opponentName ? "teampickbtn sel" : "teampickbtn"}
          disabled={posting}
          onClick={() => pickTeam(opponentName)}
          type="button"
        >
          {opponentName}
        </button>
      </div>
    </>
  );
}
