import React, {useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';

const Gamedays = ({gamedays, onClick: emitEvent}) => {
  const {t} = useTranslation();
  const [activeRow, setActiveRow] = useState(null);
  return (
    <>
      <h3>{t('ui:gamedays.pickGameday')}</h3>
      <table className="table table-striped">
        <thead>
          <tr>
            <th>{t('ui:common.date')}</th>
            <th>{t('ui:common.name')}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {gamedays.length == 0 &&
            <tr className="text-center fw-bold">
              <td colSpan="3">{t('ui:gamedays.noneAvailable')}</td>
            </tr>
          }
          {gamedays.map((gameday) => (
            <tr
              key={gameday.id}
              className={gameday.id === activeRow ? 'bg-success' : ''}
            >
              <td>{gameday.date}</td>
              <td>{gameday.name}</td>
              <td>
                <button
                  onClick={() => {
                    setActiveRow(gameday.id);
                    emitEvent(gameday.id);
                  }}
                  className="btn btn-success btn-sm"
                >
                  {t('ui:gamedays.select')}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
};

Gamedays.propTypes = {
  gamedays: PropTypes.array.isRequired,
  onClick: PropTypes.func.isRequired,
};

export default Gamedays;
