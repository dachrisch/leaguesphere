import type { ClubMetricsResponse, GamedayProgress } from '../types/progressTypes';

const BASE = '/api/game-progress/';
const CLUB_METRICS_BASE = '/api/journey/club-metrics/';

export interface ProgressApiParams {
  league?: string;
  season?: string;
  club?: string;
}

// DRF builds the paginated `next` URL as an absolute URL from the server's view
// of the request. Behind a TLS-terminating proxy that can come back as http://,
// which the browser blocks as mixed content on our https page ("Failed to
// fetch"). Re-base the path+query onto the current page origin so every page is
// fetched same-origin, regardless of how the proxy reports the scheme/host.
function toSameOrigin(rawUrl: string): string {
  const parsed = new URL(rawUrl, window.location.origin);
  return new URL(parsed.pathname + parsed.search, window.location.origin).toString();
}

async function fetchPage(url: string): Promise<unknown> {
  const response = await fetch(url, {
    method: 'GET',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error(`Failed to fetch game progress: ${response.statusText}`);
  }

  return response.json();
}

async function list(params?: ProgressApiParams): Promise<GamedayProgress[]> {
  const url = new URL(BASE, window.location.origin);

  if (params?.league) {
    url.searchParams.set('league', params.league);
  }
  if (params?.season) {
    url.searchParams.set('season', params.season);
  }
  if (params?.club) {
    url.searchParams.set('club', params.club);
  }

  // The endpoint is paginated, so walk every `next` page and concatenate the
  // results — otherwise only the first page is shown and gamedays beyond the
  // page boundary (e.g. today's games behind a full page of lookback) are lost.
  let nextUrl: string | null = url.toString();
  const gamedays: GamedayProgress[] = [];

  while (nextUrl) {
    const data = await fetchPage(nextUrl) as
      | { results?: GamedayProgress[]; next?: string | null }
      | GamedayProgress[];

    if (Array.isArray(data)) {
      // Non-paginated response: everything is on this single payload.
      gamedays.push(...data);
      break;
    }

    if (data.results) {
      gamedays.push(...data.results);
    }
    nextUrl = data.next ? toSameOrigin(data.next) : null;
  }

  return gamedays;
}

async function getClubMetrics(club?: string): Promise<ClubMetricsResponse> {
  const url = new URL(CLUB_METRICS_BASE, window.location.origin);
  if (club) {
    url.searchParams.set('club', club);
  }

  const response = await fetch(url.toString(), {
    method: 'GET',
    headers: {
      'Content-Type': 'application/json',
    },
    credentials: 'include',
  });

  if (!response.ok) {
    throw new Error(`Failed to fetch club metrics: ${response.statusText}`);
  }

  return response.json() as Promise<ClubMetricsResponse>;
}

export const progressApi = {
  list,
  getClubMetrics,
};
