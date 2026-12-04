/**
 * Characterization of the designer API shapes (Phase 8, C3a).
 *
 * The dashboard reads these field names straight from the serializers; pin
 * them before `Gameday` is derived from the generated contract.
 */
import type { Gameday, GamedayListEntry, GamedayMetadata } from '../api';

const METADATA: GamedayMetadata = {
  id: 1,
  name: 'Spieltag',
  date: '2026-05-01',
  start: '10:00',
  format: '5v5',
  author: 2,
  address: 'Sportplatz',
  season: 2026,
  league: 3,
  status: 'PUBLISHED',
};

const LIST_ENTRY: GamedayListEntry = { ...METADATA, has_designer_state: true };

const GAMEDAY: Gameday = {
  ...LIST_ENTRY,
  designer_data: { nodes: [], edges: [] },
};

describe('designer API shapes', () => {
  it('keeps the wire field names', () => {
    expect(Object.keys(METADATA).sort()).toEqual([
      'address',
      'author',
      'date',
      'format',
      'id',
      'league',
      'name',
      'season',
      'start',
      'status',
    ]);
    expect(LIST_ENTRY.has_designer_state).toBe(true);
    expect(GAMEDAY.designer_data?.nodes).toEqual([]);
  });
});
