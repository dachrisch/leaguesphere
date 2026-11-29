import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { clearToken, createAuth, readToken, TOKEN_KEY, writeToken } from './auth';

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
    removeItem: (key: string) => {
      values.delete(key);
    },
    snapshot: () => Object.fromEntries(values),
  };
}

describe('canonical token contract (post-Layer 10)', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('reads the canonical key', () => {
    localStorage.setItem(TOKEN_KEY, 'canonical');
    expect(readToken()).toBe('canonical');
  });

  it('ignores the removed legacy key entirely', () => {
    localStorage.setItem('authToken', 'legacy');
    expect(readToken()).toBeNull();
  });

  it('returns null when no token is present', () => {
    expect(readToken()).toBeNull();
  });

  it('writes the canonical key', () => {
    writeToken('new-token');
    expect(localStorage.getItem(TOKEN_KEY)).toBe('new-token');
  });

  it('clears only the canonical key and leaves the legacy key untouched', () => {
    writeToken('canonical');
    localStorage.setItem('authToken', 'legacy');
    clearToken();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(localStorage.getItem('authToken')).toBe('legacy');
  });

  it('sees a localStorage replaced after module import', () => {
    vi.stubGlobal('localStorage', memoryStorage({ [TOKEN_KEY]: 'stubbed' }));
    expect(readToken()).toBe('stubbed');
  });

  it('createAuth uses localStorage by default and an injected storage when given', () => {
    localStorage.setItem(TOKEN_KEY, 'from-browser');
    expect(createAuth().readToken()).toBe('from-browser');

    const injected = memoryStorage({ [TOKEN_KEY]: 'from-injected' });
    const auth = createAuth(injected);
    expect(auth.readToken()).toBe('from-injected');
    auth.writeToken('written');
    expect(injected.snapshot()).toEqual({ [TOKEN_KEY]: 'written' });
    auth.clearToken();
    expect(injected.snapshot()).toEqual({});
  });
});
