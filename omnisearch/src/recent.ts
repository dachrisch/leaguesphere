export interface RecentItem {
  id: string;
  label: string;
  url: string;
}

export const RECENT_KEY = 'leaguesphere.omnisearch.recent';
export const RECENT_LIMIT = 5;

function defaultStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function asRecent(value: unknown): RecentItem | null {
  if (typeof value !== 'object' || value === null) {
    return null;
  }
  const record = value as Record<string, unknown>;
  if (
    typeof record.id !== 'string' ||
    typeof record.label !== 'string' ||
    typeof record.url !== 'string'
  ) {
    return null;
  }
  if (!record.id || !record.label || !record.url) {
    return null;
  }
  return { id: record.id, label: record.label, url: record.url };
}

/** Last searched/visited pages, as ids + label + url only. */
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
      .slice(0, RECENT_LIMIT);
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
    storage.setItem(RECENT_KEY, JSON.stringify(items.slice(0, RECENT_LIMIT)));
  } catch {
    // Private mode / full quota: the widget still works, recents just reset.
  }
}

export function rememberRecent(
  item: RecentItem,
  storage: Storage | null = defaultStorage()
): RecentItem[] {
  const existing = readRecent(storage);
  const next = [
    item,
    ...existing.filter(
      (entry) => entry.url !== item.url && entry.id !== item.id
    ),
  ].slice(0, RECENT_LIMIT);
  writeRecent(next, storage);
  return next;
}
