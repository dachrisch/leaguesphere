import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { useCurrentUser } from "../app/currentUser";
import { BRAND, BRAND_ASSETS } from "../brand";
import AccountMenu from "./AccountMenu";
import { ChevronLeft } from "./icons";

/** Phones get the scorecard's focus bar instead of the brand bar. */
const FOCUS_QUERY = "(max-width: 599px)";

/** The brand tokens reach app.css as custom properties on the header. */
const BRAND_STYLE = {
  "--ls-navy": BRAND.navy,
  "--ls-orange": BRAND.orange,
  "--ls-cream": BRAND.cream,
  "--ls-coral": BRAND.coral,
} as CSSProperties;

function useFocusMode(): boolean {
  const [focus, setFocus] = useState<boolean>(() =>
    typeof window.matchMedia === "function"
      ? window.matchMedia(FOCUS_QUERY).matches
      : false,
  );

  useEffect(() => {
    if (typeof window.matchMedia !== "function") {
      return;
    }
    const query = window.matchMedia(FOCUS_QUERY);
    if (typeof query.addEventListener !== "function") {
      // Older WebViews and test doubles only carry the legacy listener API.
      return;
    }
    const onChange = (): void => setFocus(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  return focus;
}

function SearchIcon() {
  return (
    <svg
      aria-hidden="true"
      className="appbar-icon"
      fill="none"
      focusable="false"
      height={18}
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      viewBox="0 0 24 24"
      width={18}
    >
      <circle cx="11" cy="11" r="7" />
      <path d="m16.2 16.2 4.3 4.3" />
    </svg>
  );
}

function HelpIcon() {
  return (
    <svg
      aria-hidden="true"
      className="appbar-icon"
      fill="none"
      focusable="false"
      height={18}
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      viewBox="0 0 24 24"
      width={18}
    >
      <circle cx="12" cy="12" r="9" />
      <path d="M9.6 9.3a2.6 2.6 0 1 1 4.2 2.1c-.9.7-1.8 1.2-1.8 2.4" />
      <path d="M12 17.2h.01" />
    </svg>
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
  /** Live games the app knows about; the pill stays hidden at 0 or absent. */
  liveCount?: number;
}

/**
 * Option D app chrome: a navy brand bar (ball mark on-dark + light wordmark,
 * search, live pill, help, account) with the screen title in a toolbar below
 * it. On phones (<600px) the bar switches to focus mode: a back button and the
 * two-line title replace the brand; the right block keeps search, live and the
 * account. Guests get **Anmelden** instead of the avatar.
 *
 * The Django pages carry the full navigation catalogue; React apps only link
 * out to the site search (`/?search=1`) and help (`/help/`).
 */
export default function AppHeader({
  title,
  sub,
  onBack,
  onLogout,
  badge,
  liveCount = 0,
}: AppHeaderProps) {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const focus = useFocusMode();
  // While the app is still loading the session it already knows this is a
  // signed-in shell (it has a logout action); a guest has neither.
  const guest = user === null && onLogout === undefined;

  const backButton =
    onBack === undefined ? null : (
      <button
        aria-label={t("ui:shell.back")}
        className="appbar-btn appbar-iconbtn"
        onClick={onBack}
        title={t("ui:shell.back")}
        type="button"
      >
        <ChevronLeft className="appbar-icon" size={18} />
      </button>
    );

  const titleBlock = (
    <div className="appbar-title">
      <h1 className="app-title">{title}</h1>
      {sub === undefined ? null : <p className="app-sub">{sub}</p>}
    </div>
  );

  const actions = (
    <div className="appbar-right">
      {liveCount > 0 ? (
        <a
          aria-label={t("ui:header.liveLabel", { count: liveCount })}
          className="appbar-live"
          href="/liveticker/v2/"
        >
          <span aria-hidden="true" className="appbar-live-dot" />
          <span aria-hidden="true" className="appbar-live-count">
            <span className="appbar-live-word">{t("ui:header.liveWord")}</span>
            {liveCount}
          </span>
        </a>
      ) : null}
      <a
        aria-label={t("ui:header.search")}
        className="appbar-btn appbar-iconbtn appbar-search"
        href="/?search=1"
        title={t("ui:header.search")}
      >
        <SearchIcon />
      </a>
      {focus ? null : (
        <a
          aria-label={t("ui:header.help")}
          className="appbar-btn appbar-iconbtn appbar-help"
          href="/help/"
          title={t("ui:header.help")}
        >
          <HelpIcon />
        </a>
      )}
      {badge === undefined ? null : (
        <span className="appbar-badge">{badge}</span>
      )}
      {guest ? (
        <a className="appbar-signin" href="/login/">
          {t("ui:header.signIn")}
        </a>
      ) : (
        <AccountMenu onLogout={onLogout} />
      )}
    </div>
  );

  if (focus) {
    return (
      <header className="app-header app-header--focus" style={BRAND_STYLE}>
        <div className="appbar">
          {backButton === null ? null : (
            <div className="appbar-left">{backButton}</div>
          )}
          {titleBlock}
          {actions}
        </div>
      </header>
    );
  }

  return (
    <header className="app-header" style={BRAND_STYLE}>
      <div className="appbar">
        <a
          aria-label={t("ui:header.brandHome")}
          className="appbar-brand"
          href="/"
        >
          <img
            alt=""
            className="appbar-brand-mark"
            height={32}
            src={BRAND_ASSETS.markOnDark}
            width={32}
          />
          <img
            alt=""
            className="appbar-brand-word"
            height={20}
            src={BRAND_ASSETS.wordmarkLight}
            width={159}
          />
        </a>
        {actions}
      </div>
      <div className="appbar-context">
        {backButton === null ? null : (
          <div className="appbar-left">{backButton}</div>
        )}
        {titleBlock}
      </div>
    </header>
  );
}
