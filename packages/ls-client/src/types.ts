/** Minimal, explicit transport contract shared by every LeagueSphere frontend. */

export type Fetcher = (
  input: RequestInfo | URL,
  init?: RequestInit
) => Promise<Response>;

export interface CsrfConfig {
  cookieName: string;
  headerName: string;
  /** Supplied by the app so the core never reaches into its document. */
  getCookie: (name: string) => string | null;
}

export interface ClientConfig {
  baseURL?: string;
  headers?: Record<string, string>;
  credentials?: RequestCredentials;
  cache?: RequestCache;
  /** Already-formatted Authorization value (e.g. `Token abc`), when any. */
  authorization?: string;
  csrf?: CsrfConfig;
  deviceHeaderName?: string;
  fetcher?: Fetcher;
  /** Called on a 401 before the LsApiError is thrown; app-specific policy. */
  onUnauthorized?: () => void;
  errorMessage?: (response: Response, body: unknown) => string;
  /**
   * Legacy fetch clients called response.json() directly: a non-JSON body
   * rejected. Apps that relied on that set this to preserve the error contract.
   */
  strictJson?: boolean;
}

export interface RequestOptions {
  /** `undefined` uses the client baseURL; `null` clears it for this request. */
  baseURL?: string | null;
  headers?: Record<string, string>;
  params?: Record<string, string | number | boolean | null | undefined>;
  /** JSON-serialised, with Content-Type set unless the caller supplies one. */
  body?: unknown;
  /** Passed through verbatim; no Content-Type is added. */
  rawBody?: BodyInit;
  deviceId?: string | null;
  credentials?: RequestCredentials;
  cache?: RequestCache;
  signal?: AbortSignal;
}

export interface TokenStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}
