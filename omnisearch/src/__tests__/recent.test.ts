import { describe, expect, it, vi } from 'vitest';

import {
  RECENT_KEY,
  RECENT_LIMIT,
  readRecent,
  rememberRecent,
  writeRecent,
} from '../recent';

function fakeStorage(options: { throwGet?: boolean; throwSet?: boolean } = {}) {
  const data = new Map<string, string>();
  return {
    data,
    getItem: vi.fn((key: string) => {
      if (options.throwGet) {
        throw new Error('blocked');
      }
      return data.has(key) ? data.get(key)! : null;
    }),
    setItem: vi.fn((key: string, value: string) => {
      if (options.throwSet) {
        throw new Error('quota');
      }
      data.set(key, value);
    }),
  } as unknown as Storage & { data: Map<string, string> };
}

describe('recent search storage', () => {
  it('reads nothing without a storage or when empty', () => {
    expect(readRecent(null)).toEqual([]);
    expect(readRecent(fakeStorage())).toEqual([]);
  });

  it('returns [] for malformed or non-array JSON', () => {
    const storage = fakeStorage();
    storage.data.set(RECENT_KEY, '{broken');
    expect(readRecent(storage)).toEqual([]);
    storage.data.set(RECENT_KEY, JSON.stringify({ url: '/x/' }));
    expect(readRecent(storage)).toEqual([]);
  });

  it('filters invalid entries and keeps only id, label and url', () => {
    const storage = fakeStorage();
    storage.data.set(
      RECENT_KEY,
      JSON.stringify([
        null,
        'not-an-object',
        { id: '', label: 'Leer', url: '/leer/' },
        { id: 1, label: 'Zahl', url: '/zahl/' },
        { id: 'page-1', label: 'Spieltage', url: '/gamedays/', extra: 'ignored' },
      ])
    );
    expect(readRecent(storage)).toEqual([
      { id: 'page-1', label: 'Spieltage', url: '/gamedays/' },
    ]);
  });

  it('caps at five entries and remembers new ones at the front', () => {
    const storage = fakeStorage();
    for (let index = 0; index < 7; index += 1) {
      rememberRecent(
        { id: `item-${index}`, label: `Seite ${index}`, url: `/page/${index}/` },
        storage
      );
    }
    const stored = readRecent(storage);
    expect(stored).toHaveLength(RECENT_LIMIT);
    expect(stored.map((item) => item.id)).toEqual([
      'item-6',
      'item-5',
      'item-4',
      'item-3',
      'item-2',
    ]);
    rememberRecent(
      { id: 'item-4', label: 'Seite 4 neu', url: '/page/4/' },
      storage
    );
    expect(readRecent(storage).map((item) => item.id)).toEqual([
      'item-4',
      'item-6',
      'item-5',
      'item-3',
      'item-2',
    ]);
    rememberRecent(
      { id: 'other-id', label: 'Seite 5 neu', url: '/page/5/' },
      storage
    );
    expect(readRecent(storage)[0].id).toBe('other-id');
    expect(readRecent(storage).some((item) => item.id === 'item-5')).toBe(false);
  });

  it('survives blocked or failing storage and uses localStorage by default', () => {
    expect(
      readRecent(fakeStorage({ throwGet: true }))
    ).toEqual([]);
    const storage = fakeStorage({ throwSet: true });
    expect(
      writeRecent([{ id: 'a', label: 'A', url: '/a/' }], storage)
    ).toBeUndefined();
    expect(rememberRecent({ id: 'a', label: 'A', url: '/a/' }, null)).toEqual([
      { id: 'a', label: 'A', url: '/a/' },
    ]);
    expect(
      rememberRecent({ id: 'b', label: 'B', url: '/b/' })
    ).toEqual([{ id: 'b', label: 'B', url: '/b/' }]);
    expect(readRecent()).toEqual([{ id: 'b', label: 'B', url: '/b/' }]);

    const getter = vi
      .spyOn(window, 'localStorage', 'get')
      .mockImplementation(() => {
        throw new Error('blocked');
      });
    expect(readRecent()).toEqual([]);
    expect(writeRecent([{ id: 'c', label: 'C', url: '/c/' }])).toBeUndefined();
    getter.mockRestore();
  });
});
