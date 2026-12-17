import React, {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';

const Timer = ({isOn: timerIsOn, durationInSeconds}) => {
  const {t} = useTranslation();
  const [duration, setDuration] = useState(durationInSeconds);
  const timer = () => setDuration(duration - 1);
  useEffect(() => {
    if (timerIsOn) {
      const id = setInterval(timer, 1000);
      return () => clearInterval(id);
    } else {
      setDuration(durationInSeconds);
    }
  }, [duration, timerIsOn]);
  return (<>
    <div className="row">
      <div className="text-center">
                {t('ui:timer.remaining')}</div>
    </div>
    <div className="row text-center">
      <div className="text-center timer">
        {duration}
      </div>
      <div className="text-center sub-timer">
        {t('ui:timer.seconds')}
      </div>
    </div></>
  );
};

Timer.propTypes = {
  isOn: PropTypes.bool.isRequired,
  durationInSeconds: PropTypes.number.isRequired,
};

export default Timer;
