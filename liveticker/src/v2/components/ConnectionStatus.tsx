import { useTranslation } from "react-i18next";

import type { StreamStatus } from "../context/useLivetickerStream";

interface ConnectionStatusProps {
  status: StreamStatus;
}

type DegradedStatus = Exclude<StreamStatus, "live">;

const LABELS: Record<DegradedStatus, string> = {
  reconnecting: "ui:connection.reconnecting",
  polling: "ui:connection.polling",
};

/**
 * How fresh is what I am reading? The live state is already shown by the
 * live badge in the header, so only a degraded connection gets a line.
 */
export function ConnectionStatus({ status }: ConnectionStatusProps) {
  const { t } = useTranslation();
  if (status === "live") return null;

  return (
    <p
      className={`lt-connection lt-connection-${status}`}
      role="status"
      aria-live="polite"
    >
      <span className="lt-connection-dot" aria-hidden="true" />
      {t(LABELS[status])}
    </p>
  );
}
