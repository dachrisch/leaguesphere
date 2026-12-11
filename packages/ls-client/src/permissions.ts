/**
 * The actions the signed-in user holds in one league (R1-6 → R6-1; R60, R61).
 *
 * Reads `GET /api/me/permissions/?league=<slug>` once per (user, league) and
 * keeps the answer. `refresh` revalidates with the response's ETag (a 304 keeps
 * the cached answer), `clear` drops everything: the league switcher calls it,
 * because the active league is part of what an answer means (R62).
 *
 * The answer is a hint for the UI and nothing more: guards that read it only
 * hide or disable (R60). The server decides every request on its own grants,
 * so a forged answer here still gets a 403 there. This module never sends a
 * permission to the server.
 *
 * `get` never revalidates on its own: a guard calls `refresh` when it wants a
 * fresh answer (R60's ETag invalidation) and `clear` on a switch, sign-in or
 * sign-out. A lookup without a league means the server's active league, so it
 * is only right until the next switch; `clear` is what keeps it right.
 *
 * An anonymous visitor gets 200 with no actions from the endpoint; that is
 * "no permissions", not an error. A failed request throws `LsApiError` and is
 * not cached, so the next `get` asks again; a 401 or 404 on a `refresh` also
 * drops the cached answer (the token or the league is gone).
 */
import { LsApiError } from './error';
import type { components } from './generated/api';
import type { Fetcher } from './types';

/** `MePermissionsSerializer`: league and platform actions plus per-team ones. */
export type MePermissions = components['schemas']['MePermissions'];
/** One action from the catalogue (`access/actions.py`). */
export type PermissionAction = MePermissions['actions'][number];

/** Who the answer belongs to: the user id, or `null` for a visitor. */
export type PermissionUser = number | string | null;

export interface PermissionsConfig {
  /** Prefix for the endpoint, e.g. an absolute origin; default same-origin. */
  baseURL?: string;
  /**
   * Already-formatted Authorization value (`Token abc`), for token apps: a
   * string, or a function read on every request, so a sign-out and sign-in
   * (followed by `clear()`) sends the new token without a new instance.
   */
  authorization?: string | (() => string | null | undefined);
  credentials?: RequestCredentials;
  fetcher?: Fetcher;
}

/** A permissions answer as a guard reads it: `MePermissions`, read-only. */
export interface PermissionsView {
  readonly league: string | null;
  readonly actions: readonly PermissionAction[];
  readonly teams: readonly {
    readonly id: number;
    readonly actions: readonly PermissionAction[];
  }[];
}

/** What a visitor (or a user with no grant) holds: nothing. */
export const NO_PERMISSIONS: PermissionsView = Object.freeze({
  league: null,
  actions: Object.freeze([]),
  teams: Object.freeze([]),
});

export const PERMISSIONS_PATH = '/api/me/permissions/';

interface Entry {
  value: MePermissions;
  etag: string | null;
}

/** `league` null or omitted: the request's active league, as the server sees it. */
function keyOf(user: PermissionUser, league?: string | null): string {
  // `1` and `"1"` are one user; `""` asks for the active league, like null
  return JSON.stringify([user === null ? null : String(user), league || null]);
}

/** Statuses that mean the cached answer no longer applies at all. */
const GONE = new Set([401, 404]);

function isPermissions(value: unknown): value is MePermissions {
  if (value === null || typeof value !== 'object') {
    return false;
  }
  const v = value as Partial<MePermissions>;
  return (
    (v.league === null || typeof v.league === 'string') &&
    Array.isArray(v.actions) &&
    Array.isArray(v.teams) &&
    v.teams.every((team) => Array.isArray(team?.actions))
  );
}

/**
 * True when the answer holds `action` in its league (or platform-wide), or,
 * with `teamId`, for that team. Cosmetic only (R60).
 */
export function can(
  permissions: PermissionsView,
  action: PermissionAction,
  teamId?: number
): boolean {
  if (permissions.actions.includes(action)) {
    return true;
  }
  if (teamId === undefined) {
    return false;
  }
  return permissions.teams.some(
    (team) => team.id === teamId && team.actions.includes(action)
  );
}

