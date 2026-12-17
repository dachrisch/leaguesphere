import type { GamedayNotice } from "../types";

interface GamedayNoticeBannerProps {
  notice: GamedayNotice | null;
}

/**
 * The public notice (or cancellation) of a gameday, above the ticker.
 *
 * A cancelled gameday is an alert (it interrupts), an info notice a polite
 * status. German literals match the rest of v2, which has no i18n framework.
 */
export function GamedayNoticeBanner({ notice }: GamedayNoticeBannerProps) {
  if (notice === null) {
    return null;
  }
  const cancelled = notice.kind === "cancel";
  return (
    <section
      className={cancelled ? "lt-notice lt-notice-cancel" : "lt-notice lt-notice-info"}
      role={cancelled ? "alert" : "status"}
      aria-label={cancelled ? "Absage" : "Hinweis"}
    >
      <p className="lt-notice-kind">{cancelled ? "Absage" : "Hinweis"}</p>
      <p className="lt-notice-message">{notice.message}</p>
    </section>
  );
}
