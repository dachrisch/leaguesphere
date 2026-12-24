import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { useTranslation } from "react-i18next";

import {
  clearPreferences,
  currentSubscription,
  emptyPreferences,
  fetchPushConfig,
  isIosNeedingInstall,
  isStandalone,
  loadPreferences,
  permissionState,
  removeSubscription,
  saveSubscription,
  storePreferences,
  subscribeToPush,
  subscriptionPayload,
  unsubscribeFromPush,
  type PermissionState,
  type PushConfig,
  type PushPreferences,
  type StoredPreferences,
} from "../push";

//: Elements the modal may move focus to (its heading is tabindex -1).
const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

/** Catalog keys of the preference switches, in display order. */
const PREFERENCE_LABELS: Record<keyof PushPreferences, string> = {
  kickoff: "notifications.preference.kickoff",
  touchdown: "notifications.preference.touchdown",
  final: "notifications.preference.final",
};

interface NotificationPreferencesProps {
  teams: { id: number; name: string }[];
  onClose: () => void;
}

/**
 * The follow sheet: pick teams, enable notifications once, then tune the
 * switches. Nothing here asks for the browser permission on its own -- the
 * "Benachrichtigungen aktivieren" button is the only trigger (the plan's
 * explicit-gesture rule). Every visible string comes from the ui catalog.
 */
