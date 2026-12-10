import { LsApiError } from './error';
import {
  can,
  createPermissions,
  LEAGUE_BOOT_ID,
  NO_PERMISSIONS,
  PERMISSIONS_PATH,
  readLeagueBoot,
  type MePermissions,
} from './permissions';

const LA: MePermissions = {
  league: 'bundesliga',
  actions: ['gameday.edit', 'league.configure'],
  teams: [{ id: 7, name: 'Bears', actions: ['roster.edit'] }],
};
const OTHER: MePermissions = { league: 'oberliga', actions: [], teams: [] };
const VISITOR: MePermissions = { league: null, actions: [], teams: [] };

function reply(
  status: number,
  body?: unknown,
  etag: string | null = null
): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(etag ? { ETag: etag } : {}),
    json: async () => {
      if (body === undefined) {
        throw new SyntaxError('no body');
      }
      return body;
    },
  } as unknown as Response;
}

describe('can (cosmetic guard)', () => {
  it('holds league and platform actions', () => {
    expect(can(LA, 'gameday.edit')).toBe(true);
    expect(can(LA, 'roster.edit')).toBe(false);
  });

  it('holds team actions only for that team', () => {
    expect(can(LA, 'roster.edit', 7)).toBe(true);
    expect(can(LA, 'roster.edit', 8)).toBe(false);
    expect(can(LA, 'game.score', 7)).toBe(false);
    expect(can(LA, 'league.configure', 8)).toBe(true);
  });

  it('holds nothing for a visitor', () => {
    expect(can(NO_PERMISSIONS, 'gameday.edit')).toBe(false);
    expect(can(NO_PERMISSIONS, 'gameday.edit', 1)).toBe(false);
    expect(Object.isFrozen(NO_PERMISSIONS)).toBe(true);
  });
});

