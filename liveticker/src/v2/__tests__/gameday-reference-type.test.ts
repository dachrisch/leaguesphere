/**
 * Characterization of the liveticker v2 wire shapes (Phase 8, C3b).
 *
 * The v2 feed sends its own game/team envelope; only the gameday reference
 * matches a generated component. Pin the field names first.
 */
import type { Gameday } from '../types';

const GAMEDAY: Gameday = {
  id: 1,
  name: 'Spieltag',
  address: 'Sportplatz',
  notice: null,
};

describe('liveticker v2 Gameday reference', () => {
  it('keeps id, name, address and the public notice', () => {
    // The notice is the feed's own extension (F5.2), not part of the
    // generated GamedaySerializer subset.
    expect(Object.keys(GAMEDAY).sort()).toEqual([
      'address',
      'id',
      'name',
      'notice',
    ]);
  });
});
