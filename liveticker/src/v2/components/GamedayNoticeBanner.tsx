import { useTranslation } from "react-i18next";

import type { GamedayNotice } from "../types";

interface GamedayNoticeBannerProps {
  notice: GamedayNotice | null;
}

/**
 * The public notice (or cancellation) of a gameday, above the ticker.
 *
 * A cancelled gameday is an alert (it interrupts), an info notice a polite
 * status. The kind labels come from the ui catalog.
 */
export function GamedayNoticeBanner({ notice }: GamedayNoticeBannerProps) {
  const { t } = useTranslation();
  if (notice === null) {
    return null;
  }
  const cancelled = notice.kind === "cancel";
  const kind = cancelled ? t("notice.cancel") : t("notice.info");
  return (
    <section
      className={cancelled ? "lt-notice lt-notice-cancel" : "lt-notice lt-notice-info"}
      role={cancelled ? "alert" : "status"}
      aria-label={kind}
    >
      <p className="lt-notice-kind">{kind}</p>
      <p className="lt-notice-message">{notice.message}</p>
    </section>
  );
}
