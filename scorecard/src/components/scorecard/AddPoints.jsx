import React, { useState } from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {labelOf, wireOf} from 'ls-client';
import RadioButton from '../layout/RadioButton';
import Touchdown from './Touchdown';
import GameEvent from './GameEvent';
import Series from './gameEvent/Series';

const TOUCHDOWN = wireOf('touchdown');

const AddPoints = (props) => {
  const {t} = useTranslation();
  let event = null;
  let isAgainstOpponent = false;
  const { onSubmit: updateParent } = props;
  const [showTD, setShowTD] = useState(false);
  const [showSerie, setShowSerie] = useState(true);
  const [showGameEvent, setShowGameEvent] = useState(false);
  const [reset, setReset] = useState(false);
  const handlePointsSelection = (value) => {
    switch (value) {
      case TOUCHDOWN:
        setShowStates(true, false, false);
        break;
      case 'GameEvent':
        setShowStates(false, false, true);
        break;
      default:
        setShowStates(false, true, false);
        break;
    }
  };
  const setEvent = (update, isAgainstOpp) => {
    event = update;
    isAgainstOpponent = isAgainstOpp;
  };
  const setShowStates = (td, special, gameEvent) => {
    setShowTD(td);
    setShowSerie(special);
    setShowGameEvent(gameEvent);
  };
  const handleSubmit = (formEvent) => {
    formEvent.preventDefault();
    setShowStates(false, true, false);
    setReset(true);
    updateParent(event, isAgainstOpponent);
  };
  return (
    <form className='form-control' onSubmit={(ev) => handleSubmit(ev)}>
      <div className="row mt-2">
        <RadioButton color='warning' name='points' onChange={handlePointsSelection}
          id='td' text={labelOf('touchdown')} checked={showTD} value={TOUCHDOWN} />
        <RadioButton color='secondary' name='points' onChange={handlePointsSelection}
          id='serie' text={t('ui:addPoints.series')} checked={showSerie} value='Serie' />
        <RadioButton color='secondary' name='points' onChange={handlePointsSelection}
          id='gameEvent' text={t('ui:addPoints.more')} checked={showGameEvent} value='GameEvent' />
      </div>
      {showTD &&
        <Touchdown resetRequested={reset} setResetRequested={setReset} update={setEvent} />
      }
      {showSerie &&
        <Series update={setEvent} />
      }
      {
        showGameEvent &&
        <GameEvent update={setEvent} />
      }
      <div className="row">
        <div className='mt-2 d-grid'>
          <button type='submit' className='btn btn-secondary'>
            {t('ui:addPoints.save')}
          </button>
        </div>
      </div>
    </form>
  );
};

AddPoints.propTypes = {
  onSubmit: PropTypes.func.isRequired,
};

export default AddPoints;
