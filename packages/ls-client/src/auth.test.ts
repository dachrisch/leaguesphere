import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { clearToken, createAuth, LEGACY_TOKEN_KEY, readToken, TOKEN_KEY, writeToken } from './auth';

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

describe('token contract', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sees a localStorage replaced after module import', () => {
    vi.stubGlobal('localStorage', memoryStorage({ [TOKEN_KEY]: 'stubbed' }));
    expect(readToken()).toBe('stubbed');
  });

  it('reads the canonical key first', () => {
    localStorage.setItem(TOKEN_KEY, 'canonical');
    localStorage.setItem(LEGACY_TOKEN_KEY, 'legacy');
    expect(readToken()).toBe('canonical');
  });

  it('falls back to the legacy key when the canonical key is absent', () => {
    localStorage.setItem(LEGACY_TOKEN_KEY, 'legacy');
    expect(readToken()).toBe('legacy');
  });

  it('returns null when neither key is present', () => {
    expect(readToken()).toBeNull();
  });

  it('writes only the canonical key', () => {
    writeToken('new-token');
    expect(localStorage.getItem(TOKEN_KEY)).toBe('new-token');
    expect(localStorage.getItem(LEGACY_TOKEN_KEY)).toBeNull();
  });

  it('clears both keys during migration', () => {
    localStorage.setItem(TOKEN_KEY, 'canonical');
    localStorage.setItem(LEGACY_TOKEN_KEY, 'legacy');
    clearToken();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(localStorage.getItem(LEGACY_TOKEN_KEY)).toBeNull();
  });

  it('createAuth uses localStorage by default and an injected storage when given', () => {
    localStorage.setItem(TOKEN_KEY, 'from-browser');
    expect(createAuth().readToken()).toBe('from-browser');

    const injected = memoryStorage({ [LEGACY_TOKEN_KEY]: 'from-injected' });
    const auth = createAuth(injected);
    expect(auth.readToken()).toBe('from-injected');
    auth.writeToken('written');
    expect(injected.snapshot()).toEqual({
      [LEGACY_TOKEN_KEY]: 'from-injected',
      [TOKEN_KEY]: 'written',
    });
    auth.clearToken();
    expect(injected.snapshot()).toEqual({});
  });
});
