import { useEffect, useId, useRef, useState } from 'react';
import type { CurrentUser } from 'ls-client';
import { clearToken, createClient, readLoginUrl, readToken } from 'ls-client';
import { LanguageSelector } from 'ls-i18n';
import { useTranslation } from 'react-i18next';

import { BRAND, BRAND_ASSETS } from '../brand';
import { SCORECARD_URL } from '../common/routes';

const BRAND_PASSCHECK = 'Passcheck';
const BRAND_SCORECARD = 'Scorecard';

const HOME_URL = '/';
const HELP_URL = '/help/';
const SEARCH_URL = '/?search=1';
const MY_ACCESS_URL = '/access/my/';
const REQUESTS_URL = '/access/inbox/';
const LIVE_URL = '/liveticker/v2/';
const LOGOUT_API_URL = '/accounts/auth/logout/';
const LOGIN_URL = '/login/';
const LIVE_REFRESH_MS = 60000;

interface NavigationBarProps {
  /** Omit to resolve the signed-in official from `/accounts/auth/user/`. */
  user?: CurrentUser | null;
  /** Omit to resolve the live state from `/liveticker/status/`. */
  live?: LiveSummary | null;
  requestCount?: number;
  onLogout?: () => void;
}

interface LiveSummary {
  count: number;
  href: string;
}

type LiveStatusResponse = {
  state: string;
  live_count: number;
  href: string;
};

function initialsOf(username: string): string {
  return username.trim().slice(0, 2).toUpperCase();
}

function authHeaders(): Record<string, string> {
  const token = readToken();
  return token ? { Authorization: `Token ${token}` } : {};
}

async function loadCurrentUser(): Promise<CurrentUser | null> {
  try {
    return await createClient({
      headers: authHeaders(),
      credentials: 'same-origin',
    }).request<CurrentUser>('GET', '/accounts/auth/user/');
  } catch {
    return null;
  }
}

