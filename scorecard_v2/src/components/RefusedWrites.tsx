/**
 * The entries the server refused after a role change (R64).
 *
 * A 403 the new rules answer — the official lost `game.score`, the game was
 * reassigned, the league switched — is terminal. These rows are shown with the
 * game they belong to (and the active league around them), kept on the device
 * and offered as an export. They are deliberately *not* offered for a retry:
 * the same payload will never be accepted, and a retry is how a refused entry
 * would be replayed. Dropping stays, as the official's deliberate choice, after
 * the export if they want to keep it.
 */
import { requestAccessUrl } from "ls-client";
import { useTranslation } from "react-i18next";

import {
  refusalExport,
  refusalNotice,
  refusalWhy,
  refusedGameLabel,
  type RefusedGame,
} from "../offline/refusal";
import { opLabel } from "../offline/opLabel";
import type { SyncStatus } from "../session/useSyncStatus";

export default function RefusedWrites({
  status,
  games = [],
  league = null,
}: {
  status: SyncStatus;
  /** The gameday's loaded games, to name each refusal's game. */
  games?: readonly RefusedGame[];
  /** The active league (the gameday's) beside the game. */
  league?: string | null;
}) {
  const { t } = useTranslation();
  const ops = status.refusedOps;
  if (ops.length === 0) {
    return null;
  }

  return (
    <section aria-label={t("ui:offline.refusal.section")} className="syncfailed">
      <p className="syncfailed-head">{refusalNotice(ops.length)}</p>
      <p className="syncwhy">{refusalWhy()}</p>
      {league === null || league.trim() === "" ? null : (
        <p className="syncwhy">
          {t("ui:offline.refusal.league", { league })}
        </p>
      )}
      <ul className="syncfailed-list">
        {ops.map((op) => (
          <li className="syncfailed-row" key={op.id}>
            <span className="syncfailed-op">{opLabel(op.kind)}</span>
            <span className="syncfailed-reason">
              {refusedGameLabel(op, games)} ·{" "}
              {op.refusedReason ?? t("ui:offline.refusal.unknownReason")}
            </span>
            <span className="syncfailed-actions">
              {op.refusedAction && op.refusedScope ? (
                <a
                  className="synclink"
                  href={requestAccessUrl({
                    action: op.refusedAction,
                    scope: op.refusedScope,
                  })}
                >
                  {t("ui:offline.refusal.requestAccess")}
                </a>
              ) : null}
              <button
                className="synclink"
                onClick={() => void status.drop(op.id)}
                type="button"
              >
                {t("ui:offline.discard")}
              </button>
            </span>
          </li>
        ))}
      </ul>
      <details className="syncexport">
        <summary>{t("ui:offline.refusal.export")}</summary>
        <pre>{refusalExport(ops, { games, league })}</pre>
      </details>
    </section>
  );
}
