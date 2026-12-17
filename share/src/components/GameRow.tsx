import { useState } from 'react';
import { getI18n, useTranslation } from 'react-i18next';

import type { ScheduleEntry } from '../lib/schedule';

/**
 * German dates stay `dd.mm.yyyy`; English uses the day-first `dd/mm/yyyy`
 * (matching the `en-GB` Intl locale the rest of the i18n work uses).
 */
export function formatDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-');
  const language = getI18n()?.language?.split('-')[0] ?? 'de'; // pragma: no branch -- i18n is initialized before any render
  return language === 'en' ? `${day}/${month}/${year}` : `${day}.${month}.${year}`;
}

export function GameRow({ entry }: { entry: ScheduleEntry }) {
  const { t } = useTranslation();
  const [logoFailed, setLogoFailed] = useState(false);
  return (
    <tr className={entry.isLive ? 'table-warning' : undefined}>
      <td className="text-nowrap">{formatDate(entry.date)}</td>
      <td className="text-muted">{entry.isHome ? 'H' : 'A'}</td>
      <td className="text-start">
        {entry.opponentLogo !== null && !logoFailed && (
          <img
            className="share-team-logo"
            src={entry.opponentLogo}
            alt=""
            onError={() => setLogoFailed(true)}
          />
        )}
        {entry.opponent}
      </td>
      <td className="text-end fw-semibold text-nowrap">
        {entry.isFinal ? (
          // Always home : away, matching the H/A column, not own : opponent.
          `${entry.homeScore} : ${entry.awayScore}`
        ) : entry.isLive ? (
          <span className="badge text-bg-danger">{t('ui:live')}</span>
        ) : (
          <span className="text-muted">{entry.time}</span>
        )}
      </td>
    </tr>
  );
}
