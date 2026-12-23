import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { ActionMenu } from "../components/ActionMenu";

function renderMenu(children?: ReactNode) {
  return render(
    <>
      <button type="button">Before</button>
      <ActionMenu
        label="Aktionen"
        icon={<span data-testid="icon">I</span>}
        text="Teilen"
      >
        {children ?? (
          <>
            <button type="button">Erste Aktion</button>
            <a href="/ziel">Ziel öffnen</a>
          </>
        )}
      </ActionMenu>
      <button type="button">After</button>
    </>,
  );
}

describe("ActionMenu", () => {
  it("uses a disclosure button with aria-expanded and aria-controls", () => {
    renderMenu();

    const trigger = screen.getByRole("button", { name: "Aktionen" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveTextContent("Teilen");

    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const popover = document.getElementById(
      trigger.getAttribute("aria-controls") ?? "",
    );
    expect(popover).not.toBeNull();
    expect(popover?.querySelectorAll("button, a")).toHaveLength(2);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("toggles closed when the trigger is pressed again", async () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    await userEvent.click(trigger);
    expect(screen.getByText("Erste Aktion")).toBeVisible();

    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Erste Aktion")).not.toBeInTheDocument();
  });

  it("closes on Escape and returns focus to the trigger", async () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    await userEvent.click(trigger);
    await userEvent.keyboard("{Escape}");

    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("stays open on keys other than Escape", async () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    await userEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Enter" });

    expect(trigger).toHaveAttribute("aria-expanded", "true");
  });

  it("stays open when the popover background is clicked", async () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    await userEvent.click(trigger);
    const popover = document.getElementById(
      trigger.getAttribute("aria-controls") ?? "",
    ) as HTMLElement;
    fireEvent.click(popover);

    expect(trigger).toHaveAttribute("aria-expanded", "true");
  });

  it("supports left alignment for popovers near the right edge", () => {
    render(
      <ActionMenu label="Aktionen" icon={<span>I</span>} align="left">
        <button type="button">Aktion</button>
      </ActionMenu>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Aktionen" }));
    const popover = document.querySelector(".lt-action-popover");
    expect(popover).toHaveClass("lt-action-popover-left");
  });

  it("closes on a pointer press outside without stealing focus", async () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });
    const outside = screen.getByRole("button", { name: "After" });

    await userEvent.click(trigger);
    expect(screen.getByText("Erste Aktion")).toBeVisible();

    fireEvent.pointerDown(outside);

    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("does not close on a pointer press inside the popover", () => {
    renderMenu();
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    fireEvent.click(trigger);
    fireEvent.pointerDown(screen.getByText("Erste Aktion"));

    expect(trigger).toHaveAttribute("aria-expanded", "true");
  });

  it("closes after choosing an action and returns focus to the trigger", async () => {
    const action = vi.fn();
    renderMenu(<button type="button" onClick={action}>Aktion wählen</button>);
    const trigger = screen.getByRole("button", { name: "Aktionen" });

    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole("button", { name: "Aktion wählen" }));

    expect(action).toHaveBeenCalledTimes(1);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("removes its document listeners when closed and unmounted", () => {
    const add = vi.spyOn(document, "addEventListener");
    const remove = vi.spyOn(document, "removeEventListener");
    try {
      const { unmount } = renderMenu();
      const trigger = screen.getByRole("button", { name: "Aktionen" });

      expect(add).not.toHaveBeenCalledWith("keydown", expect.any(Function));
      fireEvent.click(trigger);
      expect(add).toHaveBeenCalledWith("keydown", expect.any(Function));
      expect(add).toHaveBeenCalledWith("pointerdown", expect.any(Function));

      fireEvent.click(trigger);
      expect(remove).toHaveBeenCalledWith("keydown", expect.any(Function));
      expect(remove).toHaveBeenCalledWith("pointerdown", expect.any(Function));

      add.mockClear();
      remove.mockClear();
      fireEvent.click(trigger);
      unmount();
      expect(remove).toHaveBeenCalledWith("keydown", expect.any(Function));
      expect(remove).toHaveBeenCalledWith("pointerdown", expect.any(Function));
    } finally {
      add.mockRestore();
      remove.mockRestore();
    }
  });
});
