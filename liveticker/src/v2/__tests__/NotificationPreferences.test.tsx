import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "../../i18n/testConfig";
import { NotificationPreferences } from "../components/NotificationPreferences";
import {
  CONFIG_URL,
  PREFERENCES_KEY,
  SUBSCRIPTIONS_URL,
  UNSUBSCRIBE_URL,
} from "../push";

const ENDPOINT = "https://push.example.com/subscription/test";
const P256DH = "AQEBAQ";
const AUTH = "AgICAg";
const TEAMS = [
  { id: 1, name: "BBS" },
  { id: 2, name: "VAN" },
];

function json(payload: unknown, ok = true) {
  return { ok, status: ok ? 200 : 500, json: async () => payload };
}

function fakeSubscription() {
  return {
    endpoint: ENDPOINT,
    toJSON: () => ({
      endpoint: ENDPOINT,
      keys: { p256dh: P256DH, auth: AUTH },
    }),
    unsubscribe: vi.fn(async () => true),
  };
}

interface FetchPlan {
  config?: { enabled: boolean; vapid_public_key: string } | "reject";
  save?: "ok" | "fail";
}

function stubFetch(plan: FetchPlan = {}) {
  const fetchMock = vi.fn(async (url: string) => {
    if (url === CONFIG_URL) {
      if (plan.config === "reject") throw new Error("offline");
      return json(plan.config ?? { enabled: true, vapid_public_key: "key" });
    }
    if (url === SUBSCRIPTIONS_URL) {
      if (plan.save === "fail") return json({}, false);
      return json({ id: "1" });
    }
    if (url === UNSUBSCRIBE_URL) {
      return { ok: true, status: 204, json: async () => ({}) };
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

interface WorkerOptions {
  current?: unknown;
  next?: unknown;
  getRejects?: boolean;
  subscribeRejects?: boolean;
}

function stubServiceWorker(options: WorkerOptions = {}) {
  const getSubscription = options.getRejects
    ? vi.fn(async () => {
        throw new Error("worker not ready");
      })
    : vi.fn(async () => options.current ?? null);
  const subscribe = options.subscribeRejects
    ? vi.fn(async () => {
        throw new Error("no key");
      })
    : vi.fn(async () => options.next ?? fakeSubscription());
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      ready: Promise.resolve({
        pushManager: { getSubscription, subscribe },
      }),
    },
  });
  return { getSubscription, subscribe };
}

function stubNotification(permission: string, answer: string = permission) {
  const requestPermission = vi.fn(async () => answer);
  vi.stubGlobal("Notification", { permission, requestPermission });
  vi.stubGlobal("PushManager", class {});
  return requestPermission;
}

function stubUserAgent(value: string) {
  Object.defineProperty(navigator, "userAgent", {
    configurable: true,
    value,
  });
}

function renderSheet(onClose = vi.fn()) {
  render(<NotificationPreferences teams={TEAMS} onClose={onClose} />);
  return onClose;
}

const savedBodies = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls
    .filter(([url]) => url === SUBSCRIPTIONS_URL)
    .map(([, init]) => JSON.parse((init as { body: string }).body));

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));
});

afterEach(() => {
  vi.unstubAllGlobals();
  delete (navigator as { serviceWorker?: unknown }).serviceWorker;
  delete (navigator as { userAgent?: unknown }).userAgent;
});

