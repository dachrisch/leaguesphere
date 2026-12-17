import React, {useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {wireOf} from 'ls-client';

const CLOCK = wireOf('clock');

const GameTime = (props) => {
  const {t} = useTranslation();
  const {update} = props;
  const [gameTimeMinutes, setGameTimeMinutes] = useState('');
  const [gameTimeSeconds, setGameTimeSeconds] = useState('');
  update({
    event: [
      {name: CLOCK, input: `${gameTimeMinutes}:${gameTimeSeconds}`},
    ],
  });
  return (
    <div className='mt-2'>
      <div className='row'>
        <div>{t('ui:gameTime.remainingTime')}:</div>
      </div>
      <div className='row mt-2'>
        <div className='col'>
          <input
            type='number'
            max='19'
            min='0'
            className='form-control text-end'
            placeholder={t('ui:common.minutes')}
            value={gameTimeMinutes}
            onChange={(ev) => setGameTimeMinutes(ev.target.value)}
            required
          />
        </div>
        <div className='col'>
          <input
            type='number'
            max='59'
            min='0'
            className='form-control'
            placeholder={t('ui:common.seconds')}
            value={gameTimeSeconds}
            onChange={(ev) => setGameTimeSeconds(ev.target.value)}
            required
          />
        </div>
      </div>
    </div>
  );
};

GameTime.propTypes = {
  update: PropTypes.func.isRequired,
};

export default GameTime;
