import { useTranslation } from "react-i18next";

import { resultRows } from "./events";
import type { PlaySheetState } from "./usePlaySheet";

/** The first step: what the play produced. A tap answers it and moves on. */
export function ResultStep({ play }: { play: PlaySheetState }) {
  const { t } = useTranslation();
  const {
    type,
    result,
    posting,
    goNext,
    chooseResult,
  } = play;
  return (
    <>
      <h3 className="sheetsection">{t("ui:play.result.title")}</h3>
      <div
        aria-label={t("ui:play.result.group")}
        className="segresults"
        role="group"
      >
        {resultRows(type).map((row) => (
          <div
            className={row.length === 3 ? "seg seg-three" : "seg"}
            key={row.map((option) => option.value).join("-")}
          >
            {row.map((option) => (
              <button
                aria-pressed={result === option.value}
                className={result === option.value ? "sel" : undefined}
                disabled={posting}
                key={option.value}
                onClick={() => {
                  chooseResult(option.value);
                  goNext();
                }}
                type="button"
              >
                {option.label}
              </button>
            ))}
          </div>
        ))}
      </div>
    </>
  );
}
