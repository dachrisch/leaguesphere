import type { Language } from 'ls-i18n';

export interface RecentItem {
  id: string;
  label: string;
  url: string;
  /** Page language at the visit: the label only fits pages in that language. */
  lang: Language;
}

export const RECENT_KEY = 'leaguesphere.omnisearch.recent';
/** Entries shown. */
export const RECENT_LIMIT = 5;
/** Entries kept: the shown ones plus the current page, for both languages. */
export const STORED_LIMIT = 2 * (RECENT_LIMIT + 1);
const LABEL_LIMIT = 60;

// Areas without pages to come back to. `/journeys/` is an API except for its
// dashboard.
const EXCLUDED_AREA =
  /^\/(?:__debug__|accounts|admin|api|dal|health|i18n|league-admin|media|static|journeys(?!\/dashboard\/))(?:\/|$)/i;
// Pages about one person: their name is the link text, and this list stays in
// the browser. Lists of people are fine.
const PERSON_PAGE =
  /^\/(?:roster\/player|officials\/(?:profile|external|gameofficial)|teammanager\/(?:playerdetail|(?:create|edit|delete)user)|dbaccess\/requests\/\d+)(?:\/|$)/i;
// Sign-in, files and one-off forms, wherever they sit in the path. `join`,
// `invite` and `apply/<token>` also carry secrets.
const EXCLUDED_SEGMENT = new RegExp(
  `/(?:${[
    'login|logout|signup|register|password[^/]*',
    'download|export|csv|import|uploadplayers',
    'add|cancel|claim|delete[^/]*|remove|unassign|reassign',
    'ban|leave|leave-rename|transfer(?!/list/)|reactivate|carryover',
    'decide|lift|override|reveal|revoke',
    'join|invite|apply/[^/]+',
  ].join('|')})(?:/|$)`,
  'i'
);
const FILE_NAME = /\.[a-z0-9]{1,11}$/i;
const EXCLUDED_PARAMS = ['download', 'export', 'format', 'token'];
const EXCLUDED_LINK =
  '[target="_blank" i], [download], [data-no-recent] *, [data-no-recent], [data-language-switcher] *, [data-account-menu] *';

function defaultStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function parseUrl(url: string): URL {
  return new URL(url, window.location.origin);
}

/** True for an internal URL that is a page worth coming back to. */
export function isRecentUrl(url: string): boolean {
  // A second slash or backslash would name another host.
  if (!/^\/(?![/\\])/.test(url)) {
    return false;
  }
  const { pathname, searchParams } = parseUrl(url);
  return !(
    EXCLUDED_AREA.test(pathname) ||
    PERSON_PAGE.test(pathname) ||
    EXCLUDED_SEGMENT.test(pathname) ||
    FILE_NAME.test(pathname) ||
    EXCLUDED_PARAMS.some((name) => searchParams.has(name))
  );
}

/** True for every logout route (site, officials' self-service). */
export function isLogoutUrl(url: string): boolean {
  return /\/logout\/?$/.test(parseUrl(url).pathname);
}

/** True for a link whose click is a page visit (not a switch or an action). */
export function isRecentLink(anchor: HTMLAnchorElement): boolean {
  return !anchor.matches(EXCLUDED_LINK);
}

function asRecent(value: unknown): RecentItem | null {
  if (typeof value !== 'object' || value === null) {
    return null;
  }
  const { id, label, url, lang } = value as Record<string, unknown>;
  if (
    typeof id !== 'string' ||
    typeof label !== 'string' ||
    typeof url !== 'string' ||
    (lang !== 'de' && lang !== 'en')
  ) {
    return null;
  }
  const text = label.replace(/\s+/g, ' ').trim();
  if (!id || !text || text.length > LABEL_LIMIT || !isRecentUrl(url)) {
    return null;
  }
  return { id, label: text, url, lang };
}

/** Remembered pages of all languages, newest first. */
export function readRecent(
  storage: Storage | null = defaultStorage()
): RecentItem[] {
  if (!storage) {
    return [];
  }
  try {
    const raw = storage.getItem(RECENT_KEY);
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed
      .map(asRecent)
      .filter((item): item is RecentItem => item !== null)
      .slice(0, STORED_LIMIT);
  } catch {
    return [];
  }
}

export function writeRecent(
  items: RecentItem[],
  storage: Storage | null = defaultStorage()
): void {
  if (!storage) {
    return;
  }
  try {
    storage.setItem(RECENT_KEY, JSON.stringify(items));
  } catch {
    // Private mode / full quota: the widget still works, recents just reset.
  }
}

/** Forget all pages, e.g. on logout. */
export function clearRecent(
  storage: Storage | null = defaultStorage()
): RecentItem[] {
  writeRecent([], storage);
  return [];
}

/**
 * Read the list and drop from the browser what the rules no longer allow, so
 * old entries (with names of people) do not linger unseen in the storage.
 */
export function cleanRecent(
  storage: Storage | null = defaultStorage()
): RecentItem[] {
  const items = readRecent(storage);
  try {
    const raw = storage?.getItem(RECENT_KEY);
    if (raw && raw !== JSON.stringify(items)) {
      writeRecent(items, storage);
    }
  } catch {
    // Blocked storage: nothing to clean.
  }
  return items;
}

/** Put a page in front; anything that is not a page changes nothing. */
export function rememberRecent(
  candidate: RecentItem,
  storage: Storage | null = defaultStorage()
): RecentItem[] {
  const existing = readRecent(storage);
  const item = asRecent(candidate);
  if (!item) {
    return existing;
  }
  const next = [
    item,
    ...existing.filter(
      (entry) =>
        entry.lang !== item.lang ||
        (entry.url !== item.url && entry.id !== item.id)
    ),
  ].slice(0, STORED_LIMIT);
  writeRecent(next, storage);
  return next;
}

/** The entries to offer on the page at `currentUrl` in language `lang`. */
export function visibleRecent(
  items: RecentItem[],
  lang: Language,
  currentUrl: string
): RecentItem[] {
  const pageOf = (url: string): string => {
    const { pathname, search } = parseUrl(url);
    return pathname.replace(/\/$/, '') + search;
  };
  const current = pageOf(currentUrl);
  return items
    .filter((item) => item.lang === lang && pageOf(item.url) !== current)
    .slice(0, RECENT_LIMIT);
}
