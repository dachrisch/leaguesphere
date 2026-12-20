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
import AppFooter from "./AppFooter";
import ThemeToggle from "./ThemeToggle";
import UserAvatar from "./UserAvatar";

interface AccountMenuProps {
  /** Ends the session; omitted where the flow has no logout action. */
  onLogout?: () => void;
}

/**
 * The top bar's only account control: the avatar opens a small menu with the
 * identity, the theme choice and **Abmelden**.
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
        aria-label={t("ui:account.trigger")}
        className="appbar-btn account-trigger"
        onClick={() => setOpen((current) => !current)}
        ref={trigger}
        title={t("ui:account.trigger")}
        type="button"
      >
        <UserAvatar />
      </button>

      {open ? (
        <div
          aria-labelledby={titleId}
          aria-modal="false"
          className="accountmenu"
          ref={menu}
          role="dialog"
          tabIndex={-1}
        >
          <p className="accounthead" id={titleId}>
            {t("ui:account.heading")}
          </p>
          <p className="accountname">
            {username === ""
              ? t("ui:account.signedOut")
              : t("ui:account.signedInAs", { username })}
          </p>
          <p className="accountlabel">{t("ui:account.themeLabel")}</p>
          <ThemeToggle />
          <p className="accountlabel">{t("ui:label.language")}</p>
          <LanguageSelector />
          {onLogout === undefined ? null : (
            <button
              className="accountlogout"
              onClick={() => {
                setOpen(false);
                onLogout();
              }}
              type="button"
            >
              {t("ui:account.logout")}
            </button>
          )}
          <AppFooter />
        </div>
      ) : null}
    </div>
  );
}