describe("NotificationPreferences", () => {
  it("is an accessible dialog with a focused heading", async () => {
    stubFetch({ config: { enabled: false, vapid_public_key: "" } });
    stubServiceWorker();
    stubNotification("granted");

    const { unmount } = render(
      <NotificationPreferences teams={TEAMS} onClose={vi.fn()} />,
    );

    expect(screen.getByRole("dialog", { name: "Benachrichtigungen" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Benachrichtigungen" }),
    ).toHaveFocus();
    await screen.findByText(/nicht eingerichtet/);
    // Unmounting calls the ref with null: the other side of its guard.
    expect(() => unmount()).not.toThrow();
  });

  it("says the feature is not configured", async () => {
    stubFetch({ config: { enabled: false, vapid_public_key: "" } });
    stubServiceWorker();
    stubNotification("granted");

    renderSheet();

    expect(await screen.findByText(/nicht eingerichtet/)).toBeInTheDocument();
  });

  it("asks iOS users to install the app first", async () => {
    stubFetch();
    stubServiceWorker();
    stubNotification("granted");
    stubUserAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)");

    renderSheet();

    expect(
      await screen.findByText(
        "Zum Home-Bildschirm hinzufügen, dann Benachrichtigungen aktivieren.",
      ),
    ).toBeInTheDocument();
  });

  it("says when the browser cannot show notifications", async () => {
    stubFetch();
    stubServiceWorker();
    // No PushManager / Notification stubs: jsdom is a plain unsupported browser.
    renderSheet();

    expect(
      await screen.findByText(/unterstützt keine Benachrichtigungen/),
    ).toBeInTheDocument();
  });

  it("explains blocked notifications", async () => {
    stubFetch();
    stubServiceWorker();
    stubNotification("denied");

    renderSheet();

    expect(await screen.findByText(/im Browser blockiert/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Benachrichtigungen aktivieren" }),
    ).not.toBeInTheDocument();
  });

  it("subscribes only after an explicit action", async () => {
    const fetchMock = stubFetch();
    const { subscribe } = stubServiceWorker();
    const requestPermission = stubNotification("default", "granted");

    renderSheet();
    const activate = await screen.findByRole("button", {
      name: "Benachrichtigungen aktivieren",
    });
    expect(activate).toBeDisabled();
    expect(requestPermission).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "BBS" }));
    expect(activate).toBeEnabled();
    await userEvent.click(activate);

    await waitFor(() => expect(subscribe).toHaveBeenCalled());
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Benachrichtigungen aktiviert.")).toBeInTheDocument();
    const bodies = savedBodies(fetchMock);
    expect(bodies.at(-1)).toEqual({
      endpoint: ENDPOINT,
      keys: { p256dh: P256DH, auth: AUTH },
      team_ids: [1],
      preferences: { kickoff: true, touchdown: true, final: true },
    });
    expect(await screen.findByText("Wann benachrichtigen?")).toBeInTheDocument();
  });

  it("stays unsubscribed when the permission is refused", async () => {
    const fetchMock = stubFetch();
    const { subscribe } = stubServiceWorker();
    stubNotification("default", "denied");

    renderSheet();
    await userEvent.click(await screen.findByRole("button", { name: "BBS" }));
    await userEvent.click(
      screen.getByRole("button", { name: "Benachrichtigungen aktivieren" }),
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(subscribe).not.toHaveBeenCalled();
    expect(savedBodies(fetchMock)).toEqual([]);
  });

  it("reports a failed subscription", async () => {
    stubFetch();
    stubServiceWorker({ subscribeRejects: true });
    stubNotification("default", "granted");

    renderSheet();
    await userEvent.click(await screen.findByRole("button", { name: "BBS" }));
    await userEvent.click(
      screen.getByRole("button", { name: "Benachrichtigungen aktivieren" }),
    );

    expect(
      await screen.findByText("Benachrichtigungen konnten nicht aktiviert werden."),
    ).toBeInTheDocument();
  });

  it("re-syncs an existing subscription on mount", async () => {
    const fetchMock = stubFetch();
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");

    renderSheet();

    await waitFor(() => expect(savedBodies(fetchMock)).toHaveLength(1));
    expect(await screen.findByText("Wann benachrichtigen?")).toBeInTheDocument();
  });

  it("tolerates a failed self-heal sync", async () => {
    stubFetch({ save: "fail" });
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");

    renderSheet();

    expect(await screen.findByText("Wann benachrichtigen?")).toBeInTheDocument();
  });

  it("syncs a followed team of an existing subscription", async () => {
    const fetchMock = stubFetch();
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(screen.getByRole("button", { name: "BBS" }));

    await waitFor(() =>
      expect(savedBodies(fetchMock).at(-1)?.team_ids).toEqual([1]),
    );
    expect(await screen.findByText("Gespeichert.")).toBeInTheDocument();

    // Following the same team again removes it.
    await userEvent.click(screen.getByRole("button", { name: "BBS" }));
    await waitFor(() =>
      expect(savedBodies(fetchMock).at(-1)?.team_ids).toEqual([]),
    );
  });

  it("syncs a preference switch", async () => {
    const fetchMock = stubFetch();
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(screen.getByRole("checkbox", { name: "Endstand" }));

    await waitFor(() =>
      expect(savedBodies(fetchMock).at(-1)?.preferences.final).toBe(false),
    );
  });

  it("reports a failed save", async () => {
    stubFetch({ save: "fail" });
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(screen.getByRole("button", { name: "BBS" }));

    expect(await screen.findByText("Speichern fehlgeschlagen.")).toBeInTheDocument();
  });

  it("removes the subscription and the device preferences", async () => {
    const fetchMock = stubFetch();
    const subscription = fakeSubscription();
    stubServiceWorker({ current: subscription });
    stubNotification("granted");
    window.localStorage.setItem(
      PREFERENCES_KEY,
      JSON.stringify({ teamIds: [1], preferences: { kickoff: true, touchdown: true, final: true } }),
    );

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(
      screen.getByRole("button", { name: "Alle Benachrichtigungen entfernen" }),
    );

    expect(subscription.unsubscribe).toHaveBeenCalled();
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        UNSUBSCRIBE_URL,
        expect.objectContaining({ method: "POST" }),
      ),
    );
    expect(await screen.findByText("Benachrichtigungen entfernt.")).toBeInTheDocument();
    expect(window.localStorage.getItem(PREFERENCES_KEY)).toBeNull();
  });

  it("does not resurrect removed teams when re-enabling in the same sheet", async () => {
    const fetchMock = stubFetch();
    const existing = fakeSubscription();
    const next = fakeSubscription();
    stubServiceWorker({ current: existing, next });
    stubNotification("granted");
    window.localStorage.setItem(
      PREFERENCES_KEY,
      JSON.stringify({
        teamIds: [1],
        preferences: { kickoff: true, touchdown: true, final: true },
      }),
    );

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(
      screen.getByRole("button", { name: "Alle Benachrichtigungen entfernen" }),
    );
    await screen.findByText("Benachrichtigungen entfernt.");

    await userEvent.click(screen.getByRole("button", { name: "VAN" }));
    await userEvent.click(
      screen.getByRole("button", { name: "Benachrichtigungen aktivieren" }),
    );

    await waitFor(() =>
      expect(savedBodies(fetchMock).at(-1)?.team_ids).toEqual([2]),
    );
  });

  it("reports a failed removal", async () => {
    stubFetch();
    const subscription = fakeSubscription();
    subscription.unsubscribe.mockRejectedValueOnce(new Error("busy"));
    stubServiceWorker({ current: subscription });
    stubNotification("granted");

    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    await userEvent.click(
      screen.getByRole("button", { name: "Alle Benachrichtigungen entfernen" }),
    );

    expect(
      await screen.findByText("Benachrichtigungen konnten nicht entfernt werden."),
    ).toBeInTheDocument();
  });

  it("falls back when the config request fails", async () => {
    stubFetch({ config: "reject" });
    stubServiceWorker();
    stubNotification("granted");

    renderSheet();

    expect(await screen.findByText(/nicht eingerichtet/)).toBeInTheDocument();
  });

  it("falls back when the subscription read fails", async () => {
    stubFetch();
    stubServiceWorker({ getRejects: true });
    stubNotification("granted");

    renderSheet();

    expect(
      await screen.findByRole("button", { name: "Benachrichtigungen aktivieren" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(
        "Benachrichtigungen sind gerade nicht erreichbar. Seite neu laden.",
      ),
    ).toBeInTheDocument();
  });

  it("closes on Escape", async () => {
    stubFetch({ config: { enabled: false, vapid_public_key: "" } });
    stubServiceWorker();
    stubNotification("granted");
    const onClose = renderSheet();
    await screen.findByText(/nicht eingerichtet/);

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

    expect(onClose).toHaveBeenCalled();
  });

  it("keeps Tab inside the sheet and leaves other keys alone", async () => {
    stubFetch({ config: { enabled: false, vapid_public_key: "" } });
    stubServiceWorker();
    stubNotification("granted");
    renderSheet();
    await screen.findByText(/nicht eingerichtet/);
    const sheet = screen.getByRole("dialog");
    const close = screen.getByRole("button", { name: "Schließen" });

    close.focus();

    // Last -> first on Tab, first -> last on Shift+Tab (the only control).
    expect(fireEvent.keyDown(sheet, { key: "Tab" })).toBe(false);
    expect(fireEvent.keyDown(sheet, { key: "Tab", shiftKey: true })).toBe(false);
    expect(fireEvent.keyDown(sheet, { key: "a" })).toBe(true);
  });

  it("lets Tab move freely between several controls", async () => {
    stubFetch();
    stubServiceWorker();
    stubNotification("granted");
    renderSheet();
    await screen.findByRole("button", { name: "BBS" });
    const sheet = screen.getByRole("dialog");

    screen.getByRole("button", { name: "BBS" }).focus();
    expect(fireEvent.keyDown(sheet, { key: "Tab" })).toBe(true);

    screen.getByRole("button", { name: "Schließen" }).focus();
    expect(fireEvent.keyDown(sheet, { key: "Tab", shiftKey: true })).toBe(true);
  });

  it("serialises rapid upserts so the last state wins", async () => {
    const pending: ((value: unknown) => void)[] = [];
    const fetchMock = vi.fn((url: string) => {
      if (url === CONFIG_URL) {
        return Promise.resolve(json({ enabled: true, vapid_public_key: "key" }));
      }
      return new Promise((resolve) => pending.push(resolve));
    });
    vi.stubGlobal("fetch", fetchMock);
    stubServiceWorker({ current: fakeSubscription() });
    stubNotification("granted");
    renderSheet();
    await screen.findByText("Wann benachrichtigen?");
    // The mount self-heal is the first save.
    await waitFor(() => expect(pending).toHaveLength(1));

    await userEvent.click(screen.getByRole("button", { name: "BBS" }));
    await userEvent.click(screen.getByRole("button", { name: "VAN" }));

    // Only one upsert is in flight; the second waits for it.
    expect(pending).toHaveLength(2);
    pending[1](json({ id: "1" }));
    await waitFor(() => expect(pending).toHaveLength(3));
    const lastCall = fetchMock.mock.calls.at(-1) as unknown as [
      string,
      { body: string },
    ];
    expect(JSON.parse(lastCall[1].body).team_ids).toEqual([1, 2]);
    pending[2](json({ id: "1" }));
  });

  it("closes through the callback", async () => {
    stubFetch({ config: { enabled: false, vapid_public_key: "" } });
    stubServiceWorker();
    stubNotification("granted");
    const onClose = renderSheet();

    await userEvent.click(await screen.findByRole("button", { name: "Schließen" }));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders the sheet in English", async () => {
    await i18n.changeLanguage("en");
    try {
      stubFetch();
      stubServiceWorker({ current: fakeSubscription() });
      stubNotification("granted");

      renderSheet();

      expect(
        screen.getByRole("dialog", { name: "Notifications" }),
      ).toBeInTheDocument();
      expect(await screen.findByText("When to notify?")).toBeInTheDocument();
      expect(
        screen.getByRole("checkbox", { name: "Final score" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Remove all notifications" }),
      ).toBeInTheDocument();
    } finally {
      await i18n.changeLanguage("de");
    }
  });
});
