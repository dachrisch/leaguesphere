import type { TokenStorage } from './types';

/** The single canonical token key after the Layer 10 soak-gated removal. */
export const TOKEN_KEY = 'token';

export function createAuth(storage?: TokenStorage) {
  const store = (): TokenStorage => storage ?? localStorage;
  return {
    readToken(): string | null {
      return store().getItem(TOKEN_KEY);
    },
    writeToken(token: string): void {
      store().setItem(TOKEN_KEY, token);
    },
    clearToken(): void {
      store().removeItem(TOKEN_KEY);
    },
  };
}

// No storage is captured at import time.
const defaultAuth = createAuth();

export const readToken = defaultAuth.readToken;
export const writeToken = defaultAuth.writeToken;
export const clearToken = defaultAuth.clearToken;
