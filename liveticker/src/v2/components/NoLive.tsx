import { useTranslation } from "react-i18next";

import type { Game } from "../types";
import { formatBerlinClock, teamDisplayName } from "../format";
import { isDelayed, minutesUntil } from "../selectors";
import { FollowTeamButton } from "./FollowTeamButton";

interface NoLiveProps {
  next: Game | null;
  now: Date;
  /** The gameday is cancelled: no kickoff, countdown or delay messaging. */
  cancelled?: boolean;
}

/** Same window as the list and nav badges: beyond it a clock time reads better. */
const SOON_WITHIN_MINUTES = 90;

/** The lead of the "Als Nächstes" section while no game is running. */
export function NoLive({ next, now, cancelled = false }: NoLiveProps) {
  const { t } = useTranslation();
  if (cancelled) {
    return (
      <section
        className="lt-no-live lt-no-live-cancelled"
        aria-label={t("ui:noLive.cancelledAria")}
      >
        <div className="lt-no-live-head">
          <div>
            <p className="lt-kicker">{t("ui:noLive.cancelledKicker")}</p>
            <h2>{t("ui:noLive.cancelledTitle")}</h2>
          </div>
        </div>
        <p className="lt-status">{t("ui:noLive.cancelledStatus")}</p>
      </section>
    );
  }
  const delayed = next !== null && isDelayed(next, now);
  const remaining = next !== null && !delayed ? minutesUntil(next, now) : null;
  const countdown =
    next !== null && remaining !== null
      ? remaining > SOON_WITHIN_MINUTES
        ? formatBerlinClock(next.scheduled_at)
        : t("ui:noLive.inMinutes", { count: remaining })
      : null;
  const teams = next
    ? [
        { id: next.home.id, name: teamDisplayName(next.home) },
        { id: next.away.id, name: teamDisplayName(next.away) },
      ]
    : [];

  return (
    <section className="lt-no-live" aria-label={t("ui:noLive.aria")}>
      <div className="lt-no-live-head">
        <div>
          <p className="lt-kicker">{t("ui:noLive.kicker")}</p>
          <h2>{t("ui:noLive.nextGame")}</h2>
          {next && (
            <p className="lt-context-meta">
              {formatBerlinClock(next.scheduled_at)} · {t("ui:common.field", { field: next.field })} ·{" "}
              {teamDisplayName(next.home)} – {teamDisplayName(next.away)}
            </p>
          )}
        </div>
        {next && (
          <div className="lt-no-live-side">
            {delayed ? (
              <p className="lt-delayed-badge">{t("ui:noLive.delayed")}</p>
            ) : (
              countdown !== null && <p className="lt-countdown">{countdown}</p>
            )}
            <FollowTeamButton teams={teams} />
          </div>
        )}
      </div>
      <p className="lt-status">{t("ui:noLive.status")}</p>
    </section>
  );
}
