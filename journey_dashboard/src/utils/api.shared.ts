/**
 * Layer 4 migration of the journey dashboard client onto packages/ls-client.
 * The pre-move client is kept verbatim in api.legacy.ts; `api.ts` is the
 * one-line switch. Token reads now go through the package's readToken(), which
 * dual-reads the dead legacy `authToken` key during migration.
 */
import { createClient, LsApiError, readToken } from 'ls-client';
import type { RequestOptions } from 'ls-client';

import type {
  GameCreationStatsResponse,
  GlobalAdoptionResponse,
  Journey,
  JourneyEvent,
  JourneySessionsResponse,
} from '../types';

export { readToken } from 'ls-client';

async function request<T>(
  method: string,
  label: string,
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const token = readToken();
  const client = createClient({
    baseURL: '/api/journey',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    authorization: token ? `Token ${token}` : undefined,
    // The legacy client called res.json() directly; keep its error contract.
    strictJson: true,
    errorMessage: (response) => `Failed to ${label}: ${response.statusText}`,
  });
  try {
    return await client.request<T>(method, path, options);
  } catch (error) {
    throw toLegacyError(error);
  }
}

/** Keep the legacy plain-Error shape for non-OK responses. */
function toLegacyError(error: unknown): unknown {
  if (error instanceof LsApiError) {
    return new Error(error.message);
  }
  return error;
}

function flatten<T>(data: T[] | { results?: T[] }): T[] {
  return Array.isArray(data) ? data : data.results || [];
}

export async function fetchJourneys(userId?: number): Promise<Journey[]> {
  const data = await request<Journey[] | { results: Journey[] }>(
    'GET',
    'fetch journeys',
    '/journeys/',
    { params: { user: userId } }
  );
  return flatten(data);
}

export async function fetchEvents(journeyId?: number): Promise<JourneyEvent[]> {
  const data = await request<JourneyEvent[] | { results: JourneyEvent[] }>(
    'GET',
    'fetch events',
    '/events/',
    { params: { journey: journeyId } }
  );
  return flatten(data);
}

export async function fetchJourneySessions(
  days = 7
): Promise<JourneySessionsResponse> {
  return request<JourneySessionsResponse>('GET', 'fetch journey sessions', '/journeys/sessions/', {
    params: { days },
  });
}

export async function fetchGlobalAdoption(): Promise<GlobalAdoptionResponse> {
  return request<GlobalAdoptionResponse>('GET', 'fetch global adoption', '/events/adoption/');
}

export async function recordEvent(
  eventName: string,
  metadata?: Record<string, unknown>
): Promise<JourneyEvent> {
  return request<JourneyEvent>('POST', 'record event', '/events/', {
    body: { event_name: eventName, metadata: metadata || {} },
  });
}

export async function getGamedayEvents(userId: string): Promise<JourneyEvent[]> {
  if (!readToken()) {
    throw new Error('No authentication token found');
  }
  const data = await request<JourneyEvent[] | { results: JourneyEvent[] }>(
    'GET',
    'fetch events',
    '/events/',
    { params: { user_id: userId } }
  );
  return flatten(data).filter(
    (event) =>
      event.event_name.startsWith('gameday_') ||
      event.event_name.startsWith('template_')
  );
}

export async function fetchGameCreationStats(
  days?: string
): Promise<GameCreationStatsResponse> {
  return request<GameCreationStatsResponse>(
    'GET',
    'fetch game creation stats',
    '/gameday-creation-stats/',
    { params: { days } }
  );
}
