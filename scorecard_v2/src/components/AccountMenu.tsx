import {
  useEffect,
  useId,
  useRef,
  useState,
  type FocusEvent,
} from "react";
import { useTranslation } from "react-i18next";
import { LanguageSelector } from "ls-i18n";

import { useCurrentUser } from "../app/currentUser";
import { useSiteNavigation } from "../app/siteNavigation";
import AppFooter from "./AppFooter";
import { LogOut, User } from "./icons";
import ThemeToggle from "./ThemeToggle";
import UserAvatar from "./UserAvatar";

interface AccountMenuProps {
  /** Ends the session; omitted where the flow has no logout action. */
  onLogout?: () => void;
}

/**
 * The top bar's only account control: the avatar opens the site's account menu
 * (username, email, Mein Bereich, Meine Zugänge, Anfragen) plus what only this
 * app has: the theme choice.
 *
 * The LeagueSphere small print (version, Impressum, Datenschutz) closes the
 * menu, since no screen carries a footer any more.
 *
 * The bar is left with back · sync badge · avatar, so the controls that used to
 * crowd it (theme icon, the word "Abmelden") now have room to be readable at
 * 320px. The menu is a non-modal dialog: focus moves onto it when it opens and
 * back to the avatar on Escape or an explicit dismissal, but Tab is not trapped
 * — it is a menu, not a task. A pointer down anywhere outside closes it.
 */
export default function AccountMenu({ onLogout }: AccountMenuProps) {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const username = user?.username.trim() ?? "";
  const email = user?.email?.trim() ?? "";
  const access = useSiteNavigation().catalogue?.access ?? null;
  const requests = access?.open_requests ?? 0;
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const titleId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") {
        return;
      }
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    };
    const onPointerDown = (event: PointerEvent): void => {
      const target = event.target;
      if (target instanceof Node && !root.current?.contains(target)) {
        setOpen(false);
        // Dismissing with a tap on empty space puts focus back on the avatar;
        // a tap on another control still lets that control take focus.
        trigger.current?.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      menu.current?.focus();
    }
  }, [open]);

  /**
   * Tab may leave the menu without an Escape or a pointer event. When focus
   * moves to anything outside the account trigger + panel, the menu closes;
   * focus itself is left where the keyboard put it.
   */
  const onBlur = (event: FocusEvent<HTMLDivElement>): void => {
    if (!open) {
      return;
    }
    const next = event.relatedTarget;
    if (next instanceof Node && root.current?.contains(next)) {
      return;
    }
    setOpen(false);
  };

  return (
    <div className="account" onBlur={onBlur} ref={root}>
      <button
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={
          requests > 0
            ? t("ui:account.triggerRequests", { requests })
            : t("ui:account.trigger")
        }
        className="ls-avatar"
        onClick={() => setOpen((current) => !current)}
        ref={trigger}
        title={t("ui:account.trigger")}
        type="button"
      >
        <UserAvatar />
        {requests > 0 ? (
          <span aria-hidden="true" className="ls-avatar__badge">
            {requests}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          aria-labelledby={titleId}
          aria-modal="false"
          className="ls-account"
          ref={menu}
          role="dialog"
          tabIndex={-1}
        >
          <h2 className="sr-only" id={titleId}>
            {t("ui:account.heading")}
          </h2>
          <div className="ls-account__section">
            <div className="ls-account__identity">
              <span className="ls-account__username">
                {username === "" ? t("ui:account.signedOut") : username}
              </span>
              {email === "" ? null : (
                <span className="ls-account__email">{email}</span>
              )}
            </div>
            {user === null ? null : (
              <a className="ls-account__item" href="/home/">
                <span>{t("ui:header.myArea")}</span>
                <User className="areas-icon" size={18} />
              </a>
            )}
          </div>
          {access === null ? null : (
            <div className="ls-account__section">
              <a className="ls-account__item" href={access.my_url}>
                {t("ui:account.myAccesses")}
              </a>
              {access.inbox_url === null ? null : (
                <a className="ls-account__item" href={access.inbox_url}>
                  <span>{t("ui:account.requests")}</span>
                  {requests > 0 ? (
                    <span className="ls-account__count">{requests}</span>
                  ) : null}
                </a>
              )}
            </div>
          )}
          <div className="ls-account__section">
            <p className="ls-account__heading">{t("ui:account.themeLabel")}</p>
            <ThemeToggle />
          </div>
          <div className="ls-account__section account-language">
            <p className="ls-account__heading">{t("ui:label.language")}</p>
            <LanguageSelector />
          </div>
          {onLogout === undefined ? null : (
            <div className="ls-account__section">
              <button
                className="ls-account__item"
                onClick={() => {
                  setOpen(false);
                  onLogout();
                }}
                type="button"
              >
                <span>{t("ui:account.logout")}</span>
                <LogOut className="areas-icon" size={18} />
              </button>
            </div>
          )}
          <AppFooter />
        </div>
      ) : null}
    </div>
  );
}
