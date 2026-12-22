import React from 'react';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import type { ClubOption } from '../../types/progressTypes';
import styles from './styles.module.css';

interface GameProgressFiltersProps {
  clubs: ClubOption[];
  clubsLoading?: boolean;
  league: string;
  season: string;
  club: string;
  onLeagueChange: (value: string) => void;
  onSeasonChange: (value: string) => void;
  onClubChange: (value: string) => void;
}

const GameProgressFilters: React.FC<GameProgressFiltersProps> = ({
  clubs,
  clubsLoading = false,
  league,
  season,
  club,
  onLeagueChange,
  onSeasonChange,
  onClubChange,
}) => {
  const { t } = useTypedTranslation(['ui']);
  const hasClubs = clubs.length > 0;

  return (
    <div className={styles.filters} role="search">
      <label className={styles.filterField}>
        <span className={styles.filterLabel}>{t('ui:gameProgress.filters.league')}</span>
        <input
          type="text"
          value={league}
          placeholder={t('ui:gameProgress.filters.leaguePlaceholder')}
          onChange={(event) => onLeagueChange(event.target.value)}
        />
      </label>
      <label className={styles.filterField}>
        <span className={styles.filterLabel}>{t('ui:gameProgress.filters.season')}</span>
        <input
          type="text"
          value={season}
          placeholder={t('ui:gameProgress.filters.seasonPlaceholder')}
          onChange={(event) => onSeasonChange(event.target.value)}
        />
      </label>
      <label className={styles.filterField}>
        <span className={styles.filterLabel}>{t('ui:gameProgress.filters.club')}</span>
        <select
          value={club}
          disabled={!hasClubs}
          onChange={(event) => onClubChange(event.target.value)}
        >
          {hasClubs ? (
            <option value="">{t('ui:gameProgress.filters.allClubs')}</option>
          ) : (
            <option value={club}>
              {clubsLoading
                ? t('ui:gameProgress.filters.loadingClubs')
                : t('ui:gameProgress.filters.noClubs')}
            </option>
          )}
          {clubs.map((option) => (
            <option key={option.id} value={option.slug}>
              {option.display_name || option.name}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
};

export default GameProgressFilters;
