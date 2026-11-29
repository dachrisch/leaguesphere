import type { TokenStorage } from './types';

/** The canonical token key. There is no production writer of the legacy key. */
export const TOKEN_KEY = 'token';
export const LEGACY_TOKEN_KEY = 'authToken';

export function createAuth(storage: TokenStorage = localStorage) {
  return {
    /**
     * During migration the dead legacy key is still read so designer/journey
     * request signatures stay identical. Canonical `token` always wins.
     */
    readToken(): string | null {
      return storage.getItem(TOKEN_KEY) ?? storage.getItem(LEGACY_TOKEN_KEY);
    },
    /** Canonical key only — there is deliberately no dual-write. */
    writeToken(token: string): void {
      storage.setItem(TOKEN_KEY, token);
    },
    /** Both keys, while the temporary fallback exists. */
    clearToken(): void {
      storage.removeItem(TOKEN_KEY);
      storage.removeItem(LEGACY_TOKEN_KEY);
    },
  };
}

const defaultAuth = createAuth();

export const readToken = defaultAuth.readToken;
export const writeToken = defaultAuth.writeToken;
export const clearToken = defaultAuth.clearToken;
