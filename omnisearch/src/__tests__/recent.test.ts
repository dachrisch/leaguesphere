import { describe, expect, it, vi } from 'vitest';

import {
  RECENT_KEY,
  RECENT_LIMIT,
  STORED_LIMIT,
  cleanRecent,
  clearRecent,
  isLogoutUrl,
  isRecentLink,
  isRecentUrl,
  readRecent,
  rememberRecent,
  visibleRecent,
  writeRecent,
} from '../recent';
import type { RecentItem } from '../recent';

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

function entry(overrides: Partial<RecentItem> = {}): RecentItem {
  return { id: 'a', label: 'A', url: '/a/', lang: 'de', ...overrides };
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

  it('drops invalid and pre-language entries and keeps only the known fields', () => {
    const storage = fakeStorage();
    storage.data.set(
      RECENT_KEY,
      JSON.stringify([
        null,
        'not-an-object',
        entry({ id: '' }),
        { ...entry(), id: 1 },
        { ...entry(), label: 1 },
        { ...entry(), url: 1 },
        { id: 'old', label: 'Overview', url: '/gamedays/' },
        { ...entry(), lang: 'fr' },
        entry({ label: ' \n ' }),
        entry({ label: 'x'.repeat(61) }),
        entry({ label: 'Deutsch', url: '/i18n/setlang/?language=de' }),
        entry({ label: 'Sign in', url: '/login/', lang: 'en' }),
        {
          ...entry({ id: 'page-1', label: ' Alle\n   Spieltage ', url: '/gamedays/' }),
          extra: 'ignored',
        },
      ])
    );
    expect(readRecent(storage)).toEqual([
      { id: 'page-1', label: 'Alle Spieltage', url: '/gamedays/', lang: 'de' },
    ]);
  });

  it('keeps a bounded list and moves a repeated page to the front', () => {
    const storage = fakeStorage();
    for (let index = 0; index < STORED_LIMIT + 2; index += 1) {
      rememberRecent(
        entry({ id: `item-${index}`, url: `/page/${index}/` }),
        storage
      );
    }
    const ids = () => readRecent(storage).map((item) => item.id);
    expect(ids()).toHaveLength(STORED_LIMIT);
    expect(ids()[0]).toBe(`item-${STORED_LIMIT + 1}`);

    rememberRecent(entry({ id: 'other-id', url: '/page/5/' }), storage);
    expect(ids()[0]).toBe('other-id');
    expect(ids()).not.toContain('item-5');

    rememberRecent(entry({ id: 'item-6', url: '/moved/' }), storage);
    expect(ids().filter((id) => id === 'item-6')).toHaveLength(1);

    rememberRecent(
      entry({ id: 'other-id', url: '/page/5/', lang: 'en' }),
      storage
    );
    expect(ids().filter((id) => id === 'other-id')).toHaveLength(2);
  });

  it('refuses to remember what is not a page', () => {
    const storage = fakeStorage();
    rememberRecent(entry(), storage);
    expect(rememberRecent(entry({ url: '/logout/' }), storage)).toEqual([
      entry(),
    ]);
    expect(readRecent(storage)).toEqual([entry()]);
  });

  it('rewrites the stored list once, without what is no longer allowed', () => {
    const storage = fakeStorage();
    expect(cleanRecent(storage)).toEqual([]);
    expect(storage.setItem).not.toHaveBeenCalled();

    storage.data.set(
      RECENT_KEY,
      JSON.stringify([
        entry({ label: 'Erika Muster', url: '/roster/player/7/' }),
        entry(),
      ])
    );
    expect(cleanRecent(storage)).toEqual([entry()]);
    expect(storage.data.get(RECENT_KEY)).toBe(JSON.stringify([entry()]));
    expect(cleanRecent(storage)).toEqual([entry()]);
    expect(storage.setItem).toHaveBeenCalledTimes(1);

    storage.data.set(RECENT_KEY, '{Erika broken');
    expect(cleanRecent(storage)).toEqual([]);
    expect(storage.data.get(RECENT_KEY)).toBe('[]');

    expect(cleanRecent(null)).toEqual([]);
    expect(cleanRecent(fakeStorage({ throwGet: true }))).toEqual([]);
  });

  it('forgets everything on request', () => {
    const storage = fakeStorage();
    rememberRecent(entry(), storage);
    expect(clearRecent(storage)).toEqual([]);
    expect(storage.data.get(RECENT_KEY)).toBe('[]');
  });

  it('survives blocked or failing storage and uses localStorage by default', () => {
    expect(readRecent(fakeStorage({ throwGet: true }))).toEqual([]);
    const storage = fakeStorage({ throwSet: true });
    expect(writeRecent([entry()], storage)).toBeUndefined();
    expect(rememberRecent(entry(), null)).toEqual([entry()]);
    const second = entry({ id: 'b', label: 'B', url: '/b/' });
    expect(rememberRecent(second)).toEqual([second]);
    expect(readRecent()).toEqual([second]);

    const getter = vi
      .spyOn(window, 'localStorage', 'get')
      .mockImplementation(() => {
        throw new Error('blocked');
      });
    expect(readRecent()).toEqual([]);
    expect(writeRecent([entry()])).toBeUndefined();
    getter.mockRestore();
  });
});

