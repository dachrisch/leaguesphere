import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "../api/client";
import i18n from "../i18n/testConfig";
import {
  CATALOGUE_PATH,
  LIVE_REFRESH_MS,
  LIVE_STATUS_PATH,
  SiteNavigationProvider,
  useSiteNavigation,
} from "./siteNavigation";

vi.mock("../api/client", () => ({ apiGet: vi.fn() }));
const apiGetMock = apiGet as unknown as Mock;

let online = true;
let visibility: DocumentVisibilityState = "visible";

function calls(path: string): number {
  return apiGetMock.mock.calls.filter(([called]) => called === path).length;
}

function Probe() {
  const { catalogue, failed, live, reload } = useSiteNavigation();
  return (
    <button onClick={reload} type="button">
      {`${catalogue === null ? "none" : catalogue.sections.length}|${failed}|${live?.live_count ?? "-"}`}
    </button>
  );
}

beforeEach(() => {
  online = true;
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(
    () => visibility,
  );
  apiGetMock.mockReset();
  apiGetMock.mockImplementation((path: string) =>
    online
      ? Promise.resolve(
          path === CATALOGUE_PATH
            ? { sections: [{}, {}], access: null, notifications: null }
            : { state: "live", live_count: 3 },
        )
      : Promise.reject(new Error("offline")),
  );
});

afterEach(async () => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  await i18n.changeLanguage("de");
});

function renderProbe() {
  return render(
    <SiteNavigationProvider>
      <Probe />
    </SiteNavigationProvider>,
  );
}

describe("SiteNavigationProvider", () => {
  it("answers with nothing loaded outside a provider", () => {
    render(<Probe />);
    const probe = screen.getByRole("button");
    probe.click();
    expect(probe).toHaveTextContent("none|false|-");
    expect(apiGetMock).not.toHaveBeenCalled();
  });

  it("loads the menu and the live state once", async () => {
    renderProbe();
    await waitFor(() =>
      expect(screen.getByRole("button")).toHaveTextContent("2|false|3"),
    );
    expect(calls(CATALOGUE_PATH)).toBe(1);
    expect(calls(LIVE_STATUS_PATH)).toBe(1);
  });

  it("reports a missing connection and recovers when it is back", async () => {
    online = false;
    renderProbe();
    await waitFor(() =>
      expect(screen.getByRole("button")).toHaveTextContent("none|true|-"),
    );

    online = true;
    act(() => void window.dispatchEvent(new Event("online")));
    await waitFor(() =>
      expect(screen.getByRole("button")).toHaveTextContent("2|false"),
    );
  });

  it("loads the labels again in the new language", async () => {
    renderProbe();
    await waitFor(() => expect(calls(CATALOGUE_PATH)).toBe(1));
    await act(() => i18n.changeLanguage("en"));
    await waitFor(() => expect(calls(CATALOGUE_PATH)).toBe(2));
  });

  it("refreshes the live state every minute, but not in a hidden tab", async () => {
    vi.useFakeTimers();
    renderProbe();
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFRESH_MS));
    expect(calls(LIVE_STATUS_PATH)).toBe(2);

    visibility = "hidden";
    await act(() => vi.advanceTimersByTimeAsync(LIVE_REFRESH_MS));
    expect(calls(LIVE_STATUS_PATH)).toBe(2);

    visibility = "visible";
    online = false;
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    expect(calls(LIVE_STATUS_PATH)).toBe(3);
    expect(screen.getByRole("button")).toHaveTextContent("|-");
  });

  it.each([true, false])("ignores answers after unmount (online: %s)", async (up) => {
    online = up;
    const { unmount } = renderProbe();
    unmount();
    await act(async () => undefined);
    act(() => void window.dispatchEvent(new Event("online")));
    expect(calls(CATALOGUE_PATH)).toBe(1);
  });
});
