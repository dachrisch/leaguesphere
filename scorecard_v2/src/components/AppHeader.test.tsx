import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CurrentUserProvider } from "../app/currentUser";
import AppHeader from "./AppHeader";
import Screen from "./Screen";

const ORIGINAL_MATCH_MEDIA = window.matchMedia;

function installMatchMedia(matches: boolean) {
  let listener: (() => void) | null = null;
  let current = matches;
  const query = {
    get matches() {
      return current;
    },
    media: "(max-width: 599px)",
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn((_event: string, next: () => void) => {
      listener = next;
    }),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(() => true),
  };
  const matchMedia = vi.fn(() => query as unknown as MediaQueryList);
  window.matchMedia = matchMedia as unknown as typeof window.matchMedia;
  return {
    matchMedia,
    query,
    listener: () => listener,
    set(next: boolean) {
      current = next;
      listener?.();
    },
  };
}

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
  it("shows the option D brand bar and the title toolbar below it", () => {
    const { container } = render(
      <AppHeader
        onBack={vi.fn()}
        sub="Herbsttag · Landesliga"
        title="Feld 2"
      />,
    );

    const header = screen.getByRole("banner");
    expect(header).toHaveStyle("--ls-navy: #16294B");
    expect(header).toHaveStyle("--ls-orange: #FF8A00");
    expect(header).toHaveStyle("--ls-cream: #F3EEE2");

    const brand = screen.getByRole("link", {
      name: "LeagueSphere Startseite",
    });
    expect(brand).toHaveAttribute("href", "/");
    const mark = brand.querySelectorAll("img")[0];
    const word = brand.querySelectorAll("img")[1];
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

    const bar = container.querySelector(".appbar") as HTMLElement;
    const toolbar = container.querySelector(".appbar-context") as HTMLElement;
    expect([...bar.children].map((child) => child.className)).toEqual([
      "appbar-brand",
      "appbar-right",
    ]);
    expect([...toolbar.children].map((child) => child.className)).toEqual([
      "appbar-left",
      "appbar-title",
    ]);

    expect(
      within(toolbar).getByRole("heading", { name: "Feld 2", level: 1 }),
    ).toBeInTheDocument();
    expect(
      within(toolbar).getByText("Herbsttag · Landesliga"),
    ).toBeInTheDocument();
    expect(container.querySelector(".app-meta")).toBeNull();
    expect(screen.queryByText("LeagueSphere")).toBeNull();
  });

  it("keeps the right block to search, live, help, badge and the account", () => {
    render(
      <CurrentUserProvider user={{ id: 1, username: "scorecard-test" }}>
        <AppHeader
          badge={<span>3 warten</span>}
          liveCount={2}
          title="Feld 2"
        />
      </CurrentUserProvider>,
    );

    const search = screen.getByRole("link", { name: "Suche" });
    expect(search).toHaveAttribute("href", "/?search=1");
    const help = screen.getByRole("link", { name: "Hilfe" });
    expect(help).toHaveAttribute("href", "/help/");
    const live = screen.getByRole("link", {
      name: "Liveticker: 2 live",
    });
    expect(live).toHaveAttribute("href", "/liveticker/v2/");
    expect(live).toHaveTextContent("Live · 2");
    expect(screen.getByText("3 warten")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Konto" })).toBeInTheDocument();
  });

  it("shows no live pill when the app has no live count", () => {
    const { container } = render(<AppHeader title="Feld 2" />);

    expect(container.querySelector(".appbar-live")).toBeNull();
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
    expect(menu).toHaveTextContent("Angemeldet als scorecard-test");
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
    expect(screen.getByRole("link", { name: "Hilfe" })).toBeInTheDocument();
  });

  it("switches to focus mode on phones: back and two-line title instead of the brand", async () => {
    installMatchMedia(true);
    const user = userEvent.setup();
    const onBack = vi.fn();
    const { container } = render(
      <CurrentUserProvider user={{ id: 1, username: "scorecard-test" }}>
        <AppHeader
          liveCount={1}
          onBack={onBack}
          sub="Home – Away"
          title="Spiel 3 · Feld 1 · Scorecard"
        />
      </CurrentUserProvider>,
    );

    const header = screen.getByRole("banner");
    expect(header).toHaveClass("app-header--focus");
    expect(container.querySelector(".app-header--focus")).not.toBeNull();
    expect(container.querySelector(".appbar-brand")).toBeNull();
    expect(within(header).queryByRole("link", { name: "Hilfe" })).toBeNull();
    expect(container.querySelector(".appbar-context")).toBeNull();

    const bar = container.querySelector(".appbar") as HTMLElement;
    expect([...bar.children].map((child) => child.className)).toEqual([
      "appbar-left",
      "appbar-title",
      "appbar-right",
    ]);
    expect(
      within(bar).getByRole("heading", {
        name: "Spiel 3 · Feld 1 · Scorecard",
        level: 1,
      }),
    ).toBeInTheDocument();
    expect(within(bar).getByText("Home – Away")).toBeInTheDocument();
    expect(
      within(bar).getByRole("link", { name: "Suche" }),
    ).toBeInTheDocument();
    expect(
      within(bar).getByRole("link", { name: "Liveticker: 1 live" }),
    ).toBeInTheDocument();
    expect(
      within(bar).getByRole("button", { name: "Konto" }),
    ).toBeInTheDocument();

    await user.click(within(bar).getByRole("button", { name: "Zurück" }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("omits the back button in focus mode when the flow cannot go back", () => {
    installMatchMedia(true);
    const { container } = render(<AppHeader title="Feld 2" />);

    expect(
      screen.queryByRole("button", { name: "Zurück" }),
    ).toBeNull();
    const bar = container.querySelector(".appbar") as HTMLElement;
    expect([...bar.children].map((child) => child.className)).toEqual([
      "appbar-title",
      "appbar-right",
    ]);
  });

  it("follows focus mode changes and removes the media listener on unmount", () => {
    const media = installMatchMedia(false);
    const { container, unmount } = render(
      <AppHeader onBack={vi.fn()} title="Feld 2" />,
    );

    expect(container.querySelector(".app-header--focus")).toBeNull();
    expect(container.querySelector(".appbar-brand")).not.toBeNull();
    expect(media.listener()).not.toBeNull();

    act(() => {
      media.set(true);
    });
    expect(container.querySelector(".app-header--focus")).not.toBeNull();
    expect(container.querySelector(".appbar-brand")).toBeNull();

    unmount();
    expect(media.query.removeEventListener).toHaveBeenCalled();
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
    expect(container.querySelector(".appbar-brand")).not.toBeNull();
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
      expect(container.querySelector(".appbar-brand")).not.toBeNull();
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
