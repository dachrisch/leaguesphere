import { labelOf } from "ls-client";

/**
 * Web Push plumbing for the v2 ticker (F2.3).
 *
 * Everything that needs a browser API takes it as an argument or a default, so
 * the permission/install rules and the API calls are unit-testable in jsdom
 * without a real service worker. The subscription endpoint is the identity:
 * no account, no cookies, and the preferences live on the device (localStorage)
 * and in the anonymous subscription row.
 */

export interface PushConfig {
  enabled: boolean;
  vapid_public_key: string;
}

export interface PushPreferences {
  kickoff: boolean;
  touchdown: boolean;
  final: boolean;
}

export interface StoredPreferences {
  teamIds: number[];
  preferences: PushPreferences;
}

export type PermissionState = "unsupported" | "default" | "granted" | "denied";

export const DEFAULT_PREFERENCES: PushPreferences = {
  kickoff: true,
  touchdown: true,
  final: true,
};
export const PREFERENCES_KEY = "lt-push-preferences";
export const CONFIG_URL = "/api/liveticker/push/config/";
export const SUBSCRIPTIONS_URL = "/api/liveticker/push/subscriptions/";
export const UNSUBSCRIBE_URL = "/api/liveticker/push/subscriptions/unsubscribe/";

export const PREFERENCE_LABELS: Record<keyof PushPreferences, string> = {
  kickoff: "Anstoß",
  touchdown: labelOf("touchdown"),
  final: "Endstand",
};

export function emptyPreferences(): StoredPreferences {
  return { teamIds: [], preferences: { ...DEFAULT_PREFERENCES } };
}

/** Whether this browser can do Web Push at all, and its permission. */
export function permissionState(
  win: Window & typeof globalThis = window,
  nav: Navigator = navigator,
): PermissionState {
  if (
    typeof win.Notification === "undefined" ||
    !("serviceWorker" in nav) ||
    typeof win.PushManager === "undefined"
  ) {
    return "unsupported";
  }
  return win.Notification.permission as PermissionState;
}

/** Whether the page already runs as an installed app (home screen). */
export function isStandalone(
  win: Window = window,
  nav: Navigator = navigator,
): boolean {
  const media = win.matchMedia("(display-mode: standalone)");
  return (
    media.matches || (nav as Navigator & { standalone?: boolean }).standalone === true
  );
}

/**
 * iOS only delivers Web Push to a home-screen app: Safari in a tab has no
 * PushManager, and the user must add the site first.
 */
export function isIosNeedingInstall(
  userAgent: string,
  standalone: boolean,
): boolean {
  return /iPad|iPhone|iPod/.test(userAgent) && !standalone;
}

/** The `applicationServerKey` bytes of a base64url VAPID public key. */
export function urlBase64ToUint8Array(
  base64String: string,
): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding)
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const raw = window.atob(base64);
  const output = new Uint8Array(new ArrayBuffer(raw.length));
  for (let index = 0; index < raw.length; index += 1) {
    output[index] = raw.charCodeAt(index);
  }
  return output;
}

/** How long a worker registration may take before the UI gives up. */
export const READY_TIMEOUT_MS = 5000;

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(
      () => reject(new Error("service worker not ready")),
      ms,
    );
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      },
    );
  });
}

export async function fetchPushConfig(
  fetchImpl: typeof fetch = fetch,
): Promise<PushConfig> {
  const response = await fetchImpl(CONFIG_URL, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Push-Konfiguration antwortet mit ${response.status}`);
  }
  return (await response.json()) as PushConfig;
}

/** The device's current subscription, if the worker is ready and one exists. */
export async function currentSubscription(
  nav: Navigator = navigator,
): Promise<PushSubscription | null> {
  if (!("serviceWorker" in nav)) {
    return null;
  }
  const registration = await withTimeout(
    nav.serviceWorker.ready,
    READY_TIMEOUT_MS,
  );
  return registration.pushManager.getSubscription();
}

export async function subscribeToPush(
  vapidKey: string,
  nav: Navigator = navigator,
): Promise<PushSubscription> {
  const registration = await withTimeout(
    nav.serviceWorker.ready,
    READY_TIMEOUT_MS,
  );
  return registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(vapidKey),
  });
}

export async function unsubscribeFromPush(
  subscription: PushSubscription,
): Promise<void> {
  await subscription.unsubscribe();
}

export interface SubscriptionPayload {
  endpoint: string;
  keys: { p256dh: string; auth: string };
  team_ids: number[];
  preferences: PushPreferences;
}

export function subscriptionPayload(
  subscription: PushSubscriptionJSON,
  stored: StoredPreferences,
): SubscriptionPayload {
  return {
    endpoint: subscription.endpoint ?? "",
    keys: (subscription.keys ?? {}) as { p256dh: string; auth: string },
    team_ids: stored.teamIds,
    preferences: stored.preferences,
  };
}

export async function saveSubscription(
  payload: SubscriptionPayload,
  fetchImpl: typeof fetch = fetch,
): Promise<void> {
  const response = await fetchImpl(SUBSCRIPTIONS_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`Abo speichern antwortet mit ${response.status}`);
  }
}

export async function removeSubscription(
  endpoint: string,
  fetchImpl: typeof fetch = fetch,
): Promise<void> {
  const response = await fetchImpl(UNSUBSCRIBE_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ endpoint }),
  });
  if (!response.ok) {
    throw new Error(`Abo entfernen antwortet mit ${response.status}`);
  }
}

/** Device-local preferences; a blocked/absent storage reads as empty. */
export function loadPreferences(
  storage: Storage = window.localStorage,
): StoredPreferences {
  try {
    const raw = storage.getItem(PREFERENCES_KEY);
    if (raw === null) {
      return emptyPreferences();
    }
    const parsed = JSON.parse(raw) as Partial<StoredPreferences>;
    // Stored JSON is not trusted: a hand-edited or half-written value must
    // degrade to a usable shape, never leak a wrong type into the UI.
    const teamIds = Array.isArray(parsed.teamIds)
      ? parsed.teamIds.filter((id) => typeof id === "number")
      : [];
    const preferences = { ...DEFAULT_PREFERENCES };
    if (parsed.preferences && typeof parsed.preferences === "object") {
      for (const key of Object.keys(DEFAULT_PREFERENCES) as (keyof PushPreferences)[]) {
        const value = parsed.preferences[key];
        if (typeof value === "boolean") {
          preferences[key] = value;
        }
      }
    }
    return { teamIds, preferences };
  } catch {
    return emptyPreferences();
  }
}

export function storePreferences(
  stored: StoredPreferences,
  storage: Storage = window.localStorage,
): void {
  try {
    storage.setItem(PREFERENCES_KEY, JSON.stringify(stored));
  } catch {
    // Private mode / quota: the server row still holds the state.
  }
}

export function clearPreferences(
  storage: Storage = window.localStorage,
): void {
  try {
    storage.removeItem(PREFERENCES_KEY);
  } catch {
    // Nothing to clear when storage is blocked.
  }
}
