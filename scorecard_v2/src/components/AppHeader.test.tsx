import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CurrentUserProvider } from "../app/currentUser";
import {
  SiteNavigationContext,
  type LiveState,
  type SiteNavigation,
} from "../app/siteNavigation";
import AppHeader from "./AppHeader";
import Screen from "./Screen";

const ORIGINAL_MATCH_MEDIA = window.matchMedia;

type Mode = "focus" | "mobile" | "desktop";

/** One fake `matchMedia` for the header's two queries, switchable per test. */
function installMode(initial: Mode) {
  let mode = initial;
  const listeners = new Set<() => void>();
  const removed = vi.fn();
  window.matchMedia = ((media: string) => ({
    get matches() {
      return media.includes("max-width: 599px")
        ? mode === "focus"
        : media.includes("min-width: 1200px") && mode === "desktop";
    },
    media,
    addEventListener: (_event: string, next: () => void) => listeners.add(next),
    removeEventListener: (_event: string, next: () => void) => {
      removed();
      listeners.delete(next);
    },
  })) as unknown as typeof window.matchMedia;
  return {
    removed,
    set(next: Mode) {
      mode = next;
      listeners.forEach((listener) => listener());
    },
  };
}

const LIVE: LiveState = {
  state: "live",
  label: "LIVE",
  live_count: 2,
  href: "/liveticker/v2/?gameday=7",
  aria_label: "Liveticker: 2 Spiele live",
};

const NAVIGATION: SiteNavigation = {
  catalogue: {
    sections: [
      {
        key: "spieltage",
        name: "Spieltage",
        items: [
          { id: "a", label: "Übersicht", url: "/gamedays/", static: false },
          { id: "b", label: "Widget", url: "https://x.test/", static: true },
        ],
      },
    ],
    access: null,
    notifications: null,
  },
  failed: false,
  live: null,
  reload: () => undefined,
};

function navigation(overrides: Partial<SiteNavigation> = {}): SiteNavigation {
  return { ...NAVIGATION, ...overrides };
}

const SIGNED_IN = { id: 1, username: "scorecard-test" };

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.themeChoice;
  window.matchMedia = ORIGINAL_MATCH_MEDIA;
});

afterEach(() => {
  window.matchMedia = ORIGINAL_MATCH_MEDIA;
});

