import { Fragment } from 'react';
import { getI18n, useTranslation } from 'react-i18next';

import { ranksByQuotient } from '../lib/table';
import type { LeagueTable, StandingRow } from '../lib/types';

interface StandingGroup {
  name: string | null;
  rows: StandingRow[];
}

function groupStandings(rows: StandingRow[]): StandingGroup[] {
  const groups: StandingGroup[] = [];
  for (const row of rows) {
    const current = groups[groups.length - 1];
    if (current !== undefined && current.name === row.group) {
      current.rows.push(row);
    } else {
      groups.push({ name: row.group, rows: [row] });
    }
  }
  return groups;
}

function formatQuotient(value: number): string {
  // The decimal separator follows the active language, without relying on
  // runtime ICU data: Node's small-icu build (CI, some test envs) lacks
  // de-DE, so toLocaleString silently falls back to en-US ('0.625') and
  // would break the German comma. toFixed is deterministic.
  const fixed = value.toFixed(3);
  const language = getI18n()?.language?.split('-')[0] ?? 'de'; // pragma: no branch -- i18n is initialized before any render
  return language === 'en' ? fixed : fixed.replace('.', ',');
}

export function StandingsTable({
  table,
  highlightTeamIds,
}: {
  table: LeagueTable;
  highlightTeamIds: number[];
}) {
  const { t } = useTranslation();
  const groups = groupStandings(table.rows);
  const showGroups = groups.length > 1;
  // Tables ranked by league quotient would read as mis-sorted by points
  // without the quotient next to them.
  const showQuotient = ranksByQuotient(table);
  const columnCount = showQuotient ? 11 : 10;

  return (
    <div className="table-responsive">
      <table className="table table-sm table-hover share-table mb-0">
        <thead>
          <tr>
            <th>{t('ui:table.rank')}</th>
            <th>{t('ui:table.team')}</th>
            <th>{t('ui:table.played')}</th>
            <th>{t('ui:table.wins')}</th>
            <th>{t('ui:table.draws')}</th>
            <th>{t('ui:table.losses')}</th>
            <th>{t('ui:table.pointsFor')}</th>
            <th>{t('ui:table.pointsAgainst')}</th>
            <th>{t('ui:table.diff')}</th>
            <th>{t('ui:table.points')}</th>
            {showQuotient && <th title={t('ui:table.quotientTitle')}>{t('ui:table.quotient')}</th>}
          </tr>
        </thead>
        <tbody>
          {groups.map((group) => (
            <Fragment key={`${group.name ?? ''}-${group.rows[0].team_id}`}>
              {showGroups && (
                <tr className="share-table__group">
                  <td colSpan={columnCount}>{group.name ?? ''}</td>
                </tr>
              )}
              {group.rows.map((row) => (
                <tr
                  key={row.team_id}
                  className={
                    highlightTeamIds.includes(row.team_id)
                      ? 'share-table__row--highlight'
                      : undefined
                  }
                >
                  <td>{row.rank}</td>
                  <td>
                    {row.team__description}
                    {row.team__formerly ? (
                      <small className="d-block text-muted">
                        {t('ui:table.formerly')} {row.team__formerly}
                      </small>
                    ) : null}
                  </td>
                  <td>{row.games_played}</td>
                  <td>{row.wins}</td>
                  <td>{row.draws}</td>
                  <td>{row.losses}</td>
                  <td>{row.pf}</td>
                  <td>{row.pa}</td>
                  <td>{row.diff}</td>
                  <td className={showQuotient ? undefined : 'fw-semibold'}>
                    {row.win_points}
                  </td>
                  {showQuotient && (
                    <td className="fw-semibold">
                      {formatQuotient(row.win_quotient)}
                    </td>
                  )}
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