export function createPermissions(config: PermissionsConfig = {}) {
  const fetcher: Fetcher =
    config.fetcher ?? ((input, init) => fetch(input, init));
  const cache = new Map<string, Entry>();
  const pending = new Map<string, Promise<MePermissions>>();
  // Bumped by clear(): a response that started before it must not refill the cache.
  let generation = 0;

  async function load(
    league: string | null | undefined,
    key: string
  ): Promise<MePermissions> {
    const started = generation;
    const cached = cache.get(key);
    const headers: Record<string, string> = { Accept: 'application/json' };
    const authorization =
      typeof config.authorization === 'function'
        ? config.authorization()
        : config.authorization;
    if (authorization) {
      headers.Authorization = authorization;
    }
    if (cached?.etag) {
      headers['If-None-Match'] = cached.etag;
    }
    const init: RequestInit = { headers };
    if (config.credentials !== undefined) {
      init.credentials = config.credentials;
    }
    const query = league ? `?league=${encodeURIComponent(league)}` : '';
    const url = `${config.baseURL ?? ''}${PERMISSIONS_PATH}${query}`;

    let response: Response;
    try {
      response = await fetcher(url, init);
    } catch (error) {
      throw new LsApiError(
        0,
        error instanceof Error ? error.message : String(error)
      );
    }
    if (response.status === 304 && cached) {
      // a clear() since the request started voids the old answer: ask again
      return started === generation ? cached.value : requestKey(league, key);
    }
    if (!response.ok) {
      if (GONE.has(response.status) && started === generation) {
        cache.delete(key);
      }
      let body: unknown;
      try {
        body = await response.json();
      } catch {
        body = undefined;
      }
      throw new LsApiError(response.status, `HTTP ${response.status}`, body);
    }
    let value: unknown;
    try {
      value = await response.json();
    } catch {
      value = undefined;
    }
    if (!isPermissions(value)) {
      // a login page or a proxy error with status 200: not an answer
      throw new LsApiError(response.status, 'invalid permissions response', value);
    }
    if (started === generation) {
      cache.set(key, { value, etag: response.headers.get('ETag') });
    }
    return value;
  }

  function request(
    user: PermissionUser,
    league: string | null | undefined
  ): Promise<MePermissions> {
    return requestKey(league, keyOf(user, league));
  }

  function requestKey(
    league: string | null | undefined,
    key: string
  ): Promise<MePermissions> {
    const inFlight = pending.get(key);
    if (inFlight) {
      return inFlight;
    }
    const promise = load(league, key).finally(() => {
      if (pending.get(key) === promise) {
        pending.delete(key);
      }
    });
    pending.set(key, promise);
    return promise;
  }

  return {
    /** The cached answer for (user, league), fetched once. */
    get(user: PermissionUser, league?: string | null): Promise<MePermissions> {
      const cached = cache.get(keyOf(user, league));
      return cached ? Promise.resolve(cached.value) : request(user, league);
    },
    /** Revalidate with the ETag: a 304 keeps the answer, a 200 replaces it. */
    refresh(user: PermissionUser, league?: string | null): Promise<MePermissions> {
      return request(user, league);
    },
    /** The answer already cached, without a request; undefined when none. */
    peek(user: PermissionUser, league?: string | null): MePermissions | undefined {
      return cache.get(keyOf(user, league))?.value;
    },
    /** Drop every answer: on a league switch, a sign-in or a sign-out (R62). */
    clear(): void {
      generation += 1;
      cache.clear();
      pending.clear();
    },
  };
}

export type PermissionsCache = ReturnType<typeof createPermissions>;

/** The id of the `json_script` that `includes/league_boot.html` writes (R6-2). */
export const LEAGUE_BOOT_ID = 'ls-league-boot';

/** The SPA's tenant and user from its boot payload (R59): never from data rows. */
export interface LeagueBoot {
  league: string | null;
  user: number | null;
}

const NO_BOOT: LeagueBoot = Object.freeze({ league: null, user: null });

/**
 * Read the boot payload. A page without it, or with a broken one, has no
 * active league and no user (the server-side default while `AUTHZ_CONTEXT` is
 * off). Use the two values as the cache key of `createPermissions().get`.
 */
export function readLeagueBoot(doc: Document = document): LeagueBoot {
  const text = doc.getElementById(LEAGUE_BOOT_ID)?.textContent;
  if (!text) {
    return NO_BOOT;
  }
  try {
    const value = JSON.parse(text) as Partial<LeagueBoot> | null;
    return {
      league: typeof value?.league === 'string' ? value.league : null,
      user: typeof value?.user === 'number' ? value.user : null,
    };
  } catch {
    return NO_BOOT;
  }
}

/**
 * What a refused request offers to ask for (R4-7 → R6-6; R70): the 403 of a
 * kernel-decided endpoint carries `{detail, action, scope}` where the
 * object's `people` area is on. Never on a 404 (D34: no request for what the
 * user cannot see), never on a 401.
 */
export interface AccessRefusal {
  readonly action: string;
  /** `league:<id>`, `team:<id>` or `sys`. */
  readonly scope: string;
}

/** The server page that files the request (prefilled from the refusal). */
export const REQUEST_ACCESS_PATH = '/access/my/';

const SCOPE = /^(sys|league:\d+|team:\d+)$/;

interface StatusAndBody {
  status?: unknown;
  body?: unknown;
  response?: { status?: unknown; data?: unknown } | null;
}

/**
 * Status and body of an error as the SPAs carry it: an `LsApiError`, an
 * `ApiError`-like `{status, body}`, or an axios-like `{response: {status, data}}`.
 */
function statusAndBody(error: unknown): [unknown, unknown] {
  if (error instanceof LsApiError) {
    return [error.status, error.body];
  }
  if (error === null || typeof error !== 'object') {
    return [undefined, undefined];
  }
  const e = error as StatusAndBody;
  if (e.response && typeof e.response === 'object') {
    return [e.response.status, e.response.data];
  }
  return [e.status, e.body];
}

/** The refusal in a 403, or `null` for anything else (a 404 included). */
export function refusalOf(error: unknown): AccessRefusal | null {
  const [status, raw] = statusAndBody(error);
  if (status !== 403) {
    return null;
  }
  const body = raw as { action?: unknown; scope?: unknown } | null;
  if (
    !body ||
    typeof body.action !== 'string' ||
    typeof body.scope !== 'string' ||
    !SCOPE.test(body.scope)
  ) {
    return null;
  }
  return { action: body.action, scope: body.scope };
}

/** The "request access" page for a refusal, with the right and scope filled in. */
export function requestAccessUrl(refusal: AccessRefusal, baseURL = ''): string {
  const query = new URLSearchParams({
    action: refusal.action,
    scope: refusal.scope,
  });
  return `${baseURL}${REQUEST_ACCESS_PATH}?${query.toString()}`;
}
