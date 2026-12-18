/**
 * The generated vocabulary matches the backend's stored wire names (Phase 8,
 * V2). A mismatch here is a data bug: `TeamLog.event` is persisted.
 */
import { EVENTS, EVENT_CODES, eventLabelKey, labelOf, wireOf } from './vocabulary';
import { EXPECTED_EVENTS } from './vocabulary.contract';

describe('generated event vocabulary', () => {
  it('matches the pinned contract exactly', () => {
    expect(EVENTS).toEqual(EXPECTED_EVENTS);
  });

  it('lists every code once, in definition order', () => {
    expect([...EVENT_CODES]).toEqual(Object.keys(EXPECTED_EVENTS));
  });

  it('exposes the wire name and label by code', () => {
    expect(wireOf('touchdown')).toBe('Touchdown');
    expect(wireOf('period_half')).toBe('2. Halbzeit gestartet');
    expect(labelOf('turnover')).toBe('Turnover');
  });

  it('derives the stable label key from the code', () => {
    expect(eventLabelKey('touchdown')).toBe('event.touchdown');
    expect(eventLabelKey('field_position')).toBe('event.field_position');
  });
});
