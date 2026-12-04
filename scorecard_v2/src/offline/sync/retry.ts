/**
 * Retry and backoff: the capped exponential step and the server's
 * `Retry-After` hint, which wins over it on a `429`.
 */

export const BACKOFF_START_MS = 1_000;
export const BACKOFF_MAX_MS = 30_000;

function readHeader(headers: unknown, name: string): unknown {
  if (typeof headers !== "object" || headers === null) {
    return undefined;
  }
  const getter = (headers as { get?: unknown }).get;
  if (typeof getter === "function") {
    try {
      return (getter as (key: string) => unknown).call(headers, name);
    } catch {
      return undefined;
    }
  }
  for (const [key, value] of Object.entries(
    headers as Record<string, unknown>,
  )) {
    if (key.toLowerCase() === name) {
      return value;
    }
  }
  return undefined;
}

/**
 * `Retry-After` is seconds or an HTTP date; our transport-side errors may also
 * carry an already-computed `retryAfterMs`. Anything unparsable falls back to
 * the exponential backoff.
 */
export function retryAfterMsOf(error: unknown): number | undefined {
  if (typeof error !== "object" || error === null) {
    return undefined;
  }
  const holder = error as {
    retryAfterMs?: unknown;
    retryAfter?: unknown;
    headers?: unknown;
  };
  if (
    typeof holder.retryAfterMs === "number" &&
    Number.isFinite(holder.retryAfterMs)
  ) {
    return Math.max(holder.retryAfterMs, 0);
  }
  const header = holder.retryAfter ?? readHeader(holder.headers, "retry-after");
  if (typeof header === "number" && Number.isFinite(header)) {
    return Math.max(header * 1_000, 0);
  }
  if (typeof header === "string" && header.trim() !== "") {
    const seconds = Number(header);
    if (Number.isFinite(seconds)) {
      return Math.max(seconds * 1_000, 0);
    }
    const date = Date.parse(header);
    if (!Number.isNaN(date)) {
      return Math.max(date - Date.now(), 0);
    }
  }
  return undefined;
}
