import { useState } from "react";
import { useTranslation } from "react-i18next";

import { NotificationPreferences } from "./NotificationPreferences";

interface FollowTeamButtonProps {
  /** The teams of the current game, from the feed's stable team ids. */
  teams: { id: number; name: string }[];
}

function BellGlyph() {
  return (
    <svg
      className="lt-action-glyph"
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d="M12 3a5 5 0 0 0-5 5v3l-2 4h14l-2-4V8a5 5 0 0 0-5-5Zm-2 15a2 2 0 0 0 4 0"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** The icon-only bell that opens the follow/preferences sheet for the game's teams. */
export function FollowTeamButton({ teams }: FollowTeamButtonProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const label = t("ui:notifications.title");

  return (
    <div className="lt-follow">
      <button
        type="button"
        className="lt-action-trigger"
        aria-label={label}
        title={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        <BellGlyph />
      </button>
      {open && (
        <NotificationPreferences teams={teams} onClose={() => setOpen(false)} />
      )}
    </div>
  );
}
