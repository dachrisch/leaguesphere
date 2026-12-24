import { useState } from "react";
import { useTranslation } from "react-i18next";

import { copyText } from "../clipboard";
import { ActionMenu } from "./ActionMenu";

interface CalendarButtonProps {
  /** Absolute .ics URL of the subscription feed. */
  url: string;
}

function CalendarGlyph() {
  return (
    <svg
      className="lt-action-glyph"
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d="M7 3v3m10-3v3M4 9h16M6 5h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm2 8h3v3H8v-3Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/**
 * Gameday calendar subscription (F3): a disclosure menu with the plain .ics
 * link (the phone's calendar app takes over), a copy action and the hint on
 * where to paste the subscription URL. The visible label is hidden on phones,
 * leaving an icon-only button; feedback stays mounted after the menu closes.
 */
export function CalendarButton({ url }: CalendarButtonProps) {
  const { t } = useTranslation();
  const [status, setStatus] = useState("");

  const copyLink = async () => {
    setStatus(
      (await copyText(url)) ? t("ui:calendar.copied") : t("ui:calendar.copyFailed"),
    );
  };

  return (
    <div className="lt-calendar">
      <ActionMenu
        label={t("ui:calendar.subscribe")}
        icon={<CalendarGlyph />}
        text={t("ui:calendar.button")}
      >
        <a className="lt-action-item lt-action-link" href={url}>
          {t("ui:calendar.subscribe")}
        </a>
        <button
          type="button"
          className="lt-action-item"
          onClick={() => void copyLink()}
        >
          {t("ui:calendar.copy")}
        </button>
        <p className="lt-action-hint">{t("ui:calendar.hint")}</p>
      </ActionMenu>
      <p className="lt-action-status" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
