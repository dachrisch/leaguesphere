import React from 'react';
import PropTypes from 'prop-types';
import toLocalTime from '../../utils/time';
import { useTranslation } from 'react-i18next';

const Ticks = (props) => {
  const { t } = useTranslation();
  const {entries, gameStatus} = props;
  const getAlignmentFor = (team) => {
    switch (team) {
      case 'home':
        return '';
      case 'away':
        return 'text-end';
      default:
        return 'text-center';
    }
  };
  return (
    <ul className='list-group list-group-flush'>
      {gameStatus === 'beendet' && (
        <li className={`list-group-item`}>
          <div className='text-center'>{t('ui:v1.gameFinished')}</div>
        </li>
      )}
      {entries.length === 0 && gameStatus !== 'beendet' && (
        <li className={`list-group-item`}>
          <div className='text-center'>
            {t('ui:v1.noEntries')}
          </div>
        </li>
      )}
      {entries.map((entry, index) => (
        <li key={index} className={`list-group-item`}>
          <div className='text-center text-muted smaller'>
            {t('ui:v1.clock', { time: toLocalTime(entry.time) })}
          </div>
          <div className={getAlignmentFor(entry.team)}>{entry.text}</div>
        </li>
      ))}
    </ul>
  );
};

Ticks.propTypes = {
  entries: PropTypes.array.isRequired,
  gameStatus: PropTypes.string.isRequired,
};

export default Ticks;