describe('createPermissions', () => {
  it('fetches once per user and league and caches the answer', async () => {
    const fetcher = vi.fn(async () => reply(200, LA, '"a"'));
    const perms = createPermissions({ fetcher });

    expect(perms.peek(1, 'bundesliga')).toBeUndefined();
    await expect(perms.get(1, 'bundesliga')).resolves.toEqual(LA);
    await expect(perms.get(1, 'bundesliga')).resolves.toEqual(LA);
    expect(perms.peek(1, 'bundesliga')).toEqual(LA);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith(
      `${PERMISSIONS_PATH}?league=bundesliga`,
      { headers: { Accept: 'application/json' } }
    );
  });

  it('keys the cache by user and by league', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(200, LA))
      .mockResolvedValueOnce(reply(200, OTHER))
      .mockResolvedValueOnce(reply(200, VISITOR))
      .mockResolvedValueOnce(reply(200, VISITOR));
    const perms = createPermissions({ fetcher });

    await expect(perms.get(1, 'bundesliga')).resolves.toEqual(LA);
    await expect(perms.get(1, 'oberliga')).resolves.toEqual(OTHER);
    await expect(perms.get(2, 'bundesliga')).resolves.toEqual(VISITOR);
    await expect(perms.get(1)).resolves.toEqual(VISITOR);
    expect(fetcher).toHaveBeenCalledTimes(4);
    // no league: the server's active league, no query parameter
    expect(fetcher.mock.calls[3][0]).toBe(PERMISSIONS_PATH);
    expect(perms.peek(1, null)).toEqual(VISITOR);
  });

  it('reads an anonymous 200 as no permissions, not an error', async () => {
    const perms = createPermissions({
      fetcher: async () => reply(200, VISITOR),
    });
    const answer = await perms.get(null, 'bundesliga');
    expect(answer).toEqual(VISITOR);
    expect(can(answer, 'gameday.edit')).toBe(false);
  });

  it('sends the configured auth, credentials and base URL, and escapes the slug', async () => {
    const fetcher = vi.fn(async () => reply(200, LA));
    const perms = createPermissions({
      fetcher,
      baseURL: 'https://ls.example',
      authorization: 'Token abc',
      credentials: 'include',
    });
    await perms.get(1, 'a b&c');
    expect(fetcher).toHaveBeenCalledWith(
      `https://ls.example${PERMISSIONS_PATH}?league=a%20b%26c`,
      {
        headers: { Accept: 'application/json', Authorization: 'Token abc' },
        credentials: 'include',
      }
    );
  });

  it('never sends a permission claim: the server decides (R60)', async () => {
    const fetcher = vi.fn(async () => reply(200, LA));
    const perms = createPermissions({ fetcher });
    await perms.get(1, 'bundesliga');
    const [, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.method).toBeUndefined();
    expect(init.body).toBeUndefined();
    expect(Object.keys(init.headers as object)).toEqual(['Accept']);
  });

  it('revalidates with the ETag: a 304 keeps, a 200 replaces', async () => {
    const changed: MePermissions = { ...LA, actions: ['gameday.edit'] };
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(200, LA, '"a"'))
      .mockResolvedValueOnce(reply(304, undefined, '"a"'))
      .mockResolvedValueOnce(reply(200, changed, '"b"'))
      .mockResolvedValueOnce(reply(304, undefined, '"b"'));
    const perms = createPermissions({ fetcher });

    await perms.get(1, 'bundesliga');
    await expect(perms.refresh(1, 'bundesliga')).resolves.toEqual(LA);
    expect(fetcher.mock.calls[1][1].headers['If-None-Match']).toBe('"a"');
    await expect(perms.refresh(1, 'bundesliga')).resolves.toEqual(changed);
    await expect(perms.refresh(1, 'bundesliga')).resolves.toEqual(changed);
    expect(fetcher.mock.calls[3][1].headers['If-None-Match']).toBe('"b"');
  });

  it('sends no If-None-Match when the cached answer had no ETag', async () => {
    const fetcher = vi.fn(async () => reply(200, LA));
    const perms = createPermissions({ fetcher });
    await perms.get(1, 'bundesliga');
    await perms.refresh(1, 'bundesliga');
    expect(fetcher.mock.calls[1]).toEqual([
      `${PERMISSIONS_PATH}?league=bundesliga`,
      { headers: { Accept: 'application/json' } },
    ]);
  });

  it('treats a 304 without a cached answer as an error', async () => {
    const perms = createPermissions({ fetcher: async () => reply(304) });
    await expect(perms.refresh(1, 'bundesliga')).rejects.toMatchObject({
      status: 304,
    });
  });

  it('shares one request between concurrent callers', async () => {
    let resolve!: (r: Response) => void;
    const fetcher = vi.fn(
      () => new Promise<Response>((r) => (resolve = r))
    );
    const perms = createPermissions({ fetcher });
    const first = perms.get(1, 'bundesliga');
    const second = perms.refresh(1, 'bundesliga');
    resolve(reply(200, LA));
    await expect(first).resolves.toEqual(LA);
    await expect(second).resolves.toEqual(LA);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('clear() drops every answer, so a switch fetches again', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(200, LA, '"a"'))
      .mockResolvedValueOnce(reply(200, OTHER, '"b"'));
    const perms = createPermissions({ fetcher });
    await perms.get(1);
    perms.clear();
    expect(perms.peek(1)).toBeUndefined();
    await expect(perms.get(1)).resolves.toEqual(OTHER);
    // the old ETag is gone too
    expect(fetcher.mock.calls[1][1].headers['If-None-Match']).toBeUndefined();
  });

  it('a response that started before clear() does not refill the cache', async () => {
    let resolveOld!: (r: Response) => void;
    const fetcher = vi
      .fn()
      .mockImplementationOnce(
        () => new Promise<Response>((r) => (resolveOld = r))
      )
      .mockResolvedValueOnce(reply(200, OTHER));
    const perms = createPermissions({ fetcher });
    const old = perms.get(1);
    perms.clear();
    const fresh = perms.get(1);
    resolveOld(reply(200, LA));
    await expect(old).resolves.toEqual(LA);
    await expect(fresh).resolves.toEqual(OTHER);
    expect(perms.peek(1)).toEqual(OTHER);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it('throws LsApiError on an error status and does not cache it', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(404, { detail: 'unknown league' }))
      .mockResolvedValueOnce(reply(401))
      .mockResolvedValueOnce(reply(200, LA));
    const perms = createPermissions({ fetcher });

    const notFound = await perms.get(1, 'nope').catch((e: unknown) => e);
    expect(notFound).toBeInstanceOf(LsApiError);
    expect(notFound).toMatchObject({ status: 404, detail: 'unknown league' });
    await expect(perms.get(1, 'nope')).rejects.toMatchObject({
      status: 401,
      body: null,
    });
    await expect(perms.get(1, 'nope')).resolves.toEqual(LA);
  });

  it('wraps a network failure as LsApiError status 0', async () => {
    const perms = createPermissions({
      fetcher: vi
        .fn()
        .mockRejectedValueOnce(new Error('offline'))
        .mockRejectedValueOnce('down'),
    });
    await expect(perms.get(1)).rejects.toMatchObject({
      status: 0,
      message: 'offline',
    });
    await expect(perms.get(1)).rejects.toMatchObject({
      status: 0,
      message: 'down',
    });
  });

  it('uses the global fetch by default', async () => {
    const original = globalThis.fetch;
    const spy = vi.fn(async () => reply(200, LA));
    globalThis.fetch = spy as unknown as typeof fetch;
    try {
      await expect(createPermissions().get(1)).resolves.toEqual(LA);
      expect(spy).toHaveBeenCalledWith(PERMISSIONS_PATH, {
        headers: { Accept: 'application/json' },
      });
    } finally {
      globalThis.fetch = original;
    }
  });
  it('keys 1 and "1" as one user, and "" as the active league', async () => {
    const fetcher = vi.fn(async () => reply(200, LA));
    const perms = createPermissions({ fetcher });
    await perms.get(1, '');
    expect(perms.peek('1', null)).toEqual(LA);
    expect(perms.peek(1)).toEqual(LA);
    expect(fetcher).toHaveBeenCalledWith(PERMISSIONS_PATH, {
      headers: { Accept: 'application/json' },
    });
  });

  it('drops the cached answer when a refresh gets 401 or 404, keeps it on 500', async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(200, LA, '"a"'))
      .mockResolvedValueOnce(reply(500))
      .mockResolvedValueOnce(reply(401))
      .mockResolvedValueOnce(reply(200, OTHER, '"b"'))
      .mockResolvedValueOnce(reply(404, { detail: 'unknown league' }));
    const perms = createPermissions({ fetcher });
    await perms.get(1, 'bundesliga');
    await expect(perms.refresh(1, 'bundesliga')).rejects.toMatchObject({ status: 500 });
    expect(perms.peek(1, 'bundesliga')).toEqual(LA);
    await expect(perms.refresh(1, 'bundesliga')).rejects.toMatchObject({ status: 401 });
    expect(perms.peek(1, 'bundesliga')).toBeUndefined();
    await perms.get(1, 'bundesliga');
    await expect(perms.refresh(1, 'bundesliga')).rejects.toMatchObject({ status: 404 });
    expect(perms.peek(1, 'bundesliga')).toBeUndefined();
  });

  it('a 401 that started before clear() does not drop the newer answer', async () => {
    let resolveOld!: (r: Response) => void;
    const fetcher = vi
      .fn()
      .mockImplementationOnce(
        () => new Promise<Response>((r) => (resolveOld = r))
      )
      .mockResolvedValueOnce(reply(200, OTHER));
    const perms = createPermissions({ fetcher });
    const old = perms.get(1);
    perms.clear();
    await perms.get(1);
    resolveOld(reply(401));
    await expect(old).rejects.toMatchObject({ status: 401 });
    expect(perms.peek(1)).toEqual(OTHER);
  });

  it.each([
    ['a body that is not JSON', undefined],
    ['null', null],
    ['a string', 'login page'],
    ['no actions', { league: null, teams: [] }],
    ['no teams', { league: null, actions: [] }],
    ['a team without actions', { league: null, actions: [], teams: [{ id: 1 }] }],
    ['a null team', { league: null, actions: [], teams: [null] }],
    ['no league', { actions: [], teams: [] }],
    ['a league that is no slug', { league: 3, actions: [], teams: [] }],
  ])('rejects a 200 with %s as LsApiError and caches nothing', async (_, body) => {
    const perms = createPermissions({ fetcher: async () => reply(200, body) });
    const error = await perms.get(1).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(LsApiError);
    expect(error).toMatchObject({ status: 200, message: 'invalid permissions response' });
    expect(perms.peek(1)).toBeUndefined();
  });
});

