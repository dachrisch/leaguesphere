import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CurrentUserProvider } from "../app/currentUser";
import {
  SiteNavigationContext,
  type SiteNavigation,
} from "../app/siteNavigation";
import i18n from "../i18n/testConfig";
import { THEME_STORAGE_KEY } from "../theme";
import AccountMenu from "./AccountMenu";

beforeEach(() => {
  localStorage.clear();
  document.cookie = "django_language=; Path=/; Max-Age=0";
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.themeChoice;
});

afterEach(async () => {
  // The test i18n instance is shared: a language switch must not leak.
  await i18n.changeLanguage("de");
});

function renderMenu(onLogout?: () => void, username: string | null = "scorecard-test") {
  const user =
    username === null ? null : { id: 1, username };
  render(
    <CurrentUserProvider user={user}>
      <AccountMenu onLogout={onLogout} />
    </CurrentUserProvider>,
  );
  return { trigger: screen.getByRole("button", { name: "Konto" }) };
}

describe("AccountMenu", () => {
  it("is a single account trigger with expanded state", () => {
    const { trigger } = renderMenu(vi.fn());

    expect(trigger).toHaveAttribute("aria-haspopup", "dialog");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens a labelled menu with the identity, the theme choices and logout", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());

    await user.click(trigger);

    const menu = screen.getByRole("dialog", { name: "Konto" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(menu).toHaveTextContent("scorecard-test");
    expect(screen.getByRole("group", { name: "Design" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Abmelden" })).toBeInTheDocument();
    // Focus moves into the menu, not onto the page behind it.
    await waitFor(() => expect(document.activeElement).toBe(menu));
  });

  it("shows the email, Mein Bereich and the access links with their count", async () => {
    const user = userEvent.setup();
    const access = { my_url: "/access/my/", inbox_url: "/access/inbox/", open_requests: 3 };
    const at = (next: typeof access | { my_url: string; inbox_url: null; open_requests: number }) => {
      const value: SiteNavigation = {
        catalogue: { sections: [], access: next },
        failed: false,
        live: null,
        reload: () => undefined,
      };
      return (
        <CurrentUserProvider
          user={{ id: 1, username: "crew", email: "crew@example.com" }}
        >
          <SiteNavigationContext.Provider value={value}>
            <AccountMenu onLogout={vi.fn()} />
          </SiteNavigationContext.Provider>
        </CurrentUserProvider>
      );
    };
    const { container, rerender } = render(at(access));

    await user.click(
      screen.getByRole("button", { name: "Konto, offene Anfragen: 3" }),
    );
    const menu = screen.getByRole("dialog", { name: "Konto" });
    expect(menu).toHaveTextContent("crew@example.com");
    expect(screen.getByRole("link", { name: "Mein Bereich" })).toHaveAttribute(
      "href",
      "/home/",
    );
    expect(screen.getByRole("link", { name: "Meine Zugänge" })).toHaveAttribute(
      "href",
      "/access/my/",
    );
    expect(screen.getByRole("link", { name: /^Anfragen\s*3$/ })).toHaveAttribute(
      "href",
      "/access/inbox/",
    );

    rerender(at({ ...access, open_requests: 0 }));
    expect(screen.getByRole("link", { name: "Anfragen" })).toBeInTheDocument();
    expect(container.querySelector(".ls-avatar__badge")).toBeNull();

    rerender(at({ ...access, inbox_url: null, open_requests: 0 }));
    expect(screen.queryByRole("link", { name: "Anfragen" })).toBeNull();
  });

  it("closes on Escape and returns focus to the avatar", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());
    await user.click(trigger);

    await user.keyboard("{Escape}");

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it("closes on a pointer down outside the menu", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());
    await user.click(trigger);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await user.click(document.body);

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("closes when Tab moves focus out of the menu", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());
    await user.click(trigger);

    // React's onBlur is focusout: a focus move to the page closes the panel.
    fireEvent.focusOut(screen.getByRole("button", { name: "Auto" }), {
      relatedTarget: document.body,
    });

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps the menu open while switching the theme", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());
    await user.click(trigger);

    await user.click(screen.getByRole("button", { name: "Hell" }));

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(screen.getByRole("button", { name: "Hell" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("switches the language from the menu and persists the cookie", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn());
    await user.click(trigger);

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Sprache" }),
      "en",
    );

    expect(document.cookie).toContain("django_language=en");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Language" })).toBeInTheDocument();
  });

  it("logs out from the menu and closes it", async () => {
    const user = userEvent.setup();
    const onLogout = vi.fn();
    const { trigger } = renderMenu(onLogout);
    await user.click(trigger);

    await user.click(screen.getByRole("button", { name: "Abmelden" }));

    expect(onLogout).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("offers no logout where the flow has none", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(undefined);
    await user.click(trigger);

    expect(screen.queryByRole("button", { name: "Abmelden" })).toBeNull();
    expect(screen.getByRole("group", { name: "Design" })).toBeInTheDocument();
  });

  it("stays reachable without a user and says so", async () => {
    const user = userEvent.setup();
    const { trigger } = renderMenu(vi.fn(), null);
    expect(trigger.querySelector(".avatar svg")).not.toBeNull();

    await user.click(trigger);

    expect(screen.getByRole("dialog", { name: "Konto" })).toHaveTextContent(
      "Nicht angemeldet",
    );
    expect(screen.queryByRole("link", { name: "Mein Bereich" })).toBeNull();
    expect(document.querySelector(".ls-account__email")).toBeNull();
  });
});
