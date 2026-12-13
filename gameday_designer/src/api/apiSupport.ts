/**
 * Transport helpers shared by the two designer clients.
 *
 * These are app-side adapters: the core owns the request, the app keeps the
 * axios-visible error shape its callers still expect.
 */
import { LsApiError } from 'ls-client';

/**
 * The login route, as the server serves it.
 *
 * A static bundle cannot know where the Django URLconf puts the login page, so
 * the index template injects `{% url 'login' %}` into
 * `window.__LS_LOGIN_URL__`. The fallback only covers pages that run the
 * bundle without that template (unit tests, an isolated dev server); it must
 * stay equal to `reverse("login")`, which the designer's Django test pins.
 */
export const DEFAULT_LOGIN_URL = '/login/';

declare global {
  interface Window {
    /** Rendered by `gameday_designer/templates/gameday_designer/index.html`. */
    __LS_LOGIN_URL__?: string;
  }
}

/** Where to send an expired session: the server-provided route, else the fallback. */
export function loginUrl(): string {
  return window.__LS_LOGIN_URL__ || DEFAULT_LOGIN_URL;
}

/** axios' `xsrfCookieName` reader, without the global `axios.defaults` mutation. */
export function readCsrfCookie(name: string): string | null {
  const cookie = document.cookie;
  if (cookie) {
    for (const entry of cookie.split(';')) {
      const trimmed = entry.trim();
      if (trimmed.startsWith(`${name}=`)) {
        return decodeURIComponent(trimmed.slice(name.length + 1));
      }
    }
  }
  return null;
}

/** Keep `error.response.status` / `error.response.data` for existing callers. */
export function toAxiosLikeError(error: unknown): never {
  if (error instanceof LsApiError) {
    const wrapped = new Error(error.message) as Error & {
      response: { status: number; data: unknown };
    };
    wrapped.response = { status: error.status, data: error.body };
    throw wrapped;
  }
  throw error;
}
