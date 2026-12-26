import { useEffect, useRef, type RefObject } from "react";
import { useTranslation } from "react-i18next";

import { useCurrentUser } from "../app/currentUser";
import { useSiteNavigation } from "../app/siteNavigation";
import { ChevronDown, Close, Help, LogOut, Search, User } from "./icons";

const HOME_AREA_URL = "/home/";
const FOCUSABLE = "a[href], button, summary";

/** Keep Tab inside the full-screen sheet; it covers the page behind it. */
function trapTab(event: KeyboardEvent, root: HTMLElement): void {
  const items = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    // A link inside a closed accordion is not focusable.
    (item) =>
      item.tagName === "SUMMARY" ||
      item.closest("details:not([open])") === null,
  );
  const edge = event.shiftKey ? items[0] : items[items.length - 1];
  const wrapTo = event.shiftKey ? items[items.length - 1] : items[0];
  if (
    document.activeElement === edge ||
    !root.contains(document.activeElement)
  ) {
    event.preventDefault();
    wrapTo?.focus();
  }
}

interface AllAreasProps {
  id: string;
  /** The desktop panel under the bar, or the full-screen sheet below 1200px. */
  variant: "panel" | "sheet";
  /** The button that opened it: a tap there toggles, it is not "outside". */
  trigger: RefObject<HTMLButtonElement | null>;
  /** `true` when focus belongs back on the trigger. */
  onClose: (returnFocus: boolean) => void;
  onLogout?: () => void;
}

/**
 * "Alle Bereiche", the site header's menu, from the server's catalogue.
 *
 * Same markup classes and keyboard behaviour as the Django header
 * (`site_header.html` / `site_header.js`). The sheet's **Abmelden** is this
 * app's own logout, which asks before it drops unsent entries.
 */
export default function AllAreas({
  id,
  variant,
  trigger,
  onClose,
  onLogout,
}: AllAreasProps) {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const { catalogue, failed, reload } = useSiteNavigation();
  const root = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const missing = catalogue === null;

  useEffect(() => {
    close.current?.focus();
  }, []);

  // Opened without a menu (the app booted offline): try again now.
  useEffect(() => {
    if (missing) {
      reload();
    }
  }, [missing, reload]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose(true);
      } else if (event.key === "Tab" && variant === "sheet") {
        // The root is mounted for as long as this listener is.
        trapTab(event, root.current as HTMLElement);
      }
    };
    const onPointerDown = (event: PointerEvent): void => {
      const target = event.target as Node;
      if (
        root.current?.contains(target) !== true &&
        trigger.current?.contains(target) !== true
      ) {
        onClose(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [onClose, trigger, variant]);

  const sections = catalogue?.sections ?? [];
  const links = (items: (typeof sections)[number]["items"]) =>
    items.map((item) => (
      <li key={item.id}>
        <a
          href={item.url}
          {...(item.static ? { rel: "noopener", target: "_blank" } : {})}
        >
          {item.label}
        </a>
      </li>
    ));
  const note = missing ? (
    <p className="areas-note" role="status">
      {failed ? t("ui:header.areasOffline") : t("ui:header.areasLoading")}
    </p>
  ) : null;
  const closeButton = (
    <button
      aria-label={t("ui:header.closeMenu")}
      className="ls-icon-btn"
      onClick={() => onClose(true)}
      ref={close}
      type="button"
    >
      <Close size={22} />
    </button>
  );

  if (variant === "panel") {
    return (
      <div
        aria-label={t("ui:header.allAreas")}
        className="ls-panel"
        id={id}
        ref={root}
        role="dialog"
      >
        <div className="ls-panel__inner">
          <div className="ls-panel__top">{closeButton}</div>
          {note}
          <nav aria-label={t("ui:header.allAreas")} className="ls-panel__grid">
            {user === null ? null : (
              <div className="ls-panel__col">
                <a className="ls-panel__my-area" href={HOME_AREA_URL}>
                  <User className="areas-icon" size={18} />
                  {t("ui:header.myArea")}
                </a>
              </div>
            )}
            {sections.map((section) => (
              <div className="ls-panel__col" key={section.key}>
                <h2 className="ls-panel__heading">{section.name}</h2>
                <ul className="ls-panel__list">{links(section.items)}</ul>
              </div>
            ))}
          </nav>
        </div>
      </div>
    );
  }

  return (
    <div
      aria-label={t("ui:header.allAreas")}
      aria-modal="true"
      className="ls-sheet"
      id={id}
      ref={root}
      role="dialog"
    >
      <div className="ls-sheet__head">
        <h2 className="ls-sheet__title">{t("ui:header.allAreas")}</h2>
        {closeButton}
      </div>
      <div className="ls-sheet__scroll">
        <a className="ls-sheet__search" href="/?search=1">
          <Search className="areas-icon" size={18} />
          <span>{t("ui:header.searchPlaceholder")}</span>
        </a>
        {note}
        <nav aria-label={t("ui:header.allAreas")} className="ls-sheet__nav">
          {user === null ? null : (
            <a className="ls-sheet__my-area" href={HOME_AREA_URL}>
              <User className="areas-icon" size={18} />
              {t("ui:header.myArea")}
            </a>
          )}
          {sections.map((section) => (
            <details className="ls-accordion" key={section.key}>
              <summary className="ls-accordion__summary">
                <span>{section.name}</span>
                <ChevronDown className="ls-accordion__chevron" size={18} />
              </summary>
              <ul className="ls-accordion__list">{links(section.items)}</ul>
            </details>
          ))}
        </nav>
      </div>
      <div className="ls-sheet__foot">
        <a className="ls-sheet__foot-link" href="/help/">
          <Help size={18} />
          {t("ui:header.help")}
        </a>
        {onLogout === undefined ? null : (
          <button
            className="ls-sheet__foot-link"
            onClick={() => {
              onClose(false);
              onLogout();
            }}
            type="button"
          >
            <LogOut size={18} />
            {t("ui:account.logout")}
          </button>
        )}
      </div>
    </div>
  );
}
