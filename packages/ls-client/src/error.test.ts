import { describe, expect, it } from 'vitest';

import { LsApiError } from './error';

describe('LsApiError', () => {
  it('uses the HTTP status as the default retry state and nulls an absent body', () => {
    const error = new LsApiError(404, 'Not found');
    expect(error.name).toBe('LsApiError');
    expect(error.message).toBe('Not found');
    expect(error.status).toBe(404);
    expect(error.body).toBeNull();
    expect(error.detail).toBeNull();
    expect(error.retryAfterSeconds).toBeNull();
    expect(error).toBeInstanceOf(Error);
  });

  it('keeps a supplied body and retry-after value', () => {
    const body = { detail: 'busy', code: 'x' };
    const error = new LsApiError(429, 'Too many requests', body, 12);
    expect(error.body).toBe(body);
    expect(error.detail).toBe('busy');
    expect(error.retryAfterSeconds).toBe(12);
  });

  it('extracts a string detail from an object body', () => {
    expect(new LsApiError(400, 'bad', { detail: 'field required' }).detail).toBe(
      'field required'
    );
  });

  it('ignores a non-string detail and a body without a detail key', () => {
    expect(new LsApiError(400, 'bad', { detail: 42 }).detail).toBeNull();
    expect(new LsApiError(400, 'bad', { message: 'oops' }).detail).toBeNull();
    expect(new LsApiError(400, 'bad', 'plain text').detail).toBeNull();
    expect(new LsApiError(400, 'bad', null).detail).toBeNull();
  });
});
