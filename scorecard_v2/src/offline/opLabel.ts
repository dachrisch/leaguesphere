/** The short German noun for one queued op, shared by the badge and the list. */
import { t } from "../i18n/translate";
import type { OpKind } from "./types";

// Getters: t() needs the active i18n instance, which the bundle creates
// after importing this module.
const LABELS: Record<OpKind, string> = {
  get event() {
    return t("ui:offline.op.event");
  },
  get delete() {
    return t("ui:offline.op.undo");
  },
  get correction() {
    return t("ui:offline.op.undo");
  },
  get possession() {
    return t("ui:offline.op.possession");
  },
  get halftime() {
    return t("ui:offline.op.halftime");
  },
};

export function opLabel(kind: OpKind): string {
  return LABELS[kind] ?? kind;
}
