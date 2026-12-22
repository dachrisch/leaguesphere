import React, { useMemo, useState } from 'react';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import { useDebouncedValue } from './hooks/useDebouncedValue';
import { useGameProgress } from './hooks/useGameProgress';
import { useClubMetrics } from './hooks/useClubMetrics';
import GameProgressFilters from './GameProgressFilters';
import ClubMetricsCard from './ClubMetricsCard';
import GamedayCard from './GamedayCard';
import styles from './styles.module.css';

const FILTER_DEBOUNCE_MS = 300;

const GameProgressPage: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const [leagueInput, setLeagueInput] = useState('');
  const [seasonInput, setSeasonInput] = useState('');
  const [club, setClub] = useState('');
  const league = useDebouncedValue(leagueInput, FILTER_DEBOUNCE_MS).trim();
  const season = useDebouncedValue(seasonInput, FILTER_DEBOUNCE_MS).trim();
  const filters = useMemo(
    () => ({
      league: league || undefined,
      season: season || undefined,
      club: club || undefined,
    }),
    [league, season, club],
  );
  const state = useGameProgress(filters);
  const clubMetrics = useClubMetrics(club || undefined);
  const clubs = clubMetrics.data?.clubs ?? [];

  const feed = (() => {
    if (state.loading) {
      return <div className={styles.loading}>{t('ui:gameProgress.state.loading')}</div>;
    }

    if (state.error) {
      return (
        <div className={styles.error}>
          {t('ui:gameProgress.state.error', { message: state.error.message })}
        </div>
      );
    }

    if (state.gamedays.length === 0) {
      return <div className={styles.empty}>{t('ui:gameProgress.state.empty')}</div>;
    }

    const totalOutlook = state.soon.length + state.upcoming.length;

    return (
      <>
        {/* LIVE / TODAY section */}
        {state.live.length > 0 && (
          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>
              {state.totalLiveGames > 0
                ? t('ui:gameProgress.section.live', { count: state.totalLiveGames })
                : state.totalPlayedGamesToday > 0
                  ? t('ui:gameProgress.section.today_results', { count: state.live.length })
                  : t('ui:gameProgress.section.today_top', { count: state.live.length })}
            </h2>
            <div className={styles.gamedayList}>
              {state.live.map((gameday) => (
                <GamedayCard key={gameday.id} gameday={gameday} isLive={true} />
              ))}
            </div>
          </section>
        )}

        {/* SENARE HEUTE section (Later today) */}
        {state.today.length > 0 && (
          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>
              {t('ui:gameProgress.section.today', { count: state.today.length } as const)}
            </h2>
            <div className={styles.gamedayList}>
              {state.today.map((gameday) => (
                <GamedayCard key={gameday.id} gameday={gameday} />
              ))}
            </div>
          </section>
        )}

        {/* AUSBLICK section (Outlook) */}
        {totalOutlook > 0 && (
          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>
              {t('ui:gameProgress.section.outlook', { days: '7', count: totalOutlook })}
            </h2>
            <div className={styles.gamedayList}>
              {[...state.soon, ...state.upcoming].map((gameday) => (
                <GamedayCard key={gameday.id} gameday={gameday} />
              ))}
            </div>
          </section>
        )}

        {/* RÜCKBLICK section (Lookback) */}
        {state.recent.length > 0 && (
          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>
              {t('ui:gameProgress.section.recent', { count: state.recent.length })}
            </h2>
            <div className={styles.gamedayList}>
              {state.recent.map((gameday) => (
                <GamedayCard key={gameday.id} gameday={gameday} />
              ))}
            </div>
          </section>
        )}
      </>
    );
  })();

  return (
    <div className={styles.container}>
      <div className={styles.content}>
        <GameProgressFilters
          clubs={clubs}
          clubsLoading={clubMetrics.loading}
          league={leagueInput}
          season={seasonInput}
          club={club}
          onLeagueChange={setLeagueInput}
          onSeasonChange={setSeasonInput}
          onClubChange={setClub}
        />
        <ClubMetricsCard
          data={clubMetrics.data}
          loading={clubMetrics.loading}
          error={clubMetrics.error}
        />
        {feed}
      </div>
    </div>
  );
};

export default GameProgressPage;
