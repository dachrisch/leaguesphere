// @vitest-environment node
import { describe, expect, it } from 'vitest';

import vocabulary from '../../../gameevents/sport/flag_football_5v5.json';

import { EVENT_CODES } from './eventKeys';

describe('EVENT_CODES', () => {
  it('contains every event code from the sport vocabulary in order', () => {
    expect(EVENT_CODES).toEqual(vocabulary.events.map((event) => event.code));
  });

  it('has no duplicate codes', () => {
    expect(new Set(EVENT_CODES).size).toBe(EVENT_CODES.length);
  });
});