describe('visibleRecent', () => {
  it('shows at most five entries of the page language', () => {
    const items = Array.from({ length: 8 }, (_, index) =>
      entry({
        id: `item-${index}`,
        url: `/page/${index}/`,
        lang: index === 0 ? 'en' : 'de',
      })
    );
    const shown = visibleRecent(items, 'de', '/elsewhere/');
    expect(shown).toHaveLength(RECENT_LIMIT);
    expect(shown[0].id).toBe('item-1');
    expect(visibleRecent(items, 'en', '/elsewhere/')).toEqual([items[0]]);
  });

  it('hides the page that is shown now, whatever its anchor', () => {
    const items = [
      entry({ id: 'same', url: '/gamedays/?league=west#top' }),
      entry({ id: 'other-query', url: '/gamedays/' }),
    ];
    expect(
      visibleRecent(items, 'de', '/gamedays/?league=west').map((i) => i.id)
    ).toEqual(['other-query']);
    // A trailing slash is the same page, another query is not.
    expect(
      visibleRecent(items, 'de', '/gamedays?league=west').map((i) => i.id)
    ).toEqual(['other-query']);
    expect(visibleRecent(items, 'de', '/gamedays').map((i) => i.id)).toEqual([
      'same',
    ]);
  });
});

describe('isRecentUrl', () => {
  it.each([
    '/gamedays/',
    '/gamedays/gamedays/2026/DFFL%202/statistics',
    '/gamedays/gameday/new/',
    '/officials/gameday/sign-up/',
    '/journeys/dashboard/',
    '/teammanager/team/7',
    '/help/login-hilfe/',
    '/apitest/',
    '/roster/team/3/list/',
    '/roster/transfer/list/',
    '/roster/transfer/list/status/pending/',
    '/roster/player-change-request/list/',
    '/teammanager/team-leave/',
    '/teammanager/team-leave/4/',
    '/officials/team/all/list/',
    '/access/people/',
    '/dbaccess/requests/',
  ])('accepts the page %s', (url) => {
    expect(isRecentUrl(url)).toBe(true);
  });

  it.each([
    '',
    'gamedays/',
    'https://example.test/',
    '//example.test/x',
    '/\\example.test/x',
    'javascript:alert(1)',
    '/i18n/setlang/?language=de&next=/gamedays/',
    '/login/?next=/home/',
    '/accounts/login',
    '/logout/',
    '/officials/login/link-account/',
    '/signup/',
    '/password_reset/',
    '/api/nav/search/',
    '/journeys/events/',
    '/admin/',
    '/league-admin/',
    '/static/a/b',
    '/media/logo',
    '/llms.txt',
    '/liveticker/calendar/team/3.ics',
    '/matchreport/download/2026/',
    '/officials/BYVBB/list/csv/',
    '/gamedays/?format=csv',
    '/gamedays/?export',
    '/access/join/',
    '/gamedays/gameday/apply/s3cret/',
    '/officials/gameday/sign-up/4/cancel/',
    '/teammanager/deleteteam/3',
    // One person
    '/roster/player/7/',
    '/roster/player/7/season/2026/',
    '/roster/player/7/history/',
    '/officials/profile/7/gamelist/2026/',
    '/officials/profile/7/license/',
    '/officials/external/7/edit/',
    '/officials/gameofficial/7/claim/',
    '/teammanager/playerdetail/7',
    '/teammanager/edituser/7',
    '/teammanager/createuser/7',
    '/dbaccess/requests/7/',
    // One-off forms
    '/teammanager/team/7/leave-rename/',
    '/teammanager/uploadplayers/7',
    '/roster/ban/7/override/',
    '/roster/ban/7/lift/',
    '/roster/player-change-request/7/decide/',
    '/roster/team/7/season/2/carryover/',
    '/roster/team/7/season/2/import/',
    '/club/dragons/referees/reassign/',
    '/x/transfer/',
    '/access/invite/',
  ])('rejects %s', (url) => {
    expect(isRecentUrl(url)).toBe(false);
  });
});

describe('isLogoutUrl', () => {
  it('knows every logout route', () => {
    expect(isLogoutUrl('/logout/')).toBe(true);
    expect(isLogoutUrl('/officials/gameday/sign-up/logout/?x=1')).toBe(true);
    expect(isLogoutUrl('/logout/help/')).toBe(false);
    expect(isLogoutUrl('/gamedays/?next=/logout/')).toBe(false);
  });
});

describe('isRecentLink', () => {
  function link(html: string): HTMLAnchorElement {
    document.body.innerHTML = html;
    return document.querySelector('a')!;
  }

  it.each([
    '<a href="/gamedays/">x</a>',
    '<a href="/gamedays/" target="_self">x</a>',
  ])('accepts %s', (html) => {
    expect(isRecentLink(link(html))).toBe(true);
  });

  it.each([
    '<a href="/gamedays/" target="_blank">x</a>',
    '<a href="/gamedays/" download>x</a>',
    '<a href="/gamedays/" data-no-recent>x</a>',
    '<div data-no-recent><a href="/gamedays/">x</a></div>',
    '<div data-language-switcher><a href="/gamedays/">x</a></div>',
    '<div data-account-menu><a href="/access/my/">x</a></div>',
  ])('rejects %s', (html) => {
    expect(isRecentLink(link(html))).toBe(false);
  });
});
