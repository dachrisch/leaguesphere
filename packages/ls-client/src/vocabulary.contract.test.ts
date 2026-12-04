/**
 * Characterization of the event vocabulary mapping (Phase 8, V2).
 *
 * `EXPECTED_EVENTS` is the contract the generated vocabulary must match.
 */
import { EXPECTED_EVENTS } from './vocabulary.contract';

describe('event vocabulary contract', () => {
  it('has one unique wire name per code', () => {
    const wires = Object.values(EXPECTED_EVENTS).map((event) => event.wire);

    expect(new Set(wires).size).toBe(wires.length);
  });

  it('keeps the six scoring wires the backend scores with', () => {
    expect(EXPECTED_EVENTS.touchdown.wire).toBe('Touchdown');
    expect(EXPECTED_EVENTS.pat1.wire).toBe('1-Extra-Punkt');
    expect(EXPECTED_EVENTS.pat2.wire).toBe('2-Extra-Punkte');
    expect(EXPECTED_EVENTS.overtime.wire).toBe('Overtime');
    expect(EXPECTED_EVENTS.safety1.wire).toBe('Safety (+1)');
    expect(EXPECTED_EVENTS.safety2.wire).toBe('Safety (+2)');
  });
});
