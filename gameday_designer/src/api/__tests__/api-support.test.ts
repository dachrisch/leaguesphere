/// <reference types="vite/client" />
import { describe, expect, it } from 'vitest';
import { LsApiError } from 'ls-client';

import { readCsrfCookie, toAxiosLikeError } from '../apiSupport';

function setCookie(value: string): void {
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    writable: true,
    value,
  });
}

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
