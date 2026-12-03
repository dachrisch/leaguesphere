/**
 * Characterization of the passcheck gameday reference (Phase 8, C3c).
 *
 * The games overview only needs the id and name of a gameday; pin that before
 * the shape is derived from the generated contract.
 */
import type { Gameday } from '../common/types';

const GAMEDAY: Gameday = { id: 1, name: 'Spieltag' };

describe('passcheck Gameday reference', () => {
  it('stays id + name', () => {
    expect(Object.keys(GAMEDAY).sort()).toEqual(['id', 'name']);
  });
});
