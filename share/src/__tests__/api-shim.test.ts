import { describe, expect, it } from 'vitest';

import { assertSnapshotVersion, fetchSnapshot, HttpError } from '../lib/api';

describe('Layer 10 shim branches retained after legacy deletion', () => {
  it('turns a wrapped fetch rejection into a plain Error', async () => {
    const fetcher = async () => {
      throw new Error('offline');
    };
    let thrown: unknown;
    try {
      await fetchSnapshot([159], fetcher);
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toBeInstanceOf(Error);
    expect((thrown as Error).name).toBe('Error');
    expect((thrown as Error).message).toBe('offline');
  });

  it('propagates a non-HTTP parse error unchanged', async () => {
    const fetcher = async () =>
      new Response('not-json', {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    await expect(fetchSnapshot([159], fetcher)).rejects.toThrow(SyntaxError);
  });

  it('forwards Retry-After and detail into the app HttpError', async () => {
    const fetcher = async () =>
      new Response('{"detail":"slow down"}', {
        status: 429,
        headers: { 'Content-Type': 'application/json', 'Retry-After': '9' },
      });
    let thrown: unknown;
    try {
      await fetchSnapshot([159], fetcher);
    } catch (error) {
      thrown = error;
    }
    const httpError = thrown as HttpError;
    expect(httpError.status).toBe(429);
    expect(httpError.message).toBe('HTTP 429');
    expect(httpError.retryAfterSeconds).toBe(9);
  });

  it('covers every schema-version branch', () => {
    expect(() => assertSnapshotVersion({} as never)).not.toThrow();
    expect(() => assertSnapshotVersion({ schema_version: 1 } as never)).not.toThrow();
    let thrown: unknown;
    try {
      assertSnapshotVersion({ schema_version: 2 } as never);
    } catch (error) {
      thrown = error;
    }
    expect((thrown as HttpError).status).toBe(502);
  });
});
