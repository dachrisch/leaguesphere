import type { PauseReason } from "./types";

/** The cross-tab channel: queue changes and pauses, never memory. */

export const CHANNEL_NAME = "scorecard-v2";

export type SyncMessage =
  | { type: "changed"; gameId: number }
  | { type: "paused"; reason: PauseReason; gameId?: number; manual?: boolean }
  | { type: "resumed"; gameId?: number };

export function isPauseReason(value: unknown): value is PauseReason {
  return value === "offline" || value === "auth" || value === "device";
}

export function openChannel(): BroadcastChannel | null {
  const ctor: unknown = (globalThis as { BroadcastChannel?: unknown })
    .BroadcastChannel;
  if (typeof ctor !== "function") {
    return null;
  }
  try {
    return new (ctor as new (name: string) => BroadcastChannel)(CHANNEL_NAME);
  } catch {
    // A browser without channels (or a blocked one) still syncs; only the
    // cross-tab re-render is lost.
    return null;
  }
}
