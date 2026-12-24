import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CurrentUser } from 'ls-client';

import i18n from '../../i18n/testConfig';
import NavigationBar, { logoutPasscheck } from '../NavigationBar';

const SIGNED_IN: CurrentUser = { id: 7, username: 'max.muster' };

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
}

function requestHeaders(init?: RequestInit): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

beforeEach(() => {
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  localStorage.clear();
});

afterEach(async () => {
  vi.unstubAllGlobals();
  localStorage.clear();
  document.cookie = 'django_language=; Path=/; Max-Age=0';
  await i18n.changeLanguage('de');
});

describe('NavigationBar', () => {
  it('renders the option D brand bar and right block for a signed-in user', () => {
    render(
      <NavigationBar
        user={SIGNED_IN}
        live={null}
        requestCount={2}
        onLogout={vi.fn()}
      />,
    );

    expect(
      screen.getByRole('navigation', { name: 'Hauptnavigation' }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('app-header')).toHaveStyle({
      backgroundColor: '#16294B',
      color: '#F3EEE2',
    });

    const home = screen.getByRole('link', { name: 'LeagueSphere Startseite' });
    expect(home).toHaveAttribute('href', '/');
    expect(home.querySelectorAll('img')).toHaveLength(2);
    expect(home.querySelector('img')).toHaveAttribute(
      'src',
      '/static/league_manager/brand/logo-ball-swoosh-on-dark.svg',
    );
    expect(home.querySelectorAll('img')[1]).toHaveAttribute(
      'src',
      '/static/league_manager/brand/logo-wordmark-light.svg',
    );

    expect(screen.getByRole('link', { name: 'Suche' })).toHaveAttribute(
      'href',
      '/?search=1',
    );
    expect(screen.getByRole('link', { name: 'Hilfe' })).toHaveAttribute(
      'href',
      '/help/',
    );
    expect(screen.getByRole('link', { name: 'Scorecard' })).toHaveAttribute(
      'href',
      '/scorecard/v2/',
    );
    expect(
      screen.queryByRole('link', { name: 'Anmelden' }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('combobox', { name: 'Sprache' }),
    ).not.toBeInTheDocument();

    const avatar = screen.getByRole('button', {
      name: 'Mein Konto, 2 offene Anfragen',
    });
    expect(avatar).toHaveTextContent('MA');
    expect(avatar).toHaveTextContent('2');
    expect(avatar).toHaveAttribute('aria-expanded', 'false');

    fireEvent.click(avatar);

    expect(avatar).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('dialog', { name: 'Mein Konto' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Meine Zugänge' })).toHaveAttribute(
      'href',
      '/access/my/',
    );
    expect(screen.getByRole('link', { name: 'Anfragen' })).toHaveAttribute(
      'href',
      '/access/inbox/',
    );

    fireEvent.change(screen.getByRole('combobox', { name: 'Sprache' }), {
      target: { value: 'en' },
    });
    expect(document.cookie).toContain('django_language=en');
  });

  it('shows the guest sign-in link and language selector without an avatar', () => {
    render(<NavigationBar user={null} live={null} />);

    const signIn = screen.getByRole('link', { name: 'Anmelden' });
    expect(signIn).toHaveAttribute('href', '/login/');
    expect(
      screen.queryByRole('button', { name: /Mein Konto/ }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Sprache' })).toBeInTheDocument();
  });

  it('renders English labels from the catalog', async () => {
    await i18n.changeLanguage('en');
    render(<NavigationBar user={null} live={null} />);

    expect(screen.getByRole('link', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Search' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Help' })).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'LeagueSphere home' }),
    ).toBeInTheDocument();
  });

  it('renders the live pill only when games are live', () => {
    const { rerender } = render(
      <NavigationBar
        user={null}
        live={{ count: 2, href: '/liveticker/today/' }}
      />,
    );

    const live = screen.getByRole('link', { name: 'Liveticker: 2 live' });
    expect(live).toHaveAttribute('href', '/liveticker/today/');
    expect(live).toHaveTextContent('Live · 2');

    rerender(
      <NavigationBar user={null} live={{ count: 0, href: '/liveticker/' }} />,
    );
    expect(
      screen.queryByRole('link', { name: /Liveticker/ }),
    ).not.toBeInTheDocument();

    rerender(<NavigationBar user={null} live={null} />);
    expect(
      screen.queryByRole('link', { name: /Liveticker/ }),
    ).not.toBeInTheDocument();
  });

  it('opens the account menu without a badge and handles Escape, outside clicks and logout', () => {
    const onLogout = vi.fn();
    render(
      <NavigationBar user={SIGNED_IN} live={null} onLogout={onLogout} />,
    );

    const avatar = screen.getByRole('button', { name: 'Mein Konto' });
    expect(avatar).toHaveTextContent('MA');
    fireEvent.click(avatar);

    const menu = screen.getByRole('dialog', { name: 'Mein Konto' });
    fireEvent.keyDown(document, { key: 'a' });
    expect(menu).toBeInTheDocument();

    fireEvent.pointerDown(menu);
    expect(menu).toBeInTheDocument();

    fireEvent.pointerDown(document.body);
    expect(
      screen.queryByRole('dialog', { name: 'Mein Konto' }),
    ).not.toBeInTheDocument();

    fireEvent.click(avatar);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(
      screen.queryByRole('dialog', { name: 'Mein Konto' }),
    ).not.toBeInTheDocument();
    expect(avatar).toHaveFocus();

    fireEvent.click(avatar);
    fireEvent.click(screen.getByRole('button', { name: 'Abmelden' }));
    expect(onLogout).toHaveBeenCalledTimes(1);
    expect(
      screen.queryByRole('dialog', { name: 'Mein Konto' }),
    ).not.toBeInTheDocument();
  });

  it('logs out locally when no logout callback is injected', async () => {
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    const fetchMock = vi.fn(async () => jsonResponse({}));
    vi.stubGlobal('fetch', fetchMock);
    localStorage.setItem('token', 'abc');

    render(<NavigationBar user={SIGNED_IN} live={null} />);
    fireEvent.click(screen.getByRole('button', { name: 'Mein Konto' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Abmelden' }));
    });

    expect(fetchMock).toHaveBeenCalled();
    expect(localStorage.getItem('token')).toBeNull();
    errorSpy.mockRestore();
  });

  it('loads the current user with the stored token and the live status when props are omitted', async () => {
    localStorage.setItem('token', 'abc');
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = requestUrl(input);
        if (url === '/accounts/auth/user/') {
          expect(requestHeaders(init).Authorization).toBe('Token abc');
          return jsonResponse({ id: 7, username: 'field.user' });
        }
        if (url === '/liveticker/status/') {
          return jsonResponse({
            state: 'live',
            live_count: 3,
            href: '/liveticker/today/',
          });
        }
        throw new Error(`unexpected ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    render(<NavigationBar />);

    expect(
      await screen.findByRole('button', { name: 'Mein Konto' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('link', { name: 'Liveticker: 3 live' }),
    ).toHaveAttribute('href', '/liveticker/today/');
  });

  it('treats a rejected user request as a guest and skips the live pill when idle', async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = requestUrl(input);
        if (url === '/accounts/auth/user/') {
          expect(requestHeaders(init).Authorization).toBeUndefined();
          throw new TypeError('network down');
        }
        if (url === '/liveticker/status/') {
          return jsonResponse({
            state: 'idle',
            live_count: 0,
            href: '/liveticker/',
          });
        }
        throw new Error(`unexpected ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    render(<NavigationBar />);

    expect(await screen.findByRole('link', { name: 'Anmelden' })).toHaveAttribute(
      'href',
      '/login/',
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(
      screen.queryByRole('link', { name: /Liveticker/ }),
    ).not.toBeInTheDocument();
  });

  it('falls back to the ticker path when a live response has no href', async () => {
    localStorage.setItem('token', 'abc');
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = requestUrl(input);
      if (url === '/accounts/auth/user/') {
        return jsonResponse({ id: 7, username: 'field.user' });
      }
      return jsonResponse({ state: 'live', live_count: 1, href: '' });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<NavigationBar />);

    expect(
      await screen.findByRole('link', { name: 'Liveticker: 1 live' }),
    ).toHaveAttribute('href', '/liveticker/v2/');
  });

  it('ignores a live response that reports no live games', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = requestUrl(input);
      if (url === '/accounts/auth/user/') {
        return jsonResponse({ id: 7, username: 'field.user' });
      }
      return jsonResponse({ state: 'live', live_count: 0, href: '' });
    });
    vi.stubGlobal('fetch', fetchMock);
    localStorage.setItem('token', 'abc');

    render(<NavigationBar />);

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(
      screen.queryByRole('link', { name: /Liveticker/ }),
    ).not.toBeInTheDocument();
  });

  it('ignores responses that settle after unmount', async () => {
    const resolvers: Array<(response: Response) => void> = [];
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolvers.push(resolve);
        }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const { unmount } = render(<NavigationBar />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    unmount();

    await act(async () => {
      resolvers[0](jsonResponse({ id: 7, username: 'late.user' }));
      resolvers[1](
        jsonResponse({ state: 'live', live_count: 1, href: '/liveticker/' }),
      );
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(
      screen.queryByRole('button', { name: 'Mein Konto' }),
    ).not.toBeInTheDocument();
  });
});

describe('logoutPasscheck', () => {
  it('revokes the Knox token, clears local storage and goes to login', async () => {
    localStorage.setItem('token', 'abc');
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(requestUrl(input)).toBe('/accounts/auth/logout/');
      expect(init?.method).toBe('POST');
      expect(requestHeaders(init).Authorization).toBe('Token abc');
      return jsonResponse({});
    });
    vi.stubGlobal('fetch', fetchMock);
    const navigate = vi.fn();

    await logoutPasscheck(navigate);

    expect(localStorage.getItem('token')).toBeNull();
    expect(navigate).toHaveBeenCalledWith('/login/');
  });

  it('clears the token even when the server logout fails and when no token exists', async () => {
    const navigate = vi.fn();
    const fetchMock = vi.fn(async () => {
      throw new TypeError('offline');
    });
    vi.stubGlobal('fetch', fetchMock);

    localStorage.setItem('token', 'abc');
    await logoutPasscheck(navigate);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem('token')).toBeNull();
    expect(navigate).toHaveBeenLastCalledWith('/login/');

    localStorage.clear();
    await logoutPasscheck(navigate);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(navigate).toHaveBeenCalledTimes(2);
  });
});
