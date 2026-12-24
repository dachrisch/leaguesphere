/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * Passcheck permissioned client on packages/ls-client.
 * The original axios client was deleted in the Layer 10 follow-up; api.ts
 * keeps the public import path stable. Error shape and the 401 policy stay
 * app-side.
 */
import {
  clearToken,
  createClient,
  LsApiError,
  readLoginUrl,
  readToken,
} from 'ls-client';

import { PASSCHECK_URL } from '../common/routes';
import { t } from '../i18n/translate';

export type ApiError = { message: string };

/** Production 401 resolves undefined after the redirect, like the legacy back. */
const REDIRECTED = Symbol('passcheck-redirected');

function getCookie(name: string): string | null {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

function client() {
  const token = readToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (token) {
    headers.Authorization = `Token ${token}`;
  }
  return createClient({
    headers,
    // The legacy back mutated axios.defaults.xsrfCookieName/xsrfHeaderName;
    // the shared back injects the same names per client instead.
    csrf: {
      cookieName: 'csrftoken',
      headerName: 'X-CSRFToken',
      getCookie,
    },
    errorMessage: (response) =>
      t('ui:api.requestFailed', { status: response.status }),
    onUnauthorized: () => {
      if (import.meta.env.MODE === 'production') {
        // The login page starts a session and issues no Knox token. A stale
        // token would win over that session and send the user back here.
        clearToken();
        window.location.href = `${readLoginUrl()}?next=${encodeURIComponent(PASSCHECK_URL)}`;
        throw REDIRECTED;
      } else {
        alert(`localStorage.setItem('token', '${readToken()}')`);
        throw { message: t('ui:api.signInFirst') } as ApiError;
      }
    },
  });
}

function toApiError(error: unknown): never {
  if (
    typeof error === 'object' &&
    error !== null &&
    'message' in error &&
    !(error instanceof LsApiError)
  ) {
    throw error as ApiError; // already the app's plain error from the 401 policy
  }
  const apiError = error as LsApiError;
  let message = apiError.message;
  const data = apiError.body;
  if (typeof data === 'object' && data !== null && 'detail' in data) {
    message = String((data as { detail: unknown }).detail);
  }
  throw { message } as ApiError;
}

export async function apiGet(url: string): Promise<any> {
  try {
    const data = await client().request<any>('GET', url);
    if (data) {
      return data;
    }
    return undefined;
  } catch (error) {
    if (error === REDIRECTED) {
      return undefined;
    }
    console.error('api ERROR', error);
    return toApiError(error);
  }
}

export async function apiPut(url: string, body: unknown): Promise<void> {
  try {
    await client().request('PUT', url, { body });
  } catch (error) {
    console.error(error);
    toApiError(error);
  }
}
