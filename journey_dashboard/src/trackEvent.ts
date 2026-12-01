/**
 * Journey-event helper (Phase 5, issue #2541): one shared implementation in
 * `ls-client`, with the Phase 4-era token body kept verbatim in
 * `trackEvent.legacy.ts`. Flip `USE_SHARED_TRACK_EVENT` to false to restore it.
 */
import { createTrackEvent, selectTrackEvent } from 'ls-client';

import { trackEvent as legacyTrackEvent } from './trackEvent.legacy';

export const USE_SHARED_TRACK_EVENT = true;

export const trackEvent = selectTrackEvent(
  USE_SHARED_TRACK_EVENT,
  createTrackEvent({ auth: 'token' }),
  legacyTrackEvent
);
