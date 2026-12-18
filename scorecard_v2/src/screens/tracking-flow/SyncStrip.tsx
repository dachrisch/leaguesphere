import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { GameLog } from "../../api/types";
import StrandedEntries from "../../components/StrandedEntries";
import { errorMessage } from "../../components/sheets/errors";
import { strandedNotice } from "../../session/stranded";
import type { SyncStatus } from "../../session/useSyncStatus";
import { useArmed } from "../useArmed";

/**
 * The one place the screen talks about transmission: read-only (another
 * device, an expired session), offline with what is waiting, sending, or
 * "Alles gesendet" for a moment after the queue drained. The app-bar chip
 * only carries the short state, so nothing is said twice.
 */
export function SyncStrip({
  status,
  drained,
  onResume,
  serverLog,
  deviceLog,
  canRelease = false,
  onTakeOver,
}: {
  status: SyncStatus;
  drained: boolean;
  onResume: () => void;
  /** The official log and the device's optimistic one (stranded note). */
  serverLog: GameLog;
  deviceLog: GameLog;
  /** Staff: offer "Spiel übernehmen" for a game another device holds. */
  canRelease?: boolean;
  onTakeOver?: () => Promise<void>;
}) {
  const { t } = useTranslation();
  // Taking a game over locks the other device out: the button asks once more.
  const { armed, arm, disarm } = useArmed<"takeover">();
  const confirming = armed === "takeover";
  const [takingOver, setTakingOver] = useState(false);
  const [takeOverError, setTakeOverError] = useState<string | null>(null);
  const waiting = t("ui:offline.strip.waiting", { count: status.pending });
  if (status.paused === "device" || status.paused === "auth") {
    return (
      <div
        aria-label={t("ui:offline.transferGroup")}
        className="syncstrip syncstrip-stop"
        role="status"
      >
        <p className="syncstrip-text">
          {status.paused === "device"
            ? t("ui:offline.strip.readOnly")
            : t("ui:offline.strip.writeLocked")}
          {status.paused === "device" && status.pending > 0 ? (
            <span className="syncstrip-sub syncstranded-head">
              {strandedNotice(status.pending)}
            </span>
          ) : null}
          {status.paused === "device" && confirming ? (
            <span className="syncstrip-sub">
              {t("ui:offline.strip.confirmTakeOver")}
            </span>
          ) : status.paused === "device" && !canRelease ? (
            <span className="syncstrip-sub">
              {t("ui:offline.strip.releaseByStaff")}
            </span>
          ) : null}
          {takeOverError === null ? null : (
            <span className="syncstrip-sub" role="alert">
              {takeOverError}
            </span>
          )}
        </p>
        {status.paused === "device" && status.pending > 0 ? (
          <StrandedEntries
            deviceLog={deviceLog}
            serverLog={serverLog}
            status={status}
          />
        ) : null}
        {status.paused === "device" && canRelease && onTakeOver !== undefined ? (
          <span className="syncstrip-actions">
            <button className="syncstrip-btn" onClick={onResume} type="button">
              {t("ui:offline.strip.checkAgain")}
            </button>
            <button
              className={
                confirming
                  ? "syncstrip-btn syncstrip-btn-strong is-armed"
                  : "syncstrip-btn"
              }
              disabled={takingOver}
              onClick={() => {
                if (!confirming) {
                  arm("takeover");
                  return;
                }
                disarm();
                setTakingOver(true);
                setTakeOverError(null);
                onTakeOver()
                  .catch((failure: unknown) =>
                    setTakeOverError(
                      errorMessage(
                        failure,
                        t("ui:offline.strip.takeOverError"),
                      ),
                    ),
                  )
                  .finally(() => setTakingOver(false));
              }}
              type="button"
            >
              {takingOver
                ? t("ui:offline.strip.takingOver")
                : confirming
                  ? t("ui:offline.strip.takeOver")
                  : t("ui:offline.strip.takeOverGame")}
            </button>
          </span>
        ) : (
          <button className="syncstrip-btn" onClick={onResume} type="button">
            {t("ui:offline.strip.checkAgain")}
          </button>
        )}
      </div>
    );
  }
  if (status.paused === "offline" || !status.online) {
    return (
      <div
        aria-label={t("ui:offline.transferGroup")}
        className="syncstrip syncstrip-off"
        role="status"
      >
        <p className="syncstrip-text">
          {status.pending > 0
            ? t("ui:offline.strip.offlineWaiting", { waiting })
            : t("ui:offline.strip.offlineSaved")}
        </p>
      </div>
    );
  }
  if (status.pending > 0) {
    return (
      <div
        aria-label={t("ui:offline.transferGroup")}
        className="syncstrip syncstrip-wait"
        role="status"
      >
        <p className="syncstrip-text">
          {t("ui:offline.strip.provisional", { waiting })}
        </p>
      </div>
    );
  }
  if (drained) {
    return (
      <div
        aria-label={t("ui:offline.transferGroup")}
        className="syncstrip syncstrip-ok"
        role="status"
      >
        <p className="syncstrip-text">{t("ui:offline.strip.allSent")}</p>
      </div>
    );
  }
  return null;
}
