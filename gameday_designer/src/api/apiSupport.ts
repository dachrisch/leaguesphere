/**
 * Layer 6 transport helpers shared by the two designer clients.
 *
 * These are app-side adapters: the core owns the request, the app keeps the
 * legacy axios-visible shapes until the single deletion layer (§3.2 of the
 * Phase 4 plan).
 */
import { LsApiError } from 'ls-client';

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