describe('createPermissions: credentials and clear()', () => {
  it('reads an authorization getter on every request, so clear() after a sign-in sends the new token', async () => {
    let token: string | null = 'Token old';
    const fetcher = vi.fn(async () => reply(200, LA));
    const perms = createPermissions({ fetcher, authorization: () => token });

    await perms.get(1);
    token = 'Token new';
    perms.clear();
    await perms.get(2);
    token = null; // signed out: no header at all
    perms.clear();
    await perms.get(null);

    const sent = fetcher.mock.calls.map(
      (call) => (call as unknown as [string, RequestInit])[1].headers
    );
    expect(sent).toEqual([
      { Accept: 'application/json', Authorization: 'Token old' },
      { Accept: 'application/json', Authorization: 'Token new' },
      { Accept: 'application/json' },
    ]);
  });

  it('a 304 that answers a request from before clear() asks again', async () => {
    let resolveOld!: (r: Response) => void;
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(reply(200, LA, '"a"'))
      .mockImplementationOnce(
        () => new Promise<Response>((r) => (resolveOld = r))
      )
      .mockResolvedValueOnce(reply(200, OTHER, '"b"'));
    const perms = createPermissions({ fetcher });
    await perms.get(1);
    const revalidating = perms.refresh(1);
    perms.clear();
    resolveOld(reply(304, undefined, '"a"'));
    // not the pre-clear answer: a fresh request without the old ETag
    await expect(revalidating).resolves.toEqual(OTHER);
    expect(fetcher).toHaveBeenCalledTimes(3);
    expect(fetcher.mock.calls[2][1].headers['If-None-Match']).toBeUndefined();
    expect(perms.peek(1)).toEqual(OTHER);
  });

  it('NO_PERMISSIONS is frozen all the way down', () => {
    expect(Object.isFrozen(NO_PERMISSIONS.actions)).toBe(true);
    expect(Object.isFrozen(NO_PERMISSIONS.teams)).toBe(true);
  });
});

