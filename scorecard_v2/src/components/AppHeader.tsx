import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";

import { useCurrentUser } from "../app/currentUser";
import { useSiteNavigation } from "../app/siteNavigation";
import { BRAND_ASSETS } from "../brand";
import AccountMenu from "./AccountMenu";
import AllAreas from "./AllAreas";
import { Bell, ChevronLeft, Grid, Help, Menu, Search } from "./icons";

/** Phones get the scorecard's focus bar instead of the brand bar. */
const FOCUS_QUERY = "(max-width: 599px)";
/** The breakpoint of the shared stylesheet (`site_header.css`). */
const DESKTOP_QUERY = "(min-width: 1200px)";

function useMediaQuery(media: string): boolean {
  const [matches, setMatches] = useState<boolean>(() =>
    typeof window.matchMedia === "function"
      ? window.matchMedia(media).matches
      : false,
  );

  useEffect(() => {
    if (typeof window.matchMedia !== "function") {
      return;
    }
    const query = window.matchMedia(media);
    if (typeof query.addEventListener !== "function") {
      // Older WebViews and test doubles only carry the legacy listener API.
      return;
    }
    const onChange = (): void => setMatches(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, [media]);

  return matches;
}

/**
 * The site header's live pill; hidden while there is nothing on today. A
 * phone's bar has room for running games only (`liveOnly`).
 */
function LivePill({ liveOnly }: { liveOnly: boolean }) {
  const { t } = useTranslation();
  const { live } = useSiteNavigation();
  if (
    live === null ||
    live.state === "idle" ||
    (liveOnly && live.state !== "live")
  ) {
    return null;
  }
  return (
    <a
      aria-label={live.aria_label}
      className="ls-ticker"
      data-state={live.state}
      href={live.href}
    >
      <span aria-hidden="true" className="ls-ticker__dot" />
      <span className="ls-ticker__label">
        {live.state === "live" ? (
          <>
            <span className="ls-ticker__word">{t("ui:header.liveWord")}</span>
            {live.live_count}
          </>
        ) : (
          live.label
        )}
      </span>
    </a>
  );
}

function Brand() {
  const { t } = useTranslation();
  return (
    <a aria-label={t("ui:header.brandHome")} className="ls-brand" href="/">
      <img
        alt=""
        className="ls-brand__mark"
        height={32}
        src={BRAND_ASSETS.markOnDark}
        width={32}
      />
      <img
        alt=""
        className="ls-brand__word"
        height={20}
        src={BRAND_ASSETS.wordmarkLight}
        width={159}
      />
    </a>
  );
}

interface AppHeaderProps {
  title: string;
  /** One context line; a node when it carries inline art (team logos). */
  sub?: ReactNode;
  /** Renders a back button when the flow can go back. */
  onBack?: () => void;
  /** Renders the logout action inside the account menu (shared field devices). */
  onLogout?: () => void;
  /**
   * Compact status chip for the top bar (the sync badge), placed before the
   * account control. Everything that does not fit in the bar belongs on the
   * screen, not in the header.
   */
  badge?: ReactNode;
  /**
   * A game is being recorded: no "Alle Bereiche", so one wrong tap does not
   * leave the scorecard, the sync chip is its dot alone, and a phone drops the
   * live pill to keep the title readable.
   */
  inGame?: boolean;
}

/**
 * The site's app bar (ADR 0034), rendered in React with the shared classes of
 * `league_manager/css/site_header.css`: desktop bar from 1200px, mobile bar
 * below, with the screen title in a toolbar under it. On phones (<600px) the
 * bar switches to focus mode: back (or the menu, where there is no way back)
 * and the two-line title replace the brand.
 *
 * It is not the Django template on purpose: the bar must work from the offline
 * shell, carry the sync badge and the theme choice, and log out through this
 * app. The menu content comes from the same catalogue (`siteNavigation.tsx`).
 */
export default function AppHeader({
  title,
  sub,
  onBack,
  onLogout,
  badge,
  inGame = false,
}: AppHeaderProps) {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const focus = useMediaQuery(FOCUS_QUERY);
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const areasId = useId();
  const areasTrigger = useRef<HTMLButtonElement>(null);
  /** The variant that was opened; crossing the breakpoint closes it. */
  const [opened, setOpened] = useState<"panel" | "sheet" | null>(null);
  const variant = desktop ? "panel" : "sheet";
  const areasOpen = opened === variant;
  const closeAreas = useCallback((returnFocus: boolean): void => {
    setOpened(null);
    if (returnFocus) {
      areasTrigger.current?.focus();
    }
  }, []);
  // While the app is still loading the session it already knows this is a
  // signed-in shell (it has a logout action); a guest has neither.
  const guest = user === null && onLogout === undefined;

  const notifications = useSiteNavigation().catalogue?.notifications ?? null;
  const unreadNotifications = notifications?.unread_count ?? 0;

  const backButton =
    onBack === undefined ? null : (
      <button
        aria-label={t("ui:shell.back")}
        className="ls-icon-btn"
        onClick={onBack}
        title={t("ui:shell.back")}
        type="button"
      >
        <ChevronLeft size={20} />
      </button>
    );

  const titleBlock = (
    <div className="appbar-title">
      <h1 className="app-title">{title}</h1>
      {sub === undefined ? null : <p className="app-sub">{sub}</p>}
    </div>
  );

  // On a phone the menu lives in the back button's slot.
  const hasAreas = !inGame && !(focus && onBack !== undefined);
  const areasButton = hasAreas ? (
    <button
      aria-controls={areasId}
      aria-expanded={areasOpen}
      aria-label={desktop ? undefined : t("ui:header.openMenu")}
      className={desktop ? "ls-all-areas" : "ls-icon-btn"}
      onClick={() => setOpened(areasOpen ? null : variant)}
      ref={areasTrigger}
      type="button"
    >
      {desktop ? (
        <>
          <Grid className="areas-icon" size={16} />
          <span>{t("ui:header.allAreas")}</span>
        </>
      ) : (
        <Menu size={24} />
      )}
    </button>
  ) : null;

  const actions = (
    <>
      {focus && inGame ? null : <LivePill liveOnly={focus} />}
      {guest || notifications === null ? null : (
        <a
          aria-label={
            unreadNotifications > 0
              ? t("ui:header.notificationsUnread", {
                  count: unreadNotifications,
                })
              : t("ui:header.notifications")
          }
          className="ls-icon-btn ls-bell"
          href={notifications.url}
        >
          <Bell size={20} />
          {unreadNotifications > 0 ? (
            <span className="ls-bell__count">{unreadNotifications}</span>
          ) : null}
        </a>
      )}
      {desktop || (inGame && !focus) ? (
        <a
          aria-label={t("ui:header.help")}
          className="ls-icon-btn"
          href="/help/"
          title={t("ui:header.help")}
        >
          <Help size={20} />
        </a>
      ) : null}
      {badge === undefined ? null : (
        <span className="appbar-badge">{badge}</span>
      )}
      {guest ? (
        <a className="ls-signin" href="/login/">
          {t("ui:header.signIn")}
        </a>
      ) : (
        <AccountMenu onLogout={onLogout} />
      )}
    </>
  );

  const searchIcon = (
    <a
      aria-label={t("ui:header.search")}
      className="ls-icon-btn"
      href="/?search=1"
      title={t("ui:header.search")}
    >
      <Search size={20} />
    </a>
  );

  let bar: ReactNode;
  if (focus) {
    bar = (
      <div className="ls-bar ls-bar--mobile">
        {backButton ?? areasButton}
        {titleBlock}
        {searchIcon}
        {actions}
      </div>
    );
  } else if (desktop) {
    bar = (
      <div className="ls-bar ls-bar--desktop">
        <Brand />
        {areasButton}
        <div className="ls-search-slot">
          <a className="ls-omnisearch-fallback" href="/?search=1">
            <Search size={18} />
            <span>{t("ui:header.searchPlaceholder")}</span>
          </a>
        </div>
        <div aria-hidden="true" className="ls-bar__spacer" />
        {actions}
      </div>
    );
  } else {
    bar = (
      <div className="ls-bar ls-bar--mobile">
        {areasButton}
        <Brand />
        <div aria-hidden="true" className="ls-bar__spacer" />
        {searchIcon}
        {actions}
      </div>
    );
  }

  const classes = ["app-header"];
  if (focus) {
    classes.push("app-header--focus");
  }
  if (inGame) {
    classes.push("app-header--game");
  }
  return (
    <header className={classes.join(" ")}>
      <div className="site-header">
        {bar}
        {areasOpen && hasAreas ? (
          <AllAreas
            id={areasId}
            onClose={closeAreas}
            onLogout={onLogout}
            trigger={areasTrigger}
            variant={variant}
          />
        ) : null}
      </div>
      {focus ? null : (
        <div className="appbar-context">
          {backButton}
          {titleBlock}
        </div>
      )}
    </header>
  );
}
