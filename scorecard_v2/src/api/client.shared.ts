/**
 * Layer 9 migration of the scorecard v2 PWA client onto packages/ls-client.
 * Session auth, CSRF cookie, device header and offline semantics are unchanged;
 * the pre-move client is verbatim in client.legacy.ts.
 */
import { createClient, LsApiError } from 'ls-client';
import type { Fetcher } from 'ls-client';

const GENERIC_ERROR_MESSAGE = 'Die Anfrage ist fehlgeschlagen.';
const NETWORK_ERROR_MESSAGE = 'Keine Verbindung zum Server.';
const CSRF_COOKIE = 'csrftoken';
const DEVICE_HEADER = 'X-Scorecard-Device';

export interface RequestOptions {
  deviceId?: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;
  readonly detail?: string;

  constructor(status: number, body: unknown, detail?: string) {
    super(detail ?? GENERIC_ERROR_MESSAGE);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
    this.detail = detail;
  }
}

let deviceId: string | null = null;

export function setDeviceId(id: string | null): void {
  deviceId = id?.trim() || null;
}

function decodeCookieValue(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

function readCookie(name: string): string | null {
  for (const cookie of document.cookie.split(';')) {
    const separator = cookie.indexOf('=');
    if (separator === -1) {
      continue;
    }
    if (cookie.slice(0, separator).trim() === name) {
      return decodeCookieValue(cookie.slice(separator + 1).trim());
    }
  }
  return null;
}

function detailFrom(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('detail' in body)) {
    return undefined;
  }
  const { detail } = body as { detail?: unknown };
  return typeof detail === 'string' ? detail : undefined;
}

function toApiError(error: unknown): ApiError {
  // pragma: no branch -- adapters never re-enter with an ApiError (defensive)
  if (error instanceof ApiError) {
    return error;
  }
  if (error instanceof LsApiError && error.status !== 0) {
    const body = error.body ?? undefined;
    return new ApiError(error.status, body, detailFrom(body));
  }
  return new ApiError(0, null, NETWORK_ERROR_MESSAGE);
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  opts?: RequestOptions
): Promise<T> {
  const requestedDeviceId = opts?.deviceId === undefined ? deviceId : opts.deviceId;
  const headerDeviceId =
    requestedDeviceId === null ? null : requestedDeviceId.trim() || null;

  // v2 pins an explicit `method` on every request, including GET.
  const fetcher: Fetcher = (input, init) =>
    fetch(input, { ...init, method: init?.method ?? 'GET' });
  const client = createClient({
    fetcher,
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    csrf: {
      cookieName: CSRF_COOKIE,
      headerName: 'X-CSRFToken',
      // An empty csrftoken cookie is not a token: omit the header, as the
      // legacy client did (it checked `if (csrfToken)`).
      getCookie: (name) => {
        const value = readCookie(name);
        return value !== null && value.length > 0 ? value : null;
      },
    },
    deviceHeaderName: DEVICE_HEADER,
  });

  try {
    return await client.request<T>(method, path, {
      ...(body == null ? {} : { body }),
      deviceId: headerDeviceId,
    });
  } catch (error) {
    throw toApiError(error);
  }
}

export function apiGet<T>(path: string, opts?: RequestOptions): Promise<T> {
  return request<T>('GET', path, undefined, opts);
}

export function apiPost<T>(
  path: string,
  body?: unknown,
  opts?: RequestOptions
): Promise<T> {
  return request<T>('POST', path, body, opts);
}

export function apiPut<T>(
  path: string,
  body?: unknown,
  opts?: RequestOptions
): Promise<T> {
  return request<T>('PUT', path, body, opts);
}

export function apiDelete<T>(
  path: string,
  body?: unknown,
  opts?: RequestOptions
): Promise<T> {
  return request<T>('DELETE', path, body, opts);
}
