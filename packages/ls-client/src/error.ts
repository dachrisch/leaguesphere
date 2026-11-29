/** The one error type all Phase 4 clients throw internally. */

export class LsApiError extends Error {
  readonly status: number;
  readonly detail: string | null;
  readonly body: unknown;
  readonly retryAfterSeconds: number | null;

  constructor(
    status: number,
    message: string,
    body?: unknown,
    retryAfterSeconds: number | null = null
  ) {
    super(message);
    this.name = 'LsApiError';
    this.status = status;
    this.body = body ?? null;
    this.detail = extractDetail(body);
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

function extractDetail(body: unknown): string | null {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === 'string') {
      return detail;
    }
  }
  return null;
}
