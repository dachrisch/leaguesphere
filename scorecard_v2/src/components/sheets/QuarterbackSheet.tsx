import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { RosterPlayer } from "../../api/types";
import JerseyPicker, { jerseyAllowed } from "../JerseyPicker";
import Sheet from "./Sheet";

interface QuarterbackSheetProps {
  /** The team whose default is set, printed so the wrong side is obvious. */
  teamName: string;
  /** Side of that team, for the jersey list. */
  side: RosterPlayer["side"];
  /** Both sides as loaded from the API, `null` while the request runs. */
  roster: RosterPlayer[] | null;
  /** The game's passcheck is confirmed: only its numbers are valid. */
  strict?: boolean;
  /** The stored default, or `null` before one was chosen. */
  value: number | null;
  /** Save the new default; `null` means "ask again on every pass". */
  onSubmit: (jersey: number | null) => Promise<void> | void;
  onClose: () => void;
}

/**
 * **QB**: who throws for this team from now on.
 *
 * The play sheet preselects the team's default and only changes it for the one
 * play (a trick play must not rewrite the default). The first stored number
 * therefore wins for the whole game — which left the officials without a way
 * out when the setup named the wrong passer (field report 2026-11-18). This
 * sheet is that way out: pick the number, and every following pass of the side
 * starts with it. "Ohne QB" clears the default so the wizard asks again.
 *
 * Nothing is written to the game log — the default is a typing aid on this
 * device, exactly like the remembered one.
 */
export default function QuarterbackSheet({
  teamName,
  side,
  roster,
  strict = false,
  value,
  onSubmit,
  onClose,
}: QuarterbackSheetProps) {
  const { t } = useTranslation();
  const [jersey, setJersey] = useState<number | null>(value);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const players =
    roster === null ? [] : roster.filter((player) => player.side === side);
  const ready =
    !posting && (jersey === null || jerseyAllowed(players, jersey, strict));

  const save = async (): Promise<void> => {
    if (posting) {
      return;
    }
    setPosting(true);
    setError(null);
    try {
      await onSubmit(jersey);
      onClose();
    } catch {
      setPosting(false);
      setError(t("ui:quarterbackSheet.saveError"));
    }
  };

  return (
    <Sheet
      busy={posting}
      error={error}
      footer={
        <button
          className="startbtn"
          disabled={!ready}
          onClick={() => void save()}
          type="button"
        >
          {posting
            ? t("ui:quarterbackSheet.saving")
            : t("ui:quarterbackSheet.save")}
        </button>
      }
      onClose={onClose}
      title={t("ui:quarterbackSheet.title", { team: teamName })}
    >
      <p className="sheetnote">
        {t("ui:quarterbackSheet.note", { team: teamName })}
      </p>
      <h3 className="sheetsection">{t("ui:quarterbackSheet.section")}</h3>
      {roster === null || players.length === 0 ? (
        <p className="sheetnote">
          {t("ui:quarterbackSheet.noRoster")}
        </p>
      ) : (
        <JerseyPicker
          disabled={posting}
          groupLabel={t("ui:quarterbackSheet.group")}
          label={t("ui:setup.qb.short")}
          onChange={setJersey}
          optionalLabel={t("ui:setup.qb.none")}
          players={players}
          strict={strict}
          value={jersey}
        />
      )}
    </Sheet>
  );
}
