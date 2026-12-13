import { LsApiError } from './error';
import type { ClientConfig, Fetcher, RequestOptions } from './types';

const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
let languageProvider: (() => string) | undefined;

/** Set the app's current language source; pass undefined to clear it. */
export function setLanguageProvider(provider: (() => string) | undefined): void {
  languageProvider = provider;
}

/** `Retry-After` in whole seconds, or null when absent/invalid/negative. */
export function parseRetryAfter(response: Response): number | null {
  const header = response.headers?.get('Retry-After') ?? null;
  if (header === null) {
    return null;
  }
  const seconds = Number.parseInt(header, 10);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}

/**
 * JSON → parsed value; 204/empty → undefined; non-JSON → raw text.
 * json() first so minimal fetch stubs that only implement json() keep working,
 * exactly as the clients being replaced expected.
 */
async function readBody(
  response: Response,
  strictJson: boolean
): Promise<unknown> {
  // Keep an unread copy: a failed json() consumes the body on a real Response.
  const fallback =
    typeof response.clone === 'function' ? response.clone() : response;
  if (typeof response.json === 'function') {
    try {
      return await response.json();
    } catch (error) {
      if (strictJson) {
        // Preserve the legacy response.json() rejection verbatim.
        throw error;
      }
    }
  }
  // Stubs may expose only text(); parse it the way the legacy clients did.
  if (typeof fallback.text !== 'function') {
    return undefined;
  }
  const text = await fallback.text();
  if (text.length === 0) {
    return undefined;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/**
 * One typed request core. Every header, credential and body decision is
 * explicit so an axios→fetch migration cannot silently change a request
 * signature; app-specific policies are injected through `ClientConfig`.
 */
export function createClient(config: ClientConfig = {}) {
  const fetcher: Fetcher = config.fetcher ?? ((input, init) => fetch(input, init));

  return {
    async request<T>(
      method: string,
      path: string,
      options: RequestOptions = {}
    ): Promise<T> {
      const requestMethod = method.toUpperCase();
      const base =
        options.baseURL === undefined ? config.baseURL : options.baseURL;
      const url = base ? `${base}${path}` : path;

      const headers: Record<string, string> = { ...(config.headers ?? {}) };
      if (options.headers !== undefined) {
        Object.assign(headers, options.headers);
      }
      const hasAcceptLanguage = Object.keys(headers).some(
        (name) => name.toLowerCase() === 'accept-language'
      );
      if (languageProvider !== undefined && !hasAcceptLanguage) {
        headers['Accept-Language'] = languageProvider();
      }
      if (config.authorization !== undefined) {
        headers.Authorization = config.authorization;
      }
      if (
        UNSAFE_METHODS.has(requestMethod) &&
        config.csrf !== undefined
      ) {
        const cookie = config.csrf.getCookie(config.csrf.cookieName);
        if (cookie !== null) {
          headers[config.csrf.headerName] = cookie;
        }
      }
      if (
        config.deviceHeaderName !== undefined &&
        options.deviceId !== undefined &&
        options.deviceId !== null
      ) {
        headers[config.deviceHeaderName] = options.deviceId;
      }

      let body: BodyInit | undefined;
      if (options.body !== undefined) {
        body = JSON.stringify(options.body);
        if (headers['Content-Type'] === undefined) {
          headers['Content-Type'] = 'application/json';
        }
      } else if (options.rawBody !== undefined) {
        body = options.rawBody;
      }

      let finalUrl = url;
      if (options.params !== undefined) {
        const params = new URLSearchParams();
        for (const [key, value] of Object.entries(options.params)) {
          if (value !== null && value !== undefined) {
            params.set(key, String(value));
          }
        }
        const query = params.toString();
        if (query.length > 0) {
          finalUrl = `${url}${url.includes('?') ? '&' : '?'}${query}`;
        }
      }

      // GET is fetch's implicit default; omitting it preserves the exact
      // fetcher/init signature of the clients being replaced.
      const init: RequestInit = { headers };
      if (requestMethod !== 'GET') {
        init.method = requestMethod;
      }
      if (config.credentials !== undefined) {
        init.credentials = config.credentials;
      }
      if (options.credentials !== undefined) {
        init.credentials = options.credentials;
      }
      const cache = options.cache !== undefined ? options.cache : config.cache;
      if (cache !== undefined) {
        init.cache = cache;
      }
      if (body !== undefined) {
        init.body = body;
      }
      if (options.signal !== undefined) {
        init.signal = options.signal;
      }

      let response: Response;
      try {
        response = await fetcher(finalUrl, init);
      } catch (error) {
        throw new LsApiError(
          0,
          error instanceof Error ? error.message : String(error)
        );
      }

      if (!response.ok) {
        // 401 policy runs before any body read: a malformed error body must
        // never prevent the app's onUnauthorized callback.
        if (response.status === 401) {
          config.onUnauthorized?.();
        }
        let errorBody: unknown;
        try {
          errorBody = await readBody(response, false);
        } catch {
          // A dropped error body must not hide the server's status code.
          errorBody = undefined;
        }
        const message = config.errorMessage
          ? config.errorMessage(response, errorBody)
          : `HTTP ${response.status}`;
        throw new LsApiError(
          response.status,
          message,
          errorBody,
          parseRetryAfter(response)
        );
      }
      const parsed = await readBody(response, config.strictJson === true);
      return parsed as T;
    },
  };
}