async function loadLiveStatus(): Promise<LiveSummary | null> {
  try {
    const status = await createClient({ credentials: 'same-origin' }).request<
      LiveStatusResponse
    >('GET', '/liveticker/status/');
    if (status.state === 'live' && status.live_count > 0) {
      return { count: status.live_count, href: status.href || LIVE_URL };
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Clear the local Knox token and navigate to the login page.
 *
 * Revoking the server-side token is best effort: a network failure must not
 * leave a shared field device logged in, so storage is cleared regardless.
 */
export async function logoutPasscheck(
  navigate: (url: string) => void,
): Promise<void> {
  const token = readToken();
  if (token) {
    try {
      await createClient({
        headers: { Authorization: `Token ${token}` },
        credentials: 'same-origin',
      }).request('POST', LOGOUT_API_URL);
    } catch {
      /* the local token is dropped below even when the server call fails */
    }
  }
  clearToken();
  navigate(LOGIN_URL);
}

function useResolvedUser(
  propUser: CurrentUser | null | undefined,
): CurrentUser | null {
  const [loadedUser, setLoadedUser] = useState<CurrentUser | null>(null);
  useEffect(() => {
    if (propUser !== undefined) {
      return undefined;
    }
    let alive = true;
    void loadCurrentUser().then((user) => {
      if (alive && user !== null) {
        setLoadedUser(user);
      }
    });
    return () => {
      alive = false;
    };
  }, [propUser]);
  return propUser !== undefined ? propUser : loadedUser;
}

function useResolvedLive(
  propLive: LiveSummary | null | undefined,
): LiveSummary | null {
  const [loadedLive, setLoadedLive] = useState<LiveSummary | null>(null);
  useEffect(() => {
    if (propLive !== undefined) {
      return undefined;
    }
    let alive = true;
    const refresh = () => {
      void loadLiveStatus().then((live) => {
        if (alive) {
          setLoadedLive(live);
        }
      });
    };
    refresh();
    const timer = window.setInterval(refresh, LIVE_REFRESH_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [propLive]);
  return propLive !== undefined ? propLive : loadedLive;
}

const defaultLogout = () => {
  void logoutPasscheck((url) => window.location.assign(url));
};

const NavigationBar: React.FC<NavigationBarProps> = ({
  user: userProp,
  live: liveProp,
  requestCount = 0,
  onLogout,
}) => {
  const { t } = useTranslation();
  const user = useResolvedUser(userProp);
  const live = useResolvedLive(liveProp);
  const [accountOpen, setAccountOpen] = useState(false);
  const accountRef = useRef<HTMLDivElement>(null);
  const accountTriggerRef = useRef<HTMLButtonElement>(null);
  const accountMenuId = useId();
  const accountLabel =
    requestCount > 0
      ? t('ui:nav.accountWithRequests', { count: requestCount })
      : t('ui:nav.account');

  useEffect(() => {
    if (!accountOpen) {
      return undefined;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setAccountOpen(false);
        accountTriggerRef.current?.focus();
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      const root = accountRef.current;
      if (root !== null && !root.contains(event.target as Node)) {
        setAccountOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('pointerdown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('pointerdown', onPointerDown);
    };
  }, [accountOpen]);

  const handleLogout = () => {
    setAccountOpen(false);
    if (onLogout === undefined) {
      defaultLogout();
    } else {
      onLogout();
    }
  };

  return (
    <>
      <header
        className="ls-app-header"
        data-testid="app-header"
        style={{ backgroundColor: BRAND.navy, color: BRAND.cream }}
      >
        <nav aria-label={t('ui:nav.navigation')} className="ls-app-bar">
          <a
            aria-label={t('ui:nav.brandHome')}
            className="ls-app-brand"
            href={HOME_URL}
          >
            <img
              alt=""
              className="ls-app-brand__mark"
              height={32}
              src={BRAND_ASSETS.ballOnDark}
              width={32}
            />
            <img
              alt=""
              className="ls-app-brand__word"
              height={20}
              src={BRAND_ASSETS.wordmarkLight}
              width={159}
            />
          </a>
          <span aria-hidden="true" className="ls-app-bar__spacer" />
          <a
            aria-label={t('ui:nav.search')}
            className="ls-app-icon-btn ls-app-search"
            href={SEARCH_URL}
            title={t('ui:nav.search')}
          >
            <i aria-hidden="true" className="bi bi-search" />
          </a>
          {live !== null && live.count > 0 ? (
            <a
              aria-label={t('ui:nav.liveTicker', { count: live.count })}
              className="ls-app-live"
              href={live.href}
            >
              <span aria-hidden="true" className="ls-app-live__dot" />
              <span className="ls-app-live__word">{t('ui:nav.livePrefix')}</span>
              {live.count}
            </a>
          ) : null}
          <a
            aria-label={t('ui:nav.help')}
            className="ls-app-icon-btn ls-app-help"
            href={HELP_URL}
            title={t('ui:nav.help')}
          >
            <i aria-hidden="true" className="bi bi-question-circle" />
          </a>
          {user !== null ? (
            <div className="ls-app-account" ref={accountRef}>
              <button
                aria-controls={accountMenuId}
                aria-expanded={accountOpen}
                aria-haspopup="dialog"
                aria-label={accountLabel}
                className="ls-app-avatar"
                onClick={() => setAccountOpen((current) => !current)}
                ref={accountTriggerRef}
                type="button"
              >
                <span aria-hidden="true" className="ls-app-avatar__initials">
                  {initialsOf(user.username)}
                </span>
                {requestCount > 0 ? (
                  <span aria-hidden="true" className="ls-app-avatar__badge">
                    {requestCount}
                  </span>
                ) : null}
              </button>
              {accountOpen ? (
                <div
                  aria-label={t('ui:nav.account')}
                  className="ls-app-account__menu"
                  id={accountMenuId}
                  role="dialog"
                >
                  <a className="ls-app-account__item" href={MY_ACCESS_URL}>
                    {t('ui:nav.myAccesses')}
                  </a>
                  <a className="ls-app-account__item" href={REQUESTS_URL}>
                    {t('ui:nav.requests')}
                  </a>
                  <div className="ls-app-account__language">
                    <LanguageSelector />
                  </div>
                  <button
                    className="ls-app-account__item ls-app-account__logout"
                    onClick={handleLogout}
                    type="button"
                  >
                    {t('ui:nav.logout')}
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <a className="ls-app-signin" href={readLoginUrl()}>
              {t('ui:nav.signIn')}
            </a>
          )}
        </nav>
      </header>
      <div className="ls-app-toolbar">
        <span className="ls-app-toolbar__title">{BRAND_PASSCHECK}</span>
        <a className="ls-app-toolbar__link" href={SCORECARD_URL}>
          {BRAND_SCORECARD}
        </a>
        {user === null ? <LanguageSelector /> : null}
      </div>
    </>
  );
};

export default NavigationBar;
