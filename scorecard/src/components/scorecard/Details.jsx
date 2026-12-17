
import React, {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {connect} from 'react-redux';
import RadioButton from '../layout/RadioButton';
import GameLog from './GameLog';
import AddPoints from './AddPoints';
import {Navigate, useSearchParams} from 'react-router-dom';
import {createLogEntry, halftime, updateTeamInPossession} from '../../actions/games';
import Halftime from './Halftime';
import {FINALIZE_URL} from '../common/urls';
import ModalDeleteEntry from './ModalDeleteEntry';
import {FaTrash} from 'react-icons/fa';
import { trackEvent } from '../../trackEvent';
import {wireOf} from 'ls-client';

// Rows that leave the ball with the team in possession.
const PENALTY = wireOf('penalty');
const CLOCK = wireOf('clock');
const FIRST_DOWN = wireOf('first_down');

const Details = (props) => {
  const {t} = useTranslation();
  const gameLog = props.gameLog;
  const [displayBothTeamLogs, setDisplaybothTeamLogs] = useState(false);
  const [showHomeLog, setShowHomeLog] = useState(true);
  const [teamInPossession, setTeamInPossession] = useState(gameLog.home.name);
  const [half, setHalf] = useState(1);
  const [isFinal, setIsFinal] = useState(false);
  const [searchParams] = useSearchParams();
  useEffect(() => {
    const startingTeamId = searchParams.get('start');
    if (startingTeamId) {
      const isHome = String(startingTeamId) == String(gameLog.home.id);
      setTeamInPossession(isHome ? gameLog.home.name : gameLog.away.name);
      setShowHomeLog(isHome);
      setHalf(gameLog.isFirstHalf ? 1 : 2);
    }
  }, [gameLog.home.name]);
  const teamIdFor = (teamName) =>
    teamName == gameLog.home.name ? gameLog.home.id : gameLog.away.id;
  const handleSwitch = () => {
    setDisplaybothTeamLogs(!displayBothTeamLogs);
  };
  const handleHalftime = (isFirstHalfOver, teamName) => {
    if (isFirstHalfOver) {
      setHalf(2);
      teamName == gameLog.home.name ? setShowHomeLog(true) : setShowHomeLog(false);
      setTeamInPossession(teamName);
      props.halftime(gameLog.gameId, {});
      props.updateTeamInPossession(gameLog.gameId, teamName);
      trackEvent('second_half_started', {
        game_id: gameLog.gameId,
        home_score: gameLog.home.score,
        away_score: gameLog.away.score,
      });
    } else {
      setIsFinal(true);
    }
  };
  const updateTeam = (teamName) => {
    trackEvent('team_switched', {
      game_id: gameLog.gameId,
      team_name: teamName,
      half: half,
    });
    setTeamInPossession(teamName);
  };
  const createLogEntry = (event, isAgainstOpponent=false) => {
    let nextTeamInPossession = null;
    switch (event.event[0].name) {
      case PENALTY:
      case CLOCK:
      case FIRST_DOWN:
        nextTeamInPossession = teamInPossession;
        break;
      default:
        nextTeamInPossession = getOppositeTeam();
    }
    if (isAgainstOpponent) {
      const opponentTeam = teamInPossession == gameLog.home.name ? gameLog.away.name : gameLog.home.name;
      props.createLogEntry({'team': teamIdFor(opponentTeam), 'gameId': gameLog.gameId, 'half': half, ...event});
    } else {
      props.createLogEntry({'team': teamIdFor(teamInPossession), 'gameId': gameLog.gameId, 'half': half, ...event});
    }
    props.updateTeamInPossession(gameLog.gameId, nextTeamInPossession);
    setTeamInPossession(nextTeamInPossession);
    setShowHomeLog(nextTeamInPossession == gameLog.home.name);
  };
  if (isFinal) {
    return <Navigate to={FINALIZE_URL} />;
  }
  const getOppositeTeam = () => {
    return teamInPossession == gameLog.home.name ? gameLog.away.name : gameLog.home.name;
  };
  return (
    <div className='container'>
      <div className='row'>
        <div className='col-6'>
          <RadioButton
            id='home'
            name='teamName'
            onChange={(teamName) => {
              updateTeam(teamName);
              setShowHomeLog(true);
            }}
            value={gameLog.home.name}
            checked={teamInPossession == gameLog.home.name}
            text={
              <>
                {gameLog.home.name}{' '}
                <span
                  className='badge bg-warning'
                  style={{
                    marginLeft: '15px',
                    width: '45px',
                    fontSize: '15px',
                  }}
                >
                  {gameLog.home.score}
                </span>
              </>
            }
          />
        </div>
        <div className='col-6'>
          <RadioButton
            id='away'
            name='teamName'
            onChange={(teamName) => {
              updateTeam(teamName);
              setShowHomeLog(false);
            }}
            value={gameLog.away.name}
            checked={teamInPossession == gameLog.away.name}
            text={
              <>
                <span
                  className='badge bg-warning'
                  style={{
                    marginRight: '15px',
                    width: '45px',
                    fontSize: '15px',
                  }}
                >
                  {gameLog.away.score}
                </span>{' '}
                {gameLog.away.name}
              </>
            }
          />
        </div>
      </div>
      <AddPoints onSubmit={createLogEntry} />
      <Halftime {...props} gameLog={gameLog} isFirstHalf={gameLog.isFirstHalf && half == 1} onSubmit={handleHalftime} />
      <div className="row mt-3 text-secondary">
        { (displayBothTeamLogs || showHomeLog) &&
        <div className="col text-center">{t('ui:details.homeEntries')}</div>}
        { (displayBothTeamLogs || !showHomeLog) &&
        <div className="col text-center">{t('ui:details.awayEntries')}</div>}
      </div>
      { !gameLog.isFirstHalf &&
      <GameLog {...props} homeHalf={gameLog.home.secondhalf} awayHalf={gameLog.away.secondhalf}
        isFirstHalf={false} displayHome={showHomeLog} displayBothTeams={displayBothTeamLogs}/>}
      <GameLog {...props} homeHalf={gameLog.home.firsthalf} awayHalf={gameLog.away.firsthalf}
        isFirstHalf={true} displayHome={showHomeLog} displayBothTeams={displayBothTeamLogs}/>
      <div className="form-check">
        <input className={`form-check-input ${displayBothTeamLogs ? 'uncheck' : ''}`}
          onChange={() => handleSwitch()}
          type="checkbox"
          id="formCheck"
          value=""
          checked />
        <label className="form-check-label" htmlFor="formCheck">{t('ui:details.showCurrentTeam')}</label>
      </div>
      <div className="row mt-2">
        <div className="col fw-light"><FaTrash className="me-1"/> {t('ui:details.deleteHint')}</div>
      </div>
      <ModalDeleteEntry {...props} test='someText' />
    </div>
  );
};

Details.propTypes = {
  gameLog: PropTypes.object,
  createLogEntry: PropTypes.func.isRequired,
  halftime: PropTypes.func.isRequired,
  updateTeamInPossession: PropTypes.func.isRequired,
};

const mapStateToProps = (state) => ({
  gameLog: state.gamesReducer.gameLog,
});

export default connect(mapStateToProps, {createLogEntry, halftime, updateTeamInPossession})(Details);
