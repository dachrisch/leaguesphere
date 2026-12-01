/**
 * Shared journey-event helper (Phase 5, #2541: Phase 4 P10 dedup).
 *
 * Three apps posted the same body with Django session auth + CSRF; the journey
 * dashboard posted it with a Knox token. Both variants are reproduced here
 * byte-for-byte so the app-side wrapper can switch without observable change.
 * No legacy code is deleted in Phase 5.
 */

import { readToken as readStoredToken } from './auth';

export type TrackEventAuth = 'session-csrf' | 'token';

export interface TrackEventOptions {
  auth: TrackEventAuth;
  /** Injectable for tests; defaults to the canonical reader (token variant). */
  readToken?: () => string | null;
}

export type TrackEvent = (
  eventName: string,
  metadata?: Record<string, unknown>
) => void;

function getCookie(name: string): string | null {
  let cookieValue: string | null = null;
  const cookies = document.cookie.split(';');
  for (let i = 0; i < cookies.length; i++) {
    const cookie = cookies[i].trim();
    if (cookie.substring(0, name.length + 1) === name + '=') {
      cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
      break;
    }
  }
  return cookieValue;
}

/** Pick the shared or legacy implementation from one app-side switch. */
export function selectTrackEvent(
  useShared: boolean,
  sharedImpl: TrackEvent,
  legacyImpl: TrackEvent
): TrackEvent {
  return useShared ? sharedImpl : legacyImpl;
}

export function createTrackEvent(options: TrackEventOptions): TrackEvent {
  if (options.auth === 'session-csrf') {
    return function trackEvent(
      eventName: string,
      metadata: Record<string, unknown> = {}
    ): void {
      const csrftoken = getCookie('csrftoken');

      fetch('/api/journey/events/', {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          ...(csrftoken && { 'X-CSRFToken': csrftoken }),
        },
        body: JSON.stringify({
          event_name: eventName,
          metadata,
        }),
      }).catch((err) => {
        // Silently fail — tracking loss is acceptable
        console.error('trackEvent error:', err);
      });
    };
  }

  const readToken = options.readToken ?? readStoredToken;
  return function trackEvent(
    eventName: string,
    metadata: Record<string, unknown> = {}
  ): void {
    const token = readToken();
    if (!token) {
      console.warn('trackEvent: No token found in localStorage');
      return;
    }

    fetch('/api/journey/events/', {
      method: 'POST',
      headers: {
        Authorization: `Token ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        event_name: eventName,
        metadata,
      }),
    }).catch((err) => {
      // Silently fail — tracking loss is acceptable
      console.error('trackEvent error:', err);
    });
  };
}
