import { useState } from "react";

interface CalendarButtonProps {
  /** Absolute .ics URL of the subscription feed. */
  url: string;
  /** ``icon`` is the compact topbar form; ``text`` adds copy and hint. */
  variant?: "text" | "icon";
  /** Visible label (text) and accessible name (both). */
  label?: string;
  /** Show the phone-calendar hint under the text variant. */
  hint?: boolean;
}

const DEFAULT_LABEL = "Kalender abonnieren";
export const CALENDAR_HINT =
  "Im Handy-Kalender „Abonnieren“ wählen und den Link einfügen.";

function CalendarGlyph() {
  return (
    <svg
      className="lt-calendar-glyph"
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
 * Subscribe to a calendar feed: a plain link (the phone's calendar app takes
 * over) plus, in the text form, a copy action and the hint on where to paste
 * the subscription URL.
 */
export function CalendarButton({
  url,
  variant = "text",
  label = DEFAULT_LABEL,
  hint = true,
}: CalendarButtonProps) {
  const [status, setStatus] = useState("");
  const isIcon = variant === "icon";

  const copy = async (): Promise<boolean> => {
    try {
      await navigator.clipboard.writeText(url);
      return true;
    } catch {
      const area = document.createElement("textarea");
      area.value = url;
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    }
  };

  const copyLink = async () => {
    setStatus((await copy()) ? "Link kopiert" : "Kopieren fehlgeschlagen");
  };

  return (
    <div className={isIcon ? "lt-calendar lt-calendar-icon" : "lt-calendar"}>
      <a className="lt-calendar-link" href={url} aria-label={label} title={label}>
        {isIcon ? <CalendarGlyph /> : label}
      </a>
      {!isIcon && (
        <>
          <button
            type="button"
            className="lt-calendar-copy"
            onClick={() => void copyLink()}
          >
            Link kopieren
          </button>
          {hint && <p className="lt-calendar-hint">{CALENDAR_HINT}</p>}
          <p className="lt-calendar-status" role="status" aria-live="polite">
            {status}
          </p>
        </>
      )}
    </div>
  );
}
