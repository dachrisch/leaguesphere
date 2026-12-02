import { afterEach, describe, expect, it, vi } from "vitest";

import { installLeaveGuard } from "./leaveGuard";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("installLeaveGuard", () => {
  it("asks before a popstate and restores the URL on cancel", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const push = vi.spyOn(window.history, "pushState");
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).toHaveBeenCalledWith("Spiel verlassen?");
    expect(push).toHaveBeenCalledTimes(2); // mount sentinel + cancel
    cleanup();
  });

  it("leaves when the official confirms", () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const back = vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(back).toHaveBeenCalledTimes(1);
    cleanup();
  });

  it("does not prompt twice after a confirm", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));
    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).toHaveBeenCalledTimes(1);
    cleanup();
  });

  it("pops its sentinel on cleanup", () => {
    vi.spyOn(window.history, "pushState");
    const back = vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    cleanup();

    expect(back).toHaveBeenCalledTimes(1);
  });

  it("does nothing while inactive", () => {
    const confirm = vi.spyOn(window, "confirm");
    const cleanup = installLeaveGuard(false, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).not.toHaveBeenCalled();
    cleanup();
  });

  it("keeps #2204: no beforeunload prompt", () => {
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");
    const event = new Event("beforeunload", { cancelable: true });

    window.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(false);
    cleanup();
  });
});
