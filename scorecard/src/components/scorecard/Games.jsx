import React, {useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';

const Games = ({games, onClick: emitEvent, loadAllGames}) => {
  const {t} = useTranslation();
  const [loadAll, setLoadAll] = useState(true);
  return (
    <>
      <h3>{t('ui:games.pickGame')}</h3>
      <table className="table table-striped">
        <thead>
          <tr>
            <th>{t('ui:games.start')}</th>
            <th>{t('ui:games.field')}</th>
            <th>{t('ui:games.officials')}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {games.length == 0 &&
            <tr className="text-center fw-bold">
              <td colSpan="4">{t('ui:games.noneToReferee')}</td>
            </tr>
          }
          {games.map((game, index) => (
            <tr key={game.id}>
              <td>{game.scheduled}</td>
              <td>{game.field}</td>
              <td>
                <strong>{game.officials}</strong>
                <br />
                {game.home} vs {game.away}
              </td>
              <td>
                <button
                  onClick={() => emitEvent(index)}
                  className="btn btn-success btn-sm"
                >
                  {t('ui:games.start')}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-5">
        <div className="form-check">
          <input className='form-check-input'
            onChange={() => {
              setLoadAll(!loadAll);
              loadAllGames(loadAll);
            }}
            type="checkbox"
            id="formCheck"
            value="" />
          <label className="form-check-label" htmlFor="formCheck">
            {t('ui:games.showAll')}
          </label>
        </div>
      </div>
    </>
  );
};

Games.propTypes = {
  games: PropTypes.array.isRequired,
  onClick: PropTypes.func.isRequired,
  loadAllGames: PropTypes.func.isRequired,
};

export default Games;
