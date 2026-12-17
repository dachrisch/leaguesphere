
import React, {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {FaCheck, FaStopwatch, FaTimes} from 'react-icons/fa';
import Timer from '../layout/Timer';
import {wireOf} from 'ls-client';

const TIMEOUT = wireOf('timeout');

/**
 * The timeout time as `mm:ss` — the format the backend and Scorecard v2 use.
 * Empty parts count as `0` and every part is padded, so the rendered label and
 * the submitted `input` are the same whether the user types `0` / `1` or
 * `00` / `01`.
 */
export const formatGameTime = (minutes, seconds) =>
  `${(minutes || '0').padStart(2, '0')}:${(seconds || '0').padStart(2, '0')}`;

const Timeout = (props) => {
  const {t} = useTranslation();
  const {teamName = 'TeamName', modId, isSecondHalf, onSubmit: updateParent} = props;
  const [timerIsOn, setTimerIsOn] = useState(false);
  const [gameTimeMinutes, setGameTimeMinutes] = useState('');
  const [gameTimeSeconds, setGameTimeSeconds] = useState('');
  useEffect(() => {
    if (isSecondHalf) {
      setGameTimeSeconds('');
      setGameTimeMinutes('');
    }
  }, [isSecondHalf]);
  const stopTimer = () => {
    setGameTimeSeconds('');
    setGameTimeMinutes('');
    setTimerIsOn(false);
  };
  const handleSubmit = (ev) => {
    ev.preventDefault();
    const modalElement = document.getElementById(`modalId_${modId}`);
    const modal = window.bootstrap.Modal.getInstance(modalElement) || new window.bootstrap.Modal(modalElement);
    modal.hide();
    updateParent({
      team: teamName,
      event: [
        {name: TIMEOUT, input: formatGameTime(gameTimeMinutes, gameTimeSeconds)},
      ],
    });

    setTimerIsOn(false);
  };
  return (
    <div>
      {!gameTimeMinutes &&
        <button type="button"
          onClick={()=>setTimerIsOn(true)}
          className="btn btn-secondary justify-content-center"
          data-bs-toggle="modal"
          data-bs-target={`#modalId_${modId}`}
          data-testid='timeoutButton'>
          <FaStopwatch />
        </button>
      }
      {gameTimeMinutes &&
      <button type="button" className="btn btn-secondary timeout"
        disabled data-testid='timeoutButton'>
        {formatGameTime(gameTimeMinutes, gameTimeSeconds)}
      </button>
      }
      <div className="modal fade"
        id={`modalId_${modId}`}
        data-bs-backdrop="static"
        data-bs-keyboard="false"
        tabIndex="-1">
        <div className="modal-dialog">
          <form className="modal-content" onSubmit={handleSubmit}>
            <div className="modal-header">
              <h5 className="modal-title">{t('ui:timeout.title', {team: teamName})}</h5>
            </div>
            <div className="modal-body">
              <div className="row"><div>{t('ui:timeout.remainingTime')}:</div></div>
              <div className="row mt-2">
                <div className="col">
                  <input type="number"
                    max="19"
                    min="0"
                    className="form-control text-end"
                    placeholder={t('ui:timeout.minutes')}
                    value={gameTimeMinutes}
                    onChange={(ev) => setGameTimeMinutes(ev.target.value)}
                    required />
                </div>
                <div className="col">
                  <input type="number"
                    max="59"
                    min="0"
                    className="form-control"
                    placeholder={t('ui:timeout.seconds')}
                    value={gameTimeSeconds}
                    onChange={(ev) => setGameTimeSeconds(ev.target.value)}
                    required />
                </div>
              </div>
              <hr />
              <Timer isOn={timerIsOn} durationInSeconds={60} />
            </div>
            <div className="modal-footer row">
              <div className="col d-grid">
                <button type="button"
                  onClick={stopTimer}
                  className="btn btn-dark"
                  data-bs-dismiss="modal">
                  {t('ui:common.cancel')}
                  <FaTimes className="ms-3" />
                </button>
              </div>
              <div className="col d-grid">
                <button type="submit"
                  className="btn btn-success">
                  {t('ui:common.done')}
                  <FaCheck className="ms-3" />
                </button>
              </div>
            </div>
          </form>
        </div>
      </div>

    </div>
  );
};

Timeout.propTypes = {
  teamName: PropTypes.string.isRequired,
  modId: PropTypes.string.isRequired,
  isSecondHalf: PropTypes.bool,
  onSubmit: PropTypes.func.isRequired,
};

export default Timeout;
