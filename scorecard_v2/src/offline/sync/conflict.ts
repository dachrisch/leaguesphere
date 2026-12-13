import { retryAfterMsOf } from "./retry";

/**
 * How a failed send is judged: not delivered (retry), the session or
 * another device (pause), a permission refusal (terminal, R64), or any other
 * rejection the op can never get past (retryable by hand).
 */

/** The server's answer when another device holds the game lock. */
export const DEVICE_LOCK_DETAIL = "Dieses Spiel läuft auf einem anderen Gerät.";

export type Verdict =
  | {
      kind: "transient";
      reason: "offline" | "server";
      retryAfterMs?: number;
    }
  | { kind: "auth" }
  | { kind: "device" }
  /**
   * A 403 the new rules answer: a role change, a reassigned game, a league
   * switch (R64). Signing in again cannot change it, so it is terminal — the
   * op is kept for export and never sent again.
   */
  | { kind: "refused"; reason: string }
  | { kind: "rejected"; reason: string };

export function statusOf(error: unknown): number {
  if (typeof error === "object" && error !== null) {
    const { status } = error as { status?: unknown };
    if (typeof status === "number" && Number.isFinite(status)) {
      return status;
    }
  }
  // Anything else (a TypeError from the transport, an aborted fetch) is "not
  // delivered": keeping the op is always safer than dropping it.
  return 0;
}

function fieldOf(error: unknown, field: "detail" | "message"): string | null {
  if (typeof error !== "object" || error === null) {
    return null;
  }
  const value = (error as Record<string, unknown>)[field];
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

/**
 * DRF rejects a bad payload with `{"field": ["message"]}` (and nested
 * serializers with `{"field": {"sub": ["message"]}}`). The first message is the
 * one worth showing; the field name alone is not.
 */
function firstErrorString(value: unknown, depth = 0): string | null {
  if (typeof value === "string") {
    return value.trim() === "" ? null : value;
  }
  if (depth > 3) {
    return null;
  }
  if (Array.isArray(value)) {
    for (const entry of value) {
      const found = firstErrorString(entry, depth + 1);
      if (found !== null) {
        return found;
      }
    }
    return null;
  }
  if (typeof value === "object" && value !== null) {
    for (const entry of Object.values(value as Record<string, unknown>)) {
      const found = firstErrorString(entry, depth + 1);
      if (found !== null) {
        return found;
      }
    }
  }
  return null;
}

function bodyOf(error: unknown): unknown {
  if (typeof error !== "object" || error === null) {
    return undefined;
  }
  return (error as { body?: unknown }).body;
}

/**
 * The server marks a device conflict in the body (`device_id`) rather than a
 * flag; the German detail text is only the fallback for an older answer.
 *
 * Exported for the session layer, which pauses the queue on the same answer
 * when the official's own write is rejected (the outbox path uses it too).
 */
export function isDeviceLockError(error: unknown): boolean {
  const body = bodyOf(error);
  if (typeof body === "object" && body !== null && "device_id" in body) {
    return true;
  }
  const bodyDetail =
    typeof body === "object" && body !== null
      ? fieldOf(body, "detail")
      : null;
  const detail =
    fieldOf(error, "detail") ?? bodyDetail ?? fieldOf(error, "message");
  return detail !== null && detail.includes(DEVICE_LOCK_DETAIL);
}

/**
 * What separates "the session is gone" from "this op is refused".
 *
 * `401` is always the session. `403` is ambiguous: Django/DRF use it for an
 * expired session, a missing CSRF token, *and* the permission check — the
 * kernel's refusal (R1-1's shared detail, R3-4) and the per-row
 * `_can_delete_team_log`. Only a message that names the session/CSRF — or one
 * with no detail at all, the old server's answer — may pause the queue; every
 * other 403 is a refusal (R64).
 */
const SESSION_DETAIL =
  /(csrf|session|sitzung|abgelaufen|expired|anmeld|auslogg|log\s?in|login|authenticat|authentifizier|credentials|sign\s?in)/i;

/** The first human-readable reason the server sent, if any. */
function detailOf(error: unknown): string | null {
  return fieldOf(error, "detail") ?? firstErrorString(bodyOf(error));
}

function isSessionError(error: unknown): boolean {
  const detail = detailOf(error);
  return detail === null || SESSION_DETAIL.test(detail);
}

/**
 * A 4xx answer can be an HTML page (a proxy, a misrouted request). The failed
 * row shows one line, so the reason is clipped instead of printing the page.
 */
function shortReason(text: string, max = 200): string {
  const trimmed = text.trim();
  return trimmed.length <= max ? trimmed : `${trimmed.slice(0, max - 1)}…`;
}

/**
 * Classify a send failure. `400`/`422` are the only statuses the plan names as
 * "rejected", but every other non-transient, non-auth status means the same
 * thing: re-sending that exact payload will fail again, so it must not block
 * the queue. `408` and `429` are retries, not rejections.
 */
export function classify(error: unknown): Verdict {
  const status = statusOf(error);
  if (status === 0) {
    return { kind: "transient", reason: "offline" };
  }
  if (status === 429) {
    return {
      kind: "transient",
      reason: "server",
      retryAfterMs: retryAfterMsOf(error),
    };
  }
  if (status >= 500 || status === 408) {
    return { kind: "transient", reason: "server" };
  }
  if (status === 401) {
    return { kind: "auth" };
  }
  if (status === 403) {
    // A per-row "not yours to undo" is a permission answer: the op can never
    // succeed, and pausing would wedge the whole game's queue for good. Since
    // R64 it is a *refusal* — terminal and kept for export, not a retryable
    // payload failure.
    if (isSessionError(error)) {
      return { kind: "auth" };
    }
    const detail = detailOf(error);
    return {
      kind: "refused",
      reason: detail === null ? `HTTP ${status}` : shortReason(detail),
    };
  }
  if (status === 409 && isDeviceLockError(error)) {
    return { kind: "device" };
  }
  const reason =
    fieldOf(error, "detail") ??
    firstErrorString(bodyOf(error)) ??
    fieldOf(error, "message") ??
    `HTTP ${status}`;
  return { kind: "rejected", reason: shortReason(reason) };
}
