/**
 * Characterization of the liveticker v2 wire shapes (Phase 8, C3b).
 *
 * The v2 feed sends its own game/team envelope; only the gameday reference
 * matches a generated component. Pin the field names first.
 */
import type { Gameday } from '../types';

const GAMEDAY: Gameday = { id: 1, name: 'Spieltag', address: 'Sportplatz' };

describe('liveticker v2 Gameday reference', () => {
  it('keeps id, name and address', () => {
    expect(Object.keys(GAMEDAY).sort()).toEqual(['address', 'id', 'name']);
  });
});
