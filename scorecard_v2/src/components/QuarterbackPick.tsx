import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { RosterPlayer } from "../api/types";
import JerseyPicker from "./JerseyPicker";

interface QuarterbackPickProps {
  /** Both sides as loaded from the API, `null` while the request runs. */
  roster: RosterPlayer[] | null;
  /** Side of the team whose quarterback is picked. */
  side: RosterPlayer["side"];
  value: number | null;
  onChange: (jersey: number | null) => void;
  /** A finished tap on a jersey tile; typing never calls it. */
  onPick?: (jersey: number | null) => void;
  disabled?: boolean;
  /** The game's passcheck is confirmed: only its numbers are offered. */
  strict?: boolean;
  /** Section heading; the picker is one row inside the sheet. */
  label?: string;
}

/**
 * The quarterback of one team, as the common case needs it.
 *
 * Nine passes in ten come from the same person, so the sheet only shows the
 * number and an "ändern" button; the full jersey grid is one tap away for the
 * rare change (the operator's game-9316 request). A side without a remembered
 * quarterback opens the grid right away.
 */
export default function QuarterbackPick({
  roster,
  side,
  value,
  onChange,
  onPick,
  disabled = false,
  strict = false,
  label,
}: QuarterbackPickProps) {
  const { t } = useTranslation();
  const resolvedLabel = label ?? t("ui:play.quarterback.title");
  const [editing, setEditing] = useState(false);
  const players =
    roster === null ? [] : roster.filter((player) => player.side === side);
  const open = editing || value === null;

  if (!open && value !== null) {
    return (
      <div aria-label={resolvedLabel} className="qbpick" role="group">
        <span className="qbpick-label">{resolvedLabel}</span>
        <span className="qbpick-value">#{value}</span>
        <button
          className="qbpick-change"
          disabled={disabled}
          onClick={() => setEditing(true)}
          type="button"
        >
          {t("ui:qbPick.change")}
        </button>
      </div>
    );
  }

  return (
    <JerseyPicker
      compact
      disabled={disabled}
      groupLabel={t("ui:qbPick.group", { label: resolvedLabel })}
      label={t("ui:setup.qb.short")}
      onChange={(jersey) => {
        onChange(jersey);
        setEditing(false);
      }}
      onPick={onPick}
      optionalLabel={t("ui:setup.qb.none")}
      players={players}
      strict={strict}
      value={value}
    />
  );
}
