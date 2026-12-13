/// <reference types="vite/client" />
import { describe, expect, it } from 'vitest';
import { DEFAULT_LOGIN_URL, LsApiError } from 'ls-client';

import { loginUrl, readCsrfCookie, toAxiosLikeError } from '../apiSupport';

function setCookie(value: string): void {
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    writable: true,
    value,
  });
}

/** The page global the index template renders (`{% url 'login' %}`). */
function setLoginRoute(value: string | null): void {
  if (value === null) {
    delete window.__LS_LOGIN_URL__;
    return;
  }
  window.__LS_LOGIN_URL__ = value;
}

const DESIGN_PAGE = { pathname: '/gamedays/gameday/design/', search: '?season=5' };

describe('loginUrl', () => {
  it('sends an expired session back to the server login route with next', () => {
    setLoginRoute('/anmelden/');
    expect(loginUrl(DESIGN_PAGE)).toBe(
      '/anmelden/?next=%2Fgamedays%2Fgameday%2Fdesign%2F%3Fseason%3D5'
    );
    setLoginRoute(null);
  });

  it('falls back to the server route when the page carries none', () => {
    setLoginRoute(null);
    expect(loginUrl(DESIGN_PAGE)).toBe(
      '/login/?next=%2Fgamedays%2Fgameday%2Fdesign%2F%3Fseason%3D5'
    );
    expect(DEFAULT_LOGIN_URL).toBe('/login/');
  });

  it('joins next with & when the login route already has a query', () => {
    setLoginRoute('/login/?lang=de');
    expect(loginUrl(DESIGN_PAGE)).toBe(
      '/login/?lang=de&next=%2Fgamedays%2Fgameday%2Fdesign%2F%3Fseason%3D5'
    );
    setLoginRoute(null);
  });
});

describe('readCsrfCookie', () => {
  it('decodes a matching cookie and ignores the others', () => {
    setCookie('other=x; csrftoken=a%20b; last=z');
    expect(readCsrfCookie('csrftoken')).toBe('a b');
  });

  it('returns null when no cookie has the requested name', () => {
    setCookie('other=x; session=y');
    expect(readCsrfCookie('csrftoken')).toBeNull();
  });

  it('returns null when document.cookie is empty', () => {
    setCookie('');
    expect(readCsrfCookie('csrftoken')).toBeNull();
  });
});

describe('toAxiosLikeError', () => {
  it('wraps an LsApiError with the legacy axios response shape', () => {
    let thrown: unknown;
    try {
      toAxiosLikeError(new LsApiError(403, 'HTTP 403', { detail: 'Forbidden' }));
    } catch (error) {
      thrown = error;
    }
    const wrapped = thrown as Error & { response: { status: number; data: unknown } };
    expect(wrapped).toBeInstanceOf(Error);
    expect(wrapped.message).toBe('HTTP 403');
    expect(wrapped.response.status).toBe(403);
    expect(wrapped.response.data).toEqual({ detail: 'Forbidden' });
  });

  it('rethrows non-LsApiError values untouched', () => {
    const raw = new Error('cookie store failed');
    let thrown: unknown;
    try {
      toAxiosLikeError(raw);
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toBe(raw);
  });
});
