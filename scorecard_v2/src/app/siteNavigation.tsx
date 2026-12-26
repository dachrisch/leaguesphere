/**
 * What the shared app bar needs from the server: the "Alle Bereiche" menu,
 * the access links and today's live state.
 *
 * `App` mounts the provider once, so a screen change (every screen brings its
 * own header) never refetches. Nothing here blocks or fails the app: without a
 * network the menu says so, the live pill disappears and everything that
 * records a game is untouched. The default context value is the "nothing
 * loaded" state, so a component test needs no provider.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import type { NavCatalogueResponse } from "ls-client";

import { apiGet } from "../api/client";

export const CATALOGUE_PATH = "/api/nav/catalogue/";
/** The endpoint behind the site header's own pill (`live_nav.js`). */
export const LIVE_STATUS_PATH = "/liveticker/status/";
export const LIVE_REFRESH_MS = 60_000;

/** `GET /liveticker/status/`; a plain JSON view outside the OpenAPI schema. */
export interface LiveState {
  state: "idle" | "today" | "live";
  label: string;
  live_count: number;
  href: string;
  aria_label: string;
}

export interface SiteNavigation {
  catalogue: NavCatalogueResponse | null;
  /** The last catalogue request failed (offline, mostly). */
  failed: boolean;
  live: LiveState | null;
  /** Ask for the catalogue again (the menu was opened without one). */
  reload: () => void;
}

const EMPTY: SiteNavigation = {
  catalogue: null,
  failed: false,
  live: null,
  reload: () => undefined,
};

export const SiteNavigationContext = createContext<SiteNavigation>(EMPTY);

export function useSiteNavigation(): SiteNavigation {
  return useContext(SiteNavigationContext);
}

function useLiveState(): LiveState | null {
  const [live, setLive] = useState<LiveState | null>(null);

  useEffect(() => {
    let alive = true;
    const refresh = async (): Promise<void> => {
      if (document.visibilityState === "hidden") {
        return;
      }
      let next: LiveState | null = null;
      try {
        next = await apiGet<LiveState>(LIVE_STATUS_PATH);
      } catch {
        // Offline or refused: no pill rather than a stale count.
      }
      if (alive) {
        setLive(next);
      }
    };
    const run = (): void => void refresh();
    run();
    const timer = window.setInterval(run, LIVE_REFRESH_MS);
    document.addEventListener("visibilitychange", run);
    return () => {
      alive = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", run);
    };
  }, []);

  return live;
}

export function SiteNavigationProvider({ children }: { children: ReactNode }) {
  const { i18n } = useTranslation();
  const live = useLiveState();
  const [catalogue, setCatalogue] = useState<NavCatalogueResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt((count) => count + 1), []);

  // The server translates the labels, so a language switch loads them again;
  // the old ones stay up until the new ones arrive.
  useEffect(() => {
    let alive = true;
    const load = async (): Promise<void> => {
      try {
        const next = await apiGet<NavCatalogueResponse>(CATALOGUE_PATH);
        if (alive) {
          setCatalogue(next);
          setFailed(false);
        }
      } catch {
        if (alive) {
          setFailed(true);
        }
      }
    };
    void load();
    return () => {
      alive = false;
    };
  }, [attempt, i18n.language]);

  useEffect(() => {
    window.addEventListener("online", reload);
    return () => window.removeEventListener("online", reload);
  }, [reload]);

  const value = useMemo(
    () => ({ catalogue, failed, live, reload }),
    [catalogue, failed, live, reload],
  );
  return (
    <SiteNavigationContext.Provider value={value}>
      {children}
    </SiteNavigationContext.Provider>
  );
}
