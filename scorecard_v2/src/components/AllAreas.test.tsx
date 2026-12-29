import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CurrentUserProvider } from "../app/currentUser";
import {
  SiteNavigationContext,
  type SiteNavigation,
} from "../app/siteNavigation";
import AppHeader from "./AppHeader";

const ORIGINAL_MATCH_MEDIA = window.matchMedia;

const CATALOGUE: SiteNavigation["catalogue"] = {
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
};

afterEach(() => {
  window.matchMedia = ORIGINAL_MATCH_MEDIA;
});

async function open(
  options: {
    desktop?: boolean;
    navigation?: Partial<SiteNavigation>;
    signedIn?: boolean;
    onLogout?: () => void;
  } = {},
) {
  const { desktop = false, signedIn = true, onLogout } = options;
  window.matchMedia = ((media: string) => ({
    matches: desktop && media.includes("min-width: 1200px"),
    media,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  const user = userEvent.setup();
  const reload = vi.fn();
  render(
    <CurrentUserProvider user={signedIn ? { id: 1, username: "crew" } : null}>
      <SiteNavigationContext.Provider
        value={{
          catalogue: CATALOGUE,
          failed: false,
          live: null,
          reload,
          ...options.navigation,
        }}
      >
        <AppHeader onLogout={onLogout} title="Meine Spieltage" />
      </SiteNavigationContext.Provider>
    </CurrentUserProvider>,
  );
  const trigger = screen.getByRole("button", {
    name: desktop ? "Alle Bereiche" : "Menü öffnen",
  });
  await user.click(trigger);
  const menu = screen.getByRole("dialog", { name: "Alle Bereiche" });
  return { user, trigger, menu, reload };
}

describe("AllAreas", () => {
  it("lists the server's sections in the desktop panel", async () => {
    const { trigger, menu, reload } = await open({ desktop: true });

    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(trigger).toHaveAttribute("aria-controls", menu.id);
    expect(
      within(menu).getByRole("link", { name: "Mein Bereich" }),
    ).toHaveAttribute("href", "/home/");
    expect(
      within(menu).getByRole("heading", { name: "Spieltage" }),
    ).toBeInTheDocument();
    const page = within(menu).getByRole("link", { name: "Übersicht" });
    expect(page).toHaveAttribute("href", "/gamedays/");
    expect(page).not.toHaveAttribute("target");
    const external = within(menu).getByRole("link", { name: "Widget" });
    expect(external).toHaveAttribute("target", "_blank");
    expect(external).toHaveAttribute("rel", "noopener");
    expect(within(menu).queryByRole("status")).toBeNull();
    expect(reload).not.toHaveBeenCalled();
    // The desktop panel does not trap Tab.
    expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(true);
  });

  it("closes from the button, the trigger, Escape and outside, returning focus", async () => {
    const { user, trigger } = await open({ desktop: true });
    const close = () => screen.getByRole("button", { name: "Menü schließen" });
    expect(document.activeElement).toBe(close());

    await user.click(close());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);

    await user.click(trigger);
    await user.click(trigger);
    expect(screen.queryByRole("dialog")).toBeNull();

    await user.click(trigger);
    await user.keyboard("x{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);

    await user.click(trigger);
    await user.click(screen.getByRole("heading", { name: "Meine Spieltage" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).not.toBe(trigger);
  });

  it("opens a full-screen sheet below 1200px with search, help and accordions", async () => {
    const { user, menu } = await open();

    expect(menu).toHaveClass("ls-sheet");
    expect(menu).toHaveAttribute("aria-modal", "true");
    expect(
      within(menu).getByRole("link", { name: /Suchen: Seiten/ }),
    ).toHaveAttribute("href", "/?search=1");
    expect(within(menu).getByRole("link", { name: "Hilfe" })).toHaveAttribute(
      "href",
      "/help/",
    );
    expect(
      within(menu).getByRole("link", { name: "Mein Bereich" }),
    ).toBeInTheDocument();
    expect(within(menu).queryByRole("button", { name: "Abmelden" })).toBeNull();
    const section = menu.querySelector("details") as HTMLDetailsElement;
    expect(section.open).toBe(false);
    await user.click(within(menu).getByText("Spieltage"));
    expect(section.open).toBe(true);
  });

  it("keeps Tab inside the sheet", async () => {
    const { user, menu } = await open();
    const first = within(menu).getByRole("button", { name: "Menü schließen" });
    const last = within(menu).getByRole("link", { name: "Hilfe" });

    await user.tab({ shift: true });
    expect(document.activeElement).toBe(last);
    await user.tab();
    expect(document.activeElement).toBe(first);
    // In the middle the browser moves on by itself.
    expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(true);

    act(() => (document.activeElement as HTMLElement).blur());
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(first);
  });

  it("logs out through the app, not through the site's form", async () => {
    const onLogout = vi.fn();
    const { user, menu } = await open({ onLogout });

    await user.click(within(menu).getByRole("button", { name: "Abmelden" }));

    expect(onLogout).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each([true, false])(
    "says so without a menu and asks for it again (desktop: %s)",
    async (desktop) => {
      const { menu, reload } = await open({
        desktop,
        signedIn: false,
        onLogout: vi.fn(),
        navigation: { catalogue: null, failed: true },
      });

      expect(within(menu).getByRole("status")).toHaveTextContent(
        "Das Menü ist ohne Verbindung nicht verfügbar.",
      );
      expect(reload).toHaveBeenCalledTimes(1);
      expect(within(menu).queryByRole("link", { name: "Mein Bereich" })).toBeNull();
    },
  );

  it("shows that the menu is still loading", async () => {
    const { menu } = await open({ navigation: { catalogue: null } });

    expect(within(menu).getByRole("status")).toHaveTextContent("wird geladen");
  });
});
