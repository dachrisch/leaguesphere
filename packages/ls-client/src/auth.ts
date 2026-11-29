import type { TokenStorage } from './types';

/** The canonical token key. There is no production writer of the legacy key. */
export const TOKEN_KEY = 'token';
export const LEGACY_TOKEN_KEY = 'authToken';

export function createAuth(storage?: TokenStorage) {
  // Resolve lazily: tests and iframes can replace window.localStorage after
  // this module was imported, and the read must see the current store.
  const store = (): TokenStorage => storage ?? localStorage;
  return {
    /**
     * During migration the dead legacy key is still read so designer/journey
     * request signatures stay identical. Canonical `token` always wins.
     */
    readToken(): string | null {
      const current = store();
      return current.getItem(TOKEN_KEY) ?? current.getItem(LEGACY_TOKEN_KEY);
    },
    /** Canonical key only — there is deliberately no dual-write. */
    writeToken(token: string): void {
      store().setItem(TOKEN_KEY, token);
    },
    /** Both keys, while the temporary fallback exists. */
    clearToken(): void {
      const current = store();
      current.removeItem(TOKEN_KEY);
      current.removeItem(LEGACY_TOKEN_KEY);
    },
  };
}

// No storage is captured at import time.
const defaultAuth = createAuth();

export const readToken = defaultAuth.readToken;
export const writeToken = defaultAuth.writeToken;
export const clearToken = defaultAuth.clearToken;
