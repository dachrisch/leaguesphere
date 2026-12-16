import { useEffect, useState } from "react";

import {
  clearPreferences,
  currentSubscription,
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
  PREFERENCE_LABELS,
  type PermissionState,
  type PushConfig,
  type PushPreferences,
  type StoredPreferences,
} from "../push";

interface NotificationPreferencesProps {
  teams: { id: number; name: string }[];
  onClose: () => void;
}

/**
 * The follow sheet: pick teams, enable notifications once, then tune the
 * switches. Nothing here asks for the browser permission on its own -- the
 * "Benachrichtigungen aktivieren" button is the only trigger (the plan's
 * explicit-gesture rule). German literals match the rest of v2; there is no
 * i18n framework in this app yet.
 */
export function NotificationPreferences({
  teams,
  onClose,
}: NotificationPreferencesProps) {
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [permission, setPermission] = useState<PermissionState>(() =>
    permissionState(),
  );
  const [subscription, setSubscription] = useState<PushSubscription | null>(
    null,
  );
  const [stored, setStored] = useState<StoredPreferences>(loadPreferences);
  const [message, setMessage] = useState("");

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
      .catch(() => setSubscription(null));
  }, []);

  const sync = async (next: StoredPreferences) => {
    if (subscription === null) {
      return;
    }
    await saveSubscription(
      subscriptionPayload(subscription.toJSON(), next),
    );
  };

  const persist = async (next: StoredPreferences) => {
    setStored(next);
    storePreferences(next);
    try {
      await sync(next);
      setMessage("Gespeichert.");
    } catch {
      setMessage("Speichern fehlgeschlagen.");
    }
  };

  const toggleTeam = (teamId: number) => {
    const teamIds = stored.teamIds.includes(teamId)
      ? stored.teamIds.filter((id) => id !== teamId)
      : [...stored.teamIds, teamId];
    void persist({ ...stored, teamIds });
  };

  const togglePreference = (key: keyof PushPreferences) => {
    void persist({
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
      setMessage("Benachrichtigungen aktiviert.");
    } catch {
      setMessage("Benachrichtigungen konnten nicht aktiviert werden.");
    }
  };

  const remove = async (current: PushSubscription) => {
    try {
      await unsubscribeFromPush(current);
      await removeSubscription(current.endpoint);
      setSubscription(null);
      setStored(loadPreferences());
      clearPreferences();
      setMessage("Benachrichtigungen entfernt.");
    } catch {
      setMessage("Benachrichtigungen konnten nicht entfernt werden.");
    }
  };

  const following = teams.filter((team) => stored.teamIds.includes(team.id));

  return (
    <section
      className="lt-sheet"
      role="dialog"
      aria-modal="true"
      aria-label="Benachrichtigungen"
    >
      <h2
        className="lt-sheet-title"
        tabIndex={-1}
        ref={(node) => {
          // Focus the sheet when it opens so keyboard and screen-reader users
          // land inside the dialog; React calls the ref with null on unmount.
          if (node !== null) {
            node.focus();
          }
        }}
      >
        Benachrichtigungen
      </h2>

      {config === null && <p className="lt-sheet-note">Lade Benachrichtigungen …</p>}
      {config !== null && !config.enabled && (
        <p className="lt-sheet-note">
          Benachrichtigungen sind für den Ticker nicht eingerichtet.
        </p>
      )}
      {config !== null &&
        config.enabled &&
        isIosNeedingInstall(navigator.userAgent, isStandalone()) && (
          <p className="lt-sheet-note">
            Zum Home-Bildschirm hinzufügen, dann Benachrichtigungen aktivieren.
          </p>
        )}
      {config !== null &&
        config.enabled &&
        !isIosNeedingInstall(navigator.userAgent, isStandalone()) &&
        permission === "unsupported" && (
          <p className="lt-sheet-note">
            Dieser Browser unterstützt keine Benachrichtigungen.
          </p>
        )}
      {config !== null &&
        config.enabled &&
        !isIosNeedingInstall(navigator.userAgent, isStandalone()) &&
        permission !== "unsupported" && (
          <>
            <ul className="lt-sheet-teams" aria-label="Teams">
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
              <p className="lt-sheet-note">
                Benachrichtigungen sind im Browser blockiert. In den
                Website-Einstellungen erlauben und die Seite neu laden.
              </p>
            )}

            {permission !== "denied" &&
              (subscription === null ? (
                <button
                  type="button"
                  className="lt-sheet-primary"
                  disabled={stored.teamIds.length === 0}
                  onClick={() => void enable()}
                >
                  Benachrichtigungen aktivieren
                </button>
              ) : (
                <>
                  {following.length > 0 && (
                    <p className="lt-sheet-note">
                      Gefolgt: {following.map((team) => team.name).join(", ")}
                    </p>
                  )}
                  <fieldset className="lt-sheet-switches">
                    <legend>Wann benachrichtigen?</legend>
                    {(Object.keys(PREFERENCE_LABELS) as (keyof PushPreferences)[]).map(
                      (key) => (
                        <label key={key}>
                          <input
                            type="checkbox"
                            checked={stored.preferences[key]}
                            onChange={() => togglePreference(key)}
                          />
                          {PREFERENCE_LABELS[key]}
                        </label>
                      ),
                    )}
                  </fieldset>
                  <button
                    type="button"
                    className="lt-sheet-danger"
                    onClick={() => void remove(subscription)}
                  >
                    Alle Benachrichtigungen entfernen
                  </button>
                </>
              ))}
          </>
        )}

      <p className="lt-sheet-status" role="status" aria-live="polite">
        {message}
      </p>
      <button type="button" className="lt-sheet-close" onClick={onClose}>
        Schließen
      </button>
    </section>
  );
}
