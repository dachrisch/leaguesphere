
import React, { useState } from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import RadioButton from '../../layout/RadioButton';
import Turnover from './Turnover';
import InputWithNumber from './InputWithNumber';
import {labelOf, wireOf} from 'ls-client';

const TURNOVER = wireOf('turnover');
const INTERCEPTION = wireOf('interception');
const FIRST_DOWN = wireOf('first_down');

const Series = (props) => {
  const {t} = useTranslation();
  const { update } = props;
  const SERIES_GROUP_NAME = 'series';
  const [showSafety, setShowSafety] = useState(false);
  const [showGameTime, setShowGameTime] = useState(false);
  const [showPenalty, setShowPenalty] = useState(true);
  const handleGameEventSelection = (value) => {
    switch (value) {
      case INTERCEPTION:
        setShowStates(false, true, false);
        break;
      case TURNOVER:
        setShowStates(true, false, false);
        break;
      default:
        setShowStates(false, false, true);
        break;
    }
  };
  const setShowStates = (turnover, gameTime, penalty) => {
    setShowSafety(turnover);
    setShowGameTime(gameTime);
    setShowPenalty(penalty);
  };
  return (
    <div>
      <div className="row mt-2">
        <RadioButton color='secondary' name={SERIES_GROUP_NAME} onChange={handleGameEventSelection}
          id='turnover' text={labelOf('turnover')} checked={showSafety} value={TURNOVER} />
        <RadioButton color='secondary' name={SERIES_GROUP_NAME} onChange={handleGameEventSelection}
          id='interception' text={t('ui:series.interception')} checked={showGameTime} value={INTERCEPTION} />
        <RadioButton color='secondary' name={SERIES_GROUP_NAME} onChange={handleGameEventSelection}
          id='firstdown' text={t('ui:series.firstDown')} checked={showPenalty} value='FirstDown' />
      </div>
      {
        showSafety &&
        <Turnover update={update} />
      }
      {showGameTime &&
        <InputWithNumber update={update} label={INTERCEPTION} isOpponentAction={true} />
      }
      {showPenalty &&
        <InputWithNumber update={update} label={FIRST_DOWN} isOpponentAction={false} />
      }
    </div>
  );
};

Series.propTypes = {
  update: PropTypes.func.isRequired,
};

export default Series;