export function NotificationPreferences({
  teams,
  onClose,
}: NotificationPreferencesProps) {
  const { t } = useTranslation();
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [permission, setPermission] = useState<PermissionState>(() =>
    permissionState(),
  );
  const [subscription, setSubscription] = useState<PushSubscription | null>(
    null,
  );
  const [stored, setStored] = useState<StoredPreferences>(loadPreferences);
  const [message, setMessage] = useState("");
  //: Serialises the subscription upserts (see persist).
  const queue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    fetchPushConfig()
      .then(setConfig)
      .catch(() => setConfig({ enabled: false, vapid_public_key: "" }));
    // A subscription can outlive its server row (the worker renewed it, or a
    // push service rotated it): re-upsert it with the device's stored
    // preferences instead of silently receiving nothing.
    currentSubscription()
      .then((current) => {
        setSubscription(current);
        if (current !== null) {
          void saveSubscription(
            subscriptionPayload(current.toJSON(), loadPreferences()),
          ).catch(() => undefined);
        }
      })
      .catch(() => {
        setSubscription(null);
        setMessage(t("notifications.unreachable"));
      });
  }, [t]);

  const sync = async (next: StoredPreferences) => {
    if (subscription === null) {
      return;
    }
    await saveSubscription(
      subscriptionPayload(subscription.toJSON(), next),
    );
  };

  const persist = (next: StoredPreferences) => {
    setStored(next);
    storePreferences(next);
    // Serialise the upserts: two quick toggles must not race, the later
    // state has to be the one the server ends with.
    queue.current = queue.current
      .then(() => sync(next))
      .then(() => setMessage(t("notifications.saved")))
      .catch(() => setMessage(t("notifications.saveFailed")));
  };

  const toggleTeam = (teamId: number) => {
    const teamIds = stored.teamIds.includes(teamId)
      ? stored.teamIds.filter((id) => id !== teamId)
      : [...stored.teamIds, teamId];
    persist({ ...stored, teamIds });
  };

  const togglePreference = (key: keyof PushPreferences) => {
    persist({
      ...stored,
      preferences: { ...stored.preferences, [key]: !stored.preferences[key] },
    });
  };

  const enable = async () => {
    const answer = await window.Notification.requestPermission();
    setPermission(answer);
    if (answer !== "granted" || config === null) {
      return;
    }
    try {
      const next = await subscribeToPush(config.vapid_public_key);
      setSubscription(next);
      await saveSubscription(subscriptionPayload(next.toJSON(), stored));
      setMessage(t("notifications.enabled"));
    } catch {
      setMessage(t("notifications.enableFailed"));
    }
  };

  const remove = async (current: PushSubscription) => {
    try {
      await unsubscribeFromPush(current);
      await removeSubscription(current.endpoint);
      setSubscription(null);
      clearPreferences();
      setStored(emptyPreferences());
      setMessage(t("notifications.removed"));
    } catch {
      setMessage(t("notifications.removeFailed"));
    }
  };

  const following = teams.filter((team) => stored.teamIds.includes(team.id));

  const focusHeading = useCallback((node: HTMLHeadingElement | null) => {
    // Stable across renders ([] deps): React only calls it on mount/unmount,
    // so toggling a team or a switch cannot pull the focus back here.
    if (node !== null) {
      node.focus();
    }
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape") {
      onClose();
      return;
    }
    if (event.key !== "Tab") {
      return;
    }
    // The sheet is aria-modal: keep Tab inside it (a small focus loop).
    const focusable = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(FOCUSABLE),
    );
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return (
    <section
      className="lt-sheet"
      role="dialog"
      aria-modal="true"
      aria-label={t("notifications.title")}
      onKeyDown={onKeyDown}
    >
      <h2 className="lt-sheet-title" tabIndex={-1} ref={focusHeading}>
        {t("notifications.title")}
      </h2>

      {config === null && (
        <p className="lt-sheet-note">{t("notifications.loading")}</p>
      )}
      {config !== null && !config.enabled && (
        <p className="lt-sheet-note">{t("notifications.notConfigured")}</p>
      )}
      {config !== null &&
        config.enabled &&
        isIosNeedingInstall(navigator.userAgent, isStandalone()) && (
          <p className="lt-sheet-note">{t("notifications.iosInstall")}</p>
        )}
      {config !== null &&
        config.enabled &&
        !isIosNeedingInstall(navigator.userAgent, isStandalone()) &&
        permission === "unsupported" && (
          <p className="lt-sheet-note">{t("notifications.unsupported")}</p>
        )}
      {config !== null &&
        config.enabled &&
        !isIosNeedingInstall(navigator.userAgent, isStandalone()) &&
        permission !== "unsupported" && (
          <>
            <ul className="lt-sheet-teams" aria-label={t("notifications.teams")}>
              {teams.map((team) => (
                <li key={team.id}>
                  <button
                    type="button"
                    className="lt-sheet-team"
                    aria-pressed={stored.teamIds.includes(team.id)}
                    onClick={() => toggleTeam(team.id)}
                  >
                    {team.name}
                  </button>
                </li>
              ))}
            </ul>

            {permission === "denied" && (
              <p className="lt-sheet-note">{t("notifications.blocked")}</p>
            )}

            {permission !== "denied" &&
              (subscription === null ? (
                <button
                  type="button"
                  className="lt-sheet-primary"
                  disabled={stored.teamIds.length === 0}
                  onClick={() => void enable()}
                >
                  {t("notifications.enable")}
                </button>
              ) : (
                <>
                  {following.length > 0 && (
                    <p className="lt-sheet-note">
                      {t("notifications.following", {
                        teams: following.map((team) => team.name).join(", "),
                      })}
                    </p>
                  )}
                  <fieldset className="lt-sheet-switches">
                    <legend>{t("notifications.when")}</legend>
                    {(Object.keys(PREFERENCE_LABELS) as (keyof PushPreferences)[]).map(
                      (key) => (
                        <label key={key}>
                          <input
                            type="checkbox"
                            checked={stored.preferences[key]}
                            onChange={() => togglePreference(key)}
                          />
                          {t(PREFERENCE_LABELS[key])}
                        </label>
                      ),
                    )}
                  </fieldset>
                  <button
                    type="button"
                    className="lt-sheet-danger"
                    onClick={() => void remove(subscription)}
                  >
                    {t("notifications.removeAll")}
                  </button>
                </>
              ))}
          </>
        )}

      <p className="lt-sheet-status" role="status" aria-live="polite">
        {message}
      </p>
      <button type="button" className="lt-sheet-close" onClick={onClose}>
        {t("notifications.close")}
      </button>
    </section>
  );
}
