import React from 'react';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import type { ClubMetricsResponse } from '../../types/progressTypes';
import styles from './styles.module.css';

interface ClubMetricsCardProps {
  data: ClubMetricsResponse | null;
  loading: boolean;
  error: Error | null;
}

const Stat: React.FC<{ label: string; value: string | number; testId?: string }> = ({
  label,
  value,
  testId,
}) => (
  <div className={styles.metricStat} data-testid={testId}>
    <span className={styles.metricStatLabel}>{label}</span>
    <span className={styles.metricStatValue}>{value}</span>
  </div>
);

const ClubMetricsCard: React.FC<ClubMetricsCardProps> = ({ data, loading, error }) => {
  const { t } = useTypedTranslation(['ui']);

  if (loading && !data) {
    return (
      <section className={styles.clubMetrics} data-testid="club-metrics-loading">
        <h2 className={styles.clubMetricsTitle}>{t('ui:gameProgress.clubMetrics.title')}</h2>
        <p>{t('ui:gameProgress.clubMetrics.loading')}</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className={styles.clubMetrics} data-testid="club-metrics-error" role="alert">
        <h2 className={styles.clubMetricsTitle}>{t('ui:gameProgress.clubMetrics.title')}</h2>
        <p>{t('ui:gameProgress.clubMetrics.error')}</p>
      </section>
    );
  }

  if (!data || data.clubs.length === 0) {
    return (
      <section className={styles.clubMetrics} data-testid="club-metrics-empty">
        <h2 className={styles.clubMetricsTitle}>{t('ui:gameProgress.clubMetrics.title')}</h2>
        <p>{t('ui:gameProgress.clubMetrics.empty')}</p>
      </section>
    );
  }

  if (!data.club) {
    return (
      <section className={styles.clubMetrics} data-testid="club-metrics-select">
        <h2 className={styles.clubMetricsTitle}>{t('ui:gameProgress.clubMetrics.title')}</h2>
        <p>{t('ui:gameProgress.clubMetrics.selectClub')}</p>
      </section>
    );
  }

  const club = data.club;
  const inWindow = club.in_window;
  const coverage = inWindow.referee_coverage;
  const aggregates = club.season_aggregates;

  return (
    <section className={styles.clubMetrics} data-testid="club-metrics-card">
      <div className={styles.clubMetricsHeader}>
        <h2 className={styles.clubMetricsTitle}>{club.display_name || club.name}</h2>
        <span className={styles.clubMetricsSeason} data-testid="club-metrics-season">
          {club.season
            ? t('ui:gameProgress.clubMetrics.season', { season: club.season.name })
            : t('ui:gameProgress.clubMetrics.noSeason')}
        </span>
      </div>

      <div className={styles.clubMetricsGrid}>
        <div className={styles.clubMetricsPanel}>
          <h3 className={styles.clubMetricsPanelTitle}>
            {t('ui:gameProgress.clubMetrics.inWindow.title')}
          </h3>
          <div className={styles.clubMetricsStats}>
            <Stat
              label={t('ui:gameProgress.clubMetrics.inWindow.liveGames')}
              value={inWindow.live_games}
              testId="club-metrics-live"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.inWindow.recentResults')}
              value={inWindow.recent_results}
              testId="club-metrics-recent"
            />
          </div>
          <div className={styles.clubMetricsSubsection} data-testid="club-metrics-upcoming">
            <h4 className={styles.clubMetricsSubtitle}>
              {t('ui:gameProgress.clubMetrics.inWindow.upcomingGamedays')}
            </h4>
            {inWindow.upcoming_gamedays.length === 0 ? (
              <p className={styles.clubMetricsMuted}>
                {t('ui:gameProgress.clubMetrics.inWindow.noUpcomingGamedays')}
              </p>
            ) : (
              <ul className={styles.clubMetricsList}>
                {inWindow.upcoming_gamedays.map((gameday) => (
                  <li key={gameday.id}>
                    <span className={styles.clubMetricsListName}>{gameday.name}</span>
                    <span className={styles.clubMetricsListMeta}>
                      {gameday.date} · {gameday.league_display}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className={styles.clubMetricsSubsection} data-testid="club-metrics-coverage">
            <h4 className={styles.clubMetricsSubtitle}>
              {t('ui:gameProgress.clubMetrics.inWindow.refereeCoverage')}
            </h4>
            <p>
              {t('ui:gameProgress.clubMetrics.inWindow.coverage', {
                assigned: coverage.assigned_positions,
                required: coverage.required_positions,
              })}
            </p>
            <p>
              {t('ui:gameProgress.clubMetrics.inWindow.fullyCovered', {
                count: coverage.fully_covered_games,
                games: coverage.games,
              })}
            </p>
            <p>
              {t('ui:gameProgress.clubMetrics.inWindow.coverageRate', {
                rate: coverage.coverage_rate,
              })}
            </p>
            <p>
              {t('ui:gameProgress.clubMetrics.inWindow.licenseCompliance', {
                compliant: coverage.license_compliant_games,
                checked: coverage.license_checked_games,
              })}
            </p>
          </div>
        </div>

        <div className={styles.clubMetricsPanel}>
          <h3 className={styles.clubMetricsPanelTitle}>
            {t('ui:gameProgress.clubMetrics.seasonAggregates.title')}
          </h3>
          <div className={styles.clubMetricsStats}>
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.referees')}
              value={aggregates.referees}
              testId="club-metrics-referees"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.gamesPlayed')}
              value={aggregates.games_played}
              testId="club-metrics-games"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.wins')}
              value={aggregates.wins}
              testId="club-metrics-wins"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.losses')}
              value={aggregates.losses}
              testId="club-metrics-losses"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.ties')}
              value={aggregates.ties}
              testId="club-metrics-ties"
            />
            <Stat
              label={t('ui:gameProgress.clubMetrics.seasonAggregates.pointsScored')}
              value={`${aggregates.points_scored} / ${aggregates.points_conceded}`}
              testId="club-metrics-points"
            />
          </div>
          <div className={styles.clubMetricsSubsection}>
            <h4 className={styles.clubMetricsSubtitle}>
              {t('ui:gameProgress.clubMetrics.seasonAggregates.categories')}
            </h4>
            <table className={styles.clubMetricsTable}>
              <thead>
                <tr>
                  <th scope="col">
                    {t('ui:gameProgress.clubMetrics.seasonAggregates.category')}
                  </th>
                  <th scope="col">
                    {t('ui:gameProgress.clubMetrics.seasonAggregates.teams')}
                  </th>
                  <th scope="col">
                    {t('ui:gameProgress.clubMetrics.seasonAggregates.players')}
                  </th>
                  <th scope="col">
                    {t('ui:gameProgress.clubMetrics.seasonAggregates.sideline')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {aggregates.categories.map((row) => (
                  <tr key={row.key} data-testid={`club-metrics-category-${row.key}`}>
                    <th scope="row">
                      {t(`ui:gameProgress.clubMetrics.categories.${row.key}`)}
                    </th>
                    <td>{row.teams}</td>
                    <td>{row.players}</td>
                    <td>{row.sideline}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  );
};

export default ClubMetricsCard;
