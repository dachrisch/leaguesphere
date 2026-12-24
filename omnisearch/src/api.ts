import { createClient } from 'ls-client';
import type { Fetcher, components } from 'ls-client';

export type NavSearchItem = components['schemas']['NavSearchItem'];
export type NavSearchGroup = components['schemas']['NavSearchGroup'];
export type NavSearchResponse = components['schemas']['NavSearchResponse'];

export interface NavSearchOptions {
  signal?: AbortSignal;
  fetcher?: Fetcher;
}

/** GET /api/nav/search/ through the shared ls-client transport. */
export function fetchNavSearch(
  endpoint: string,
  query: string,
  options: NavSearchOptions = {}
): Promise<NavSearchResponse> {
  const client = createClient({
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    strictJson: true,
    ...(options.fetcher ? { fetcher: options.fetcher } : {}),
  });
  return client.request<NavSearchResponse>('GET', endpoint, {
    params: { q: query },
    signal: options.signal,
  });
}
