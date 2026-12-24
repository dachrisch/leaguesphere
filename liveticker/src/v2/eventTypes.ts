import type { ComponentType } from 'react';
import { getI18n } from 'react-i18next';
import { labelOf } from 'ls-client';

import {
  ArrowRight,
  Clock,
  Flag,
  Football,
  Interception,
  Play,
  PlusCircle,
  Shield,
  Stopwatch,
  Whistle,
  type IconProps,
} from './icons';

export const BACKEND_TYPES = [
  "touchdown",
  "extra_point",
  "overtime_score",
  "safety",
  "turnover",
  "interception",
  "first_down",
  "penalty",
  "clock",
  "timeout",
  "pass",
  "pass_incomplete",
  "run",
  "sack",
  "challenge",
  "field_position",
  "period_start",
  "period_half",
  "period_overtime",
  "period_end",
  "other",
] as const;

export type BackendType = (typeof BACKEND_TYPES)[number];

export interface EventMeta {
  code: string;
  label: string | null;
}

export const EVENT_META: Record<BackendType, EventMeta> = {
  touchdown: { code: "TD", label: labelOf("touchdown") },
  extra_point: { code: "XP", label: "Extrapunkt" },
  overtime_score: { code: "OT", label: labelOf("overtime") },
  safety: { code: "SF", label: "Safety" },
  turnover: { code: "TO", label: "Ballverlust" },
  interception: { code: "IN", label: labelOf("interception") },
  first_down: { code: "FD", label: labelOf("first_down") },
  penalty: { code: "ST", label: labelOf("penalty") },
  clock: { code: "SZ", label: labelOf("clock") },
  timeout: { code: "AZ", label: labelOf("timeout") },
  pass: { code: "PA", label: labelOf("pass") },
  pass_incomplete: { code: "PA", label: labelOf("pass_incomplete") },
  run: { code: "LA", label: "Lauf" },
  sack: { code: "SK", label: labelOf("sack") },
  challenge: { code: "CH", label: labelOf("challenge") },
  field_position: { code: "FP", label: labelOf("field_position") },
  period_start: { code: "AN", label: "Kick-Off" },
  period_half: { code: "HZ", label: "Halbzeit" },
  period_overtime: { code: "OZ", label: "Overtime-Start" },
  period_end: { code: "EN", label: "Spielende" },
  other: { code: "•", label: null },
};

// Every labeled type renders from the catalog; the literals in EVENT_META
// stay as the German/pre-init fallback.
const EVENT_LABEL_KEYS: Partial<Record<BackendType, string>> = {
  touchdown: "ui:event.touchdown",
  extra_point: "ui:event.extraPoint",
  overtime_score: "ui:event.overtime",
  safety: "ui:event.safety",
  turnover: "ui:event.turnover",
  interception: "ui:event.interception",
  first_down: "ui:event.firstDown",
  penalty: "ui:event.penalty",
  clock: "ui:event.clock",
  timeout: "ui:event.timeout",
  pass: "ui:event.pass",
  pass_incomplete: "ui:event.passIncomplete",
  run: "ui:event.run",
  sack: "ui:event.sack",
  challenge: "ui:event.challenge",
  field_position: "ui:event.fieldPosition",
  period_start: "ui:event.periodStart",
  period_half: "ui:event.periodHalf",
  period_overtime: "ui:event.periodOvertime",
  period_end: "ui:event.periodEnd",
};

export function eventMeta(type: string): EventMeta {
  const meta = EVENT_META[type as BackendType] ?? EVENT_META.other;
  const key = EVENT_LABEL_KEYS[type as BackendType];
  if (!key) return meta;
  const i18n = getI18n();
  const label = i18n ? i18n.t(key) : meta.label; // pragma: no branch -- the catalog is filled; fallback covers pre-init
  return { ...meta, label };
}

// Same reuse scorecard_v2's KIND_ICON makes: one icon covers several types.
const EVENT_ICON: Record<BackendType, ComponentType<IconProps>> = {
  touchdown: Football,
  extra_point: PlusCircle,
  overtime_score: PlusCircle,
  safety: Shield,
  turnover: Whistle,
  interception: Interception,
  first_down: ArrowRight,
  penalty: Flag,
  clock: Stopwatch,
  timeout: Clock,
  pass: Play,
  pass_incomplete: Play,
  run: Play,
  sack: Play,
  challenge: Whistle,
  field_position: Play,
  period_start: Whistle,
  period_half: Whistle,
  period_overtime: Whistle,
  period_end: Whistle,
  other: Whistle,
};

/** The icon for a tick type, falling back to the neutral `other` icon. */
export function eventIcon(type: string): ComponentType<IconProps> {
  return EVENT_ICON[type as BackendType] ?? EVENT_ICON.other;
}

/** The detail part of the legacy rendered tick, without guessing its type. */
export function eventDetail(text: string): string {
  const value = text.trim();
  if (/^\d{1,2}:\d{2}(?:\s|$)/.test(value)) return "";

  const separator = value.indexOf(" - ");
  const colon = value.indexOf(":");
  // A player number may sit in the event prefix ("Run: #7 - 12 Yards"); a
  // colon before the input separator is the label/player boundary. Otherwise
  // the serializer's " - " join is the boundary, which keeps a clock intact.
  if (colon !== -1 && (separator === -1 || colon < separator)) {
    return value.slice(colon + 1).trim();
  }
  if (separator !== -1) return value.slice(separator + 3).trim();
  return "";
}
