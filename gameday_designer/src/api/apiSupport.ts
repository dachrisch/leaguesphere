/**
 * Transport helpers shared by the two designer clients.
 *
 * These are app-side adapters: the core owns the request, the app keeps the
 * axios-visible error shape its callers still expect.
 */
import { LsApiError, readLoginUrl } from 'ls-client';

/**
 * Where to send an expired session: the server-provided login route with
 * `?next=` back to the page whose session expired, so signing in returns the
 * user to the designer instead of `LOGIN_REDIRECT_URL` (`home`).
 *
 * The route itself is never hard-coded. The index template renders
 * `{% url 'login' %}` into `window.__LS_LOGIN_URL__` and `readLoginUrl()`
 * reads it (#3021); its fallback covers pages that run the bundle without the
 * template.
 */
export function loginUrl(
  screen: Pick<Location, 'pathname' | 'search'> = window.location
): string {
  const target = readLoginUrl();
  const next = encodeURIComponent(`${screen.pathname}${screen.search}`);
  return `${target}${target.includes('?') ? '&' : '?'}next=${next}`;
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
