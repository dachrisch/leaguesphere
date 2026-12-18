/** The short noun for one queued op, shared by the badge and the list. */
import { t } from "../i18n/translate";
import type { OpKind } from "./types";

const LABELS: Record<OpKind, string> = {
  event: "ui:offline.op.event",
  delete: "ui:offline.op.undo",
  correction: "ui:offline.op.undo",
  possession: "ui:offline.op.possession",
  halftime: "ui:offline.op.halftime",
};

export function opLabel(kind: OpKind): string {
  const key = LABELS[kind];
  return key === undefined ? kind : t(key);
}