describe("AppHeader", () => {
  it("shows the site's mobile bar and the title toolbar below it", () => {
    const { container } = render(
      <AppHeader
        onBack={vi.fn()}
        sub="Herbsttag · Landesliga"
        title="Feld 2"
      />,
    );

    expect(screen.getByRole("banner")).toBeInTheDocument();
    const brand = screen.getByRole("link", { name: "LeagueSphere Startseite" });
    expect(brand).toHaveAttribute("href", "/");
    const [mark, word] = brand.querySelectorAll("img");
    expect(mark).toHaveAttribute(
      "src",
      "/static/league_manager/brand/logo-ball-swoosh-on-dark.svg",
    );
    expect(mark).toHaveAttribute("alt", "");
    expect(word).toHaveAttribute(
      "src",
      "/static/league_manager/brand/logo-wordmark-light.svg",
    );
    expect(word).toHaveAttribute("alt", "");

    const bar = container.querySelector(".ls-bar") as HTMLElement;
    expect(bar).toHaveClass("ls-bar--mobile");
    expect(within(bar).queryByRole("heading")).toBeNull();
    expect(screen.queryByRole("link", { name: "Hilfe" })).toBeNull();
    const toolbar = container.querySelector(".appbar-context") as HTMLElement;
    expect(
      within(toolbar).getByRole("button", { name: "Zurück" }),
    ).toBeInTheDocument();
    expect(
      within(toolbar).getByRole("heading", { name: "Feld 2", level: 1 }),
    ).toBeInTheDocument();
    expect(
      within(toolbar).getByText("Herbsttag · Landesliga"),
    ).toBeInTheDocument();
  });

  it("shows the site's desktop bar with the search field, help and badge", () => {
    installMode("desktop");
    const { container } = render(
      <CurrentUserProvider user={SIGNED_IN}>
        <AppHeader badge={<span>3 warten</span>} title="Feld 2" />
      </CurrentUserProvider>,
    );

    const bar = container.querySelector(".ls-bar") as HTMLElement;
    expect(bar).toHaveClass("ls-bar--desktop");
    expect(
      within(bar).getByRole("button", { name: "Alle Bereiche" }),
    ).toBeInTheDocument();
    expect(
      within(bar).getByRole("link", {
        name: "Suchen: Seiten, Teams, Spieltage, Aktionen",
      }),
    ).toHaveAttribute("href", "/?search=1");
    expect(within(bar).getByRole("link", { name: "Hilfe" })).toHaveAttribute(
      "href",
      "/help/",
    );
    expect(within(bar).getByText("3 warten")).toBeInTheDocument();
    expect(
      within(bar).getByRole("button", { name: "Konto" }),
    ).toBeInTheDocument();
  });

  it("shows the bell with the unread count and no avatar badge", () => {
    installMode("desktop");
    const catalogue = {
      ...NAVIGATION.catalogue!,
      notifications: { unread_count: 2, url: "/notifications/" },
    };
    const { container, rerender } = render(
      <CurrentUserProvider user={SIGNED_IN}>
        <SiteNavigationContext.Provider
          value={navigation({ catalogue })}
        >
          <AppHeader title="Feld 2" />
        </SiteNavigationContext.Provider>
      </CurrentUserProvider>,
    );
    const bell = screen.getByRole("link", {
      name: "Benachrichtigungen, 2 ungelesen",
    });
    expect(bell).toHaveAttribute("href", "/notifications/");
    expect(bell).toHaveTextContent("2");
    expect(container.querySelector(".ls-avatar__badge")).toBeNull();

    rerender(
      <CurrentUserProvider user={SIGNED_IN}>
        <SiteNavigationContext.Provider
          value={navigation({
            catalogue: {
              ...catalogue,
              notifications: { unread_count: 0, url: "/notifications/" },
            },
          })}
        >
          <AppHeader title="Feld 2" />
        </SiteNavigationContext.Provider>
      </CurrentUserProvider>,
    );
    const empty = screen.getByRole("link", { name: "Benachrichtigungen" });
    expect(empty).not.toHaveTextContent("2");
  });

  it("shows the notification bell with the unread count and hides it without one", () => {
    const at = (unread: number) => (
      <CurrentUserProvider user={SIGNED_IN}>
        <SiteNavigationContext.Provider
          value={navigation({
            catalogue: {
              ...NAVIGATION.catalogue!,
              notifications: { unread_count: unread, url: "/notifications/" },
            },
          })}
        >
          <AppHeader title="Feld 2" />
        </SiteNavigationContext.Provider>
      </CurrentUserProvider>
    );
    const { rerender } = render(at(4));

    const bell = screen.getByRole("link", {
      name: "Benachrichtigungen, 4 ungelesen",
    });
    expect(bell).toHaveAttribute("href", "/notifications/");
    expect(bell).toHaveTextContent("4");
    expect(document.querySelector(".ls-avatar__badge")).toBeNull();

    rerender(at(0));
    const quiet = screen.getByRole("link", { name: "Benachrichtigungen" });
    expect(quiet).toHaveAttribute("href", "/notifications/");
    expect(quiet).toHaveTextContent("");
  });

  it("shows the live pill as the site does: count, today, nothing when idle", () => {
    const at = (live: LiveState | null) => (
      <SiteNavigationContext.Provider value={navigation({ live })}>
        <AppHeader title="Feld 2" />
      </SiteNavigationContext.Provider>
    );
    const { container, rerender } = render(at(LIVE));

    const pill = screen.getByRole("link", { name: "Liveticker: 2 Spiele live" });
    expect(pill).toHaveAttribute("href", "/liveticker/v2/?gameday=7");
    expect(pill).toHaveAttribute("data-state", "live");
    expect(pill).toHaveTextContent("Live · 2");

    rerender(at({ ...LIVE, state: "today", label: "heute", live_count: 0 }));
    expect(container.querySelector(".ls-ticker")).toHaveTextContent("heute");

    rerender(at({ ...LIVE, state: "idle", live_count: 0 }));
    expect(container.querySelector(".ls-ticker")).toBeNull();
    rerender(at(null));
    expect(container.querySelector(".ls-ticker")).toBeNull();
  });

  it("keeps the phone bar to running games, and to none during a game", () => {
    installMode("focus");
    const at = (live: LiveState, inGame: boolean) => (
      <SiteNavigationContext.Provider value={navigation({ live })}>
        <AppHeader inGame={inGame} title="Feld 2" />
      </SiteNavigationContext.Provider>
    );
    const { container, rerender } = render(at(LIVE, false));
    expect(container.querySelector(".ls-ticker")).not.toBeNull();
    rerender(at({ ...LIVE, state: "today" }, false));
    expect(container.querySelector(".ls-ticker")).toBeNull();
    rerender(at(LIVE, true));
    expect(container.querySelector(".ls-ticker")).toBeNull();
  });

  it("shows Anmelden instead of the avatar for a guest", () => {
    const { container } = render(<AppHeader title="Feld 2" />);

    const signIn = screen.getByRole("link", { name: "Anmelden" });
    expect(signIn).toHaveAttribute("href", "/login/");
    expect(screen.queryByRole("button", { name: "Konto" })).toBeNull();
    expect(container.querySelector(".avatar")).toBeNull();
  });

  it("keeps the account trigger while the session user is still loading", () => {
    const { container } = render(
      <AppHeader onLogout={vi.fn()} title="Feld 2" />,
    );

    expect(screen.getByRole("button", { name: "Konto" })).toBeInTheDocument();
    expect(container.querySelector(".avatar svg")).not.toBeNull();
    expect(screen.queryByRole("link", { name: "Anmelden" })).toBeNull();
  });

  it("opens the account menu with the identity and logout when signed in", async () => {
    const user = userEvent.setup();
    const onLogout = vi.fn();
    render(
      <CurrentUserProvider user={{ id: 1, username: "scorecard-test" }}>
        <AppHeader onLogout={onLogout} title="Feld 2" />
      </CurrentUserProvider>,
    );

    const trigger = screen.getByRole("button", { name: "Konto" });
    expect(trigger.querySelector(".avatar")).toHaveTextContent("ST");
    expect(trigger.querySelector(".avatar")).toHaveAttribute(
      "title",
      "Angemeldet als scorecard-test",
    );

    await user.click(trigger);

    const menu = screen.getByRole("dialog", { name: "Konto" });
    expect(menu).toHaveTextContent("scorecard-test");
    expect(
      within(menu).getByRole("button", { name: "Auto" }),
    ).toBeInTheDocument();

    await user.click(within(menu).getByRole("button", { name: "Abmelden" }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("makes back icon-only but keeps its name and tooltip", async () => {
    const onBack = vi.fn();
    const user = userEvent.setup();
    render(<AppHeader onBack={onBack} title="Feld 2" />);

    const back = screen.getByRole("button", { name: "Zurück" });
    expect(back.textContent).toBe("");
    expect(back).toHaveAttribute("title", "Zurück");

    await user.click(back);
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("omits the badge slot when the screen has nothing to report", () => {
    const { container } = render(<AppHeader title="Feld 2" />);

    expect(container.querySelector(".appbar-badge")).toBeNull();
    expect(screen.getByRole("link", { name: "Suche" })).toBeInTheDocument();
  });

  it("switches to focus mode on phones: back and two-line title instead of the brand", async () => {
    installMode("focus");
    const user = userEvent.setup();
    const onBack = vi.fn();
    const { container } = render(
      <CurrentUserProvider user={SIGNED_IN}>
        <AppHeader
          onBack={onBack}
          sub="Home – Away"
          title="Spiel 3 · Feld 1 · Scorecard"
        />
      </CurrentUserProvider>,
    );

    expect(screen.getByRole("banner")).toHaveClass("app-header--focus");
    expect(container.querySelector(".ls-brand")).toBeNull();
    expect(container.querySelector(".appbar-context")).toBeNull();
    expect(screen.queryByRole("link", { name: "Hilfe" })).toBeNull();
    // The back button owns the menu's slot.
    expect(screen.queryByRole("button", { name: "Menü öffnen" })).toBeNull();

    const bar = container.querySelector(".ls-bar") as HTMLElement;
    expect(
      within(bar).getByRole("heading", {
        name: "Spiel 3 · Feld 1 · Scorecard",
        level: 1,
      }),
    ).toBeInTheDocument();
    expect(within(bar).getByText("Home – Away")).toBeInTheDocument();
    expect(within(bar).getByRole("link", { name: "Suche" })).toHaveAttribute(
      "href",
      "/?search=1",
    );
    expect(
      within(bar).getByRole("button", { name: "Konto" }),
    ).toBeInTheDocument();

    await user.click(within(bar).getByRole("button", { name: "Zurück" }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("shows the menu in focus mode where the flow cannot go back", () => {
    installMode("focus");
    render(<AppHeader title="Feld 2" />);

    expect(screen.queryByRole("button", { name: "Zurück" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Menü öffnen" }),
    ).toBeInTheDocument();
  });

  it.each(["focus", "mobile", "desktop"] as const)(
    "has no way into the site menu during a game (%s)",
    (mode) => {
      installMode(mode);
      render(<AppHeader inGame onBack={vi.fn()} title="Feld 2" />);

      expect(screen.getByRole("banner")).toHaveClass("app-header--game");
      expect(screen.queryByRole("button", { name: "Alle Bereiche" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Menü öffnen" })).toBeNull();
      expect(screen.queryAllByRole("link", { name: "Hilfe" })).toHaveLength(
        mode === "focus" ? 0 : 1,
      );
    },
  );

  it("follows width changes, closes the menu and removes its listeners", async () => {
    const media = installMode("desktop");
    const user = userEvent.setup();
    const { container, unmount } = render(<AppHeader title="Feld 2" />);
    await user.click(screen.getByRole("button", { name: "Alle Bereiche" }));
    expect(screen.getByRole("dialog", { name: "Alle Bereiche" })).toHaveClass(
      "ls-panel",
    );

    act(() => media.set("mobile"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(container.querySelector(".ls-bar--mobile")).not.toBeNull();

    act(() => media.set("focus"));
    expect(container.querySelector(".app-header--focus")).not.toBeNull();

    unmount();
    expect(media.removed).toHaveBeenCalledTimes(2);
  });

  it("keeps the four theme choices reachable and saved in every layout", async () => {
    const user = userEvent.setup();
    for (const [mode, name, theme] of [
      ["focus", "Sonne", "sun"],
      ["mobile", "Dunkel", "dark"],
      ["desktop", "Hell", "light"],
      ["desktop", "Auto", "auto"],
    ] as const) {
      installMode(mode);
      // No user: an offline boot or a referee signed in through Moodle.
      const { unmount } = render(
        <AppHeader inGame onLogout={vi.fn()} title="Feld 2" />,
      );
      await user.click(screen.getByRole("button", { name: "Konto" }));
      await user.click(screen.getByRole("button", { name }));
      expect(localStorage.getItem("scorecard-v2-theme")).toBe(theme);
      expect(document.documentElement.dataset.themeChoice).toBe(theme);
      unmount();
    }
  });

  it("works with a matchMedia result that only has the legacy listener API", () => {
    window.matchMedia = vi.fn((query: string) => ({
      matches: false,
      media: query,
      addListener: vi.fn(),
      removeListener: vi.fn(),
    })) as unknown as typeof window.matchMedia;

    const { container } = render(<AppHeader title="Feld 2" />);
    expect(container.querySelector(".app-header--focus")).toBeNull();
    expect(container.querySelector(".ls-brand")).not.toBeNull();
  });

  it("stays on the brand bar when matchMedia is unavailable", () => {
    const original = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: undefined,
    });
    try {
      const { container } = render(<AppHeader title="Feld 2" />);
      expect(container.querySelector(".app-header--focus")).toBeNull();
      expect(container.querySelector(".ls-brand")).not.toBeNull();
    } finally {
      window.matchMedia = original;
    }
  });

  it("leaves the screen without a footer; the legal links live in the account menu", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <CurrentUserProvider user={{ id: 1, username: "scorecard-test" }}>
        <Screen title="Feld 2">
          <p>Inhalt</p>
        </Screen>
      </CurrentUserProvider>,
    );

    expect(container.querySelector(".app-footer")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Konto" }));
    const menu = screen.getByRole("dialog", { name: "Konto" });
    expect(
      within(menu).getByRole("link", { name: "Impressum" }),
    ).toBeInTheDocument();
    expect(
      within(menu).getByRole("link", { name: "Datenschutz" }),
    ).toBeInTheDocument();
  });

  it("passes the badge through the shared screen frame", async () => {
    render(
      <CurrentUserProvider user={{ id: 1, username: "scorecard-test" }}>
        <Screen
          badge={<span>Offline · 2</span>}
          onLogout={vi.fn()}
          title="Feld 2"
        >
          <p>Inhalt</p>
        </Screen>
      </CurrentUserProvider>,
    );

    const header = screen.getByRole("banner");
    expect(within(header).getByText("Offline · 2")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(within(header).getByRole("button", { name: "Konto" }));
    expect(
      within(header).getByRole("button", { name: "Auto" }),
    ).toBeInTheDocument();
  });
});
