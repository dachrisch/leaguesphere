import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { ScheduleEntry } from '../lib/schedule';
import { GameRow } from './GameRow';

function GameTable({
  entries,
  resultColumn,
}: {
  entries: ScheduleEntry[];
  resultColumn: string;
}) {
  const { t } = useTranslation();
  return (
    <table className="table table-sm table-hover mb-0">
      <thead>
        <tr>
          <th>{t('ui:teamBlock.date')}</th>
          <th />
          <th>{t('ui:teamBlock.opponent')}</th>
          <th className="text-end">{resultColumn}</th>
        </tr>
      </thead>
      <tbody>
        {entries.map((entry) => (
          <GameRow key={entry.gameId} entry={entry} />
        ))}
      </tbody>
    </table>
  );
}

export function TeamBlock({
  past,
  upcoming,
  teamName,
  teamLogo = null,
  showPast,
  showFuture,
  pastLimit,
  futureLimit,
  showTitle,
  showAllPast,
  onShowAllPast,
}: {
  past: ScheduleEntry[];
  upcoming: ScheduleEntry[];
  teamName: string;
  teamLogo?: string | null;
  showPast: boolean;
  showFuture: boolean;
  pastLimit: number;
  futureLimit: number;
  showTitle: boolean;
  showAllPast: boolean;
  onShowAllPast: () => void;
}) {
  const { t } = useTranslation();
  const visiblePast = showAllPast
    ? past
    : pastLimit > 0
      ? past.slice(-pastLimit)
      : past;
  const hiddenPast = past.length - visiblePast.length;
  const visibleUpcoming =
    futureLimit > 0 ? upcoming.slice(0, futureLimit) : upcoming;
  const [titleLogoFailed, setTitleLogoFailed] = useState(false);

  return (
    <section className="content-section">
      {showTitle && teamName && (
        <h2 className="share-team__name">
          {teamLogo !== null && !titleLogoFailed && (
            <img
              className="share-team-logo"
              src={teamLogo}
              alt=""
              onError={() => setTitleLogoFailed(true)}
            />
          )}
          {teamName}
        </h2>
      )}

      {showPast && (
        <div className="share-section">
          <h3 className="share-section__title">{t('ui:teamBlock.pastGames')}</h3>
          {visiblePast.length === 0 ? (
            <p className="share-empty">{t('ui:teamBlock.noResults')}</p>
          ) : (
            <GameTable entries={visiblePast} resultColumn={t('ui:teamBlock.resultColumn')} />
          )}
          {hiddenPast > 0 && !showAllPast && (
            <button
              type="button"
              className="btn btn-sm btn-outline-secondary mt-2"
              onClick={onShowAllPast}
            >
              {t('ui:teamBlock.showMore', { count: hiddenPast })}
            </button>
          )}
        </div>
      )}

      {showFuture && (
        <div className="share-section">
          <h3 className="share-section__title">{t('ui:teamBlock.upcomingGames')}</h3>
          {visibleUpcoming.length === 0 ? (
            <p className="share-empty">{t('ui:teamBlock.noUpcoming')}</p>
          ) : (
            <GameTable entries={visibleUpcoming} resultColumn={t('ui:teamBlock.kickoffColumn')} />
          )}
        </div>
      )}
    </section>
  );
}