describe('readLeagueBoot', () => {
  function page(payload?: string): Document {
    const doc = document.implementation.createHTMLDocument('boot');
    if (payload !== undefined) {
      const script = doc.createElement('script');
      script.id = LEAGUE_BOOT_ID;
      script.type = 'application/json';
      script.textContent = payload;
      doc.body.appendChild(script);
    }
    return doc;
  }

  it('reads the league and the user', () => {
    expect(readLeagueBoot(page('{"league": "b", "user": 4}'))).toEqual({
      league: 'b',
      user: 4,
    });
  });

  it.each([
    ['no payload', undefined],
    ['an empty payload', ''],
    ['broken JSON', '{'],
    ['null', 'null'],
    ['wrong types', '{"league": 3, "user": "4"}'],
    ['the payload while AUTHZ_CONTEXT is off', '{"league": null, "user": null}'],
  ])('gives no league and no user for %s', (_, payload) => {
    expect(readLeagueBoot(page(payload))).toEqual({ league: null, user: null });
  });

  it('reads the current document by default', () => {
    const script = document.createElement('script');
    script.id = LEAGUE_BOOT_ID;
    script.type = 'application/json';
    script.textContent = '{"league": "a", "user": 1}';
    document.body.appendChild(script);
    try {
      expect(readLeagueBoot()).toEqual({ league: 'a', user: 1 });
    } finally {
      script.remove();
    }
  });
});
