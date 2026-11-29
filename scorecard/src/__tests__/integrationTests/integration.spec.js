import { afterEach, beforeEach, vi } from 'vitest';
import { testStore } from '../Utils';
import { getGamedays } from '../../actions/gamedays';

describe('getGames action', () => {
  let fetchMock;

  beforeEach(() => {
    vi.clearAllMocks();
    fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      statusText: 'OK',
      headers: new Headers(),
      json: async () => ({
        date: '2020-07-12',
        name: 'Test Gameday',
      }),
    }));
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  test('Store is updated correctly', async () => {
    const expectedData = {
      date: '2020-07-12',
      name: 'Test Gameday',
    };

    const store = testStore();
    await store.dispatch(getGamedays());

    // Same observable request as the legacy axios client: URL plus header set.
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/gameday/list',
      expect.objectContaining({
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
        }),
      })
    );

    const newState = store.getState();
    expect(newState.gamedaysReducer.gamedays).toEqual(expectedData);
  });
});
