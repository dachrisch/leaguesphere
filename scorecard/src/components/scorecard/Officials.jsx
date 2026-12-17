
import React, {useEffect, useState} from 'react';
import {getI18n, useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {connect, useDispatch} from 'react-redux';
import {FaArrowLeft, FaArrowRight} from 'react-icons/fa';
import {Navigate} from 'react-router-dom';
import {DETAILS_URL} from '../common/urls';
import {GameSetup, Official} from '../../actions/objects';
import {
  saveGameSetup,
  saveOfficials} from '../../actions/gamesetup';
import {getGameLog, updateTeamInPossession} from '../../actions/games';
import {searchForOfficials} from '../../actions/officials';
import RadioButton from '../layout/RadioButton';
import InputDropdown from '../layout/InputDropdown';
import {OFFICIALS_SEARCH_FOR_OFFICIALS} from '../../actions/types';
import { trackEvent } from '../../trackEvent';

const formatDate = (isoDate) => isoDate.split('-').reverse().join('.');

const tr = (key, values) => {
  const i18n = getI18n();
  return i18n ? i18n.t(key, values) : key; // pragma: no branch -- i18n is initialized before any render
};

export const toItem = (entry) => {
  const item = {
    text: `${entry.first_name} ${entry.last_name}`,
    subtext: entry.team,
    id: entry.id,
  };
  if (entry.license === undefined) {
    return item;
  }
  if (!entry.license) {
    return {
      ...item, licenseLabel: tr('ui:officials.noLicense'), licenseExpired: false,
      licenseValid: false,
    };
  }
  if (entry.is_valid) {
    return {
      ...item, licenseLabel: entry.license, licenseExpired: false,
      licenseValid: true,
    };
  }
  return {
    ...item,
    licenseLabel: tr('ui:officials.licenseExpired', {
      license: entry.license,
      date: formatDate(entry.valid_until),
    }),
    licenseExpired: true,
    licenseValid: false,
  };
};

export const Officials = (props) => {
  const {t} = useTranslation();
  const selectedGame = props.selectedGame;
  const [isSuccessfulSubmitted, setIsSuccessfulSubmitted] = useState(false);
  const [scJudgeInit, setScJudgeInit] = useState({text: '', id: null});
  const [refereeInit, setRefereeInit] = useState({text: '', id: null});
  const [downJudgeInit, setDownJudgeInit] = useState({text: '', id: null});
  const [fieldJudgeInit, setFieldJudgeInit] = useState({text: '', id: null});
  const [sideJudgeInit, setSideJudgeInit] = useState({text: '', id: null});
  const [ct, setCt] = useState();
  const [fhPossession, setFhPossession] = useState('');
  const [direction, setDirection] = useState('');
  const [teamOfficials, setTeamOfficials] = useState([]);
  const [referee, setReferee] = useState({text: '', id: null});
  const [scJudge, setScJudge] = useState({text: '', id: null});
  const [downJudge, setDownJudge] = useState({text: '', id: null});
  const [fieldJudge, setFieldJudge] = useState({text: '', id: null});
  const [sideJudge, setSideJudge] = useState({text: '', id: null});
  const dispatch = useDispatch();

  useEffect(() => {
    setTeamOfficials((props.teamOfficials).map((entry) => {
      return toItem(entry);
    }));
  }, [JSON.stringify(props.teamOfficials)]);

  // load setup officials
  useEffect(() => {
    if (props.gameSetupOfficials.length > 0) {
      props.gameSetupOfficials.forEach((item) => {
        switch (item.position) {
          case Official.REFEREE:
            setRefereeInit({text: item.name, id: item.official});
            break;
          case Official.SCORECARD_JUDGE:
            setScJudgeInit({text: item.name, id: item.official});
            break;
          case Official.DOWN_JUDGE:
            setDownJudgeInit({text: item.name, id: item.official});
            break;
          case Official.FIELD_JUDGE:
            setFieldJudgeInit({text: item.name, id: item.official});
            break;
          case Official.SIDE_JUDGE:
            setSideJudgeInit({text: item.name, id: item.official});
            break;
          default:
            break;
        }
      });
    }
  }, [JSON.stringify(props.gameSetupOfficials)]);

  // game setup
  useEffect(() => {
    setCt(props.gameSetup.ctResult);
    setDirection(props.gameSetup.direction);
    setFhPossession(props.gameSetup.fhPossession);
  }, [JSON.stringify(props.gameSetup)]);

  // load search officials
  useEffect(() => {
    const teamOffi = (props.teamOfficials).map((entry) => {
      return toItem(entry);
    });
    const searchOffi = (props.searchOfficialsResult).map((entry) => {
      return toItem(entry);
    });
    const allOfficials = [...searchOffi, ...teamOffi];
    const filteredOfficials = allOfficials.filter((item) => {
      switch (item.id) {
        case scJudge.id:
        case referee.id:
        case downJudge.id:
        case fieldJudge.id:
        case sideJudge.id:
          return false;
        default:
          return true;
      }
    });
    setTeamOfficials(filteredOfficials);
  }, [JSON.stringify(props.searchOfficialsResult)]);


  // filter team officials
  useEffect(() => {
    const teamOffi = (props.teamOfficials).map((entry) => {
      return toItem(entry);
    });
    const searchOffi = (props.searchOfficialsResult).map((entry) => {
      return toItem(entry);
    });
    const allOfficials = [...searchOffi, ...teamOffi];
    const filteredOfficials = allOfficials.filter((item) => {
      switch (item.id) {
        case scJudge.id:
        case referee.id:
        case downJudge.id:
        case fieldJudge.id:
        case sideJudge.id:
          return false;
        default:
          return true;
      }
    });
    setTeamOfficials(filteredOfficials);
  }, [scJudge, referee, downJudge, fieldJudge, sideJudge]);

  const searchForOfficials = (name) => {
    props.searchForOfficials(selectedGame.officialsId, name, selectedGame.id);
  };
  const handleSubmit = (event) => {
    event.preventDefault();
    const gameSetup = new GameSetup(
        selectedGame.id,
        ct,
        fhPossession,
        direction,
    );
    const officials = [];
    officials.push({name: referee.text, position: Official.REFEREE, official: referee.id});
    officials.push({name: scJudge.text, position: Official.SCORECARD_JUDGE, official: scJudge.id});
    officials.push({name: downJudge.text, position: Official.DOWN_JUDGE, official: downJudge.id});
    officials.push({name: fieldJudge.text, position: Official.FIELD_JUDGE, official: fieldJudge.id});
    officials.push({name: sideJudge.text, position: Official.SIDE_JUDGE, official: sideJudge.id});
    trackEvent('game_started', {
      game_id: selectedGame.id,
      home_team: selectedGame.home,
      away_team: selectedGame.away,
      first_possession: fhPossession,
      coin_toss_result: ct,
    });
    props.saveGameSetup(selectedGame.id, gameSetup);
    props.saveOfficials(selectedGame.id, officials);
    props.updateTeamInPossession(selectedGame.id, fhPossession);
    props.getGameLog(selectedGame.id);
    setIsSuccessfulSubmitted(true);
  };
  if (isSuccessfulSubmitted) {
    const startId = fhPossession == selectedGame.away ? selectedGame.id_away : selectedGame.id_home;
    return <Navigate to={`${DETAILS_URL}?start=${startId}`} />;
  }
  if (props.teamOfficialsLoading) {
    return <div className="container text-center mt-5"><div className="spinner-border" role="status"><span className="visually-hidden">{t('ui:officials.loading')}</span></div></div>;
  }
  if (props.teamOfficialsError) {
    return <div className="container mt-3"><div className="alert alert-danger">{t('ui:officials.loadError')}</div></div>;
  }
  const identified = [referee, downJudge, fieldJudge, sideJudge]
      .filter((official) => official.id !== null);
  const identifiedCount = identified.length;
  // officials restored from a saved setup carry no license info themselves
  const hasValidLicense = (official) => official.licenseValid ??
    props.teamOfficials.find((entry) => entry.id === official.id)?.is_valid;
  const validLicenseCount = identified.filter(hasValidLicense).length;
  const summaryVariant = identifiedCount === 4 ?
    'success' : identifiedCount === 0 ? 'danger' : 'warning';
  const resetOfficialsSearch = () => {
    dispatch({
      type: OFFICIALS_SEARCH_FOR_OFFICIALS,
      payload: [],
    });
  };
  return (
    <div className="container">
      <div className='text-muted fs6'>
      {t('ui:officials.gameContext', {
        field: selectedGame.field,
        time: selectedGame.scheduled.slice(0, -3),
        standing: selectedGame.standing,
      })}
      </div>
      <h4 className="mt-2">
        {selectedGame.home} vs {selectedGame.away}
      </h4>
      <form onSubmit={handleSubmit}>
        <InputDropdown
          id='scJudgeName'
          setSelectedIndex={setScJudge}
          placeholderText={t('ui:officials.placeholderScorecardJudge')}
          focus={true}
          onSelected={resetOfficialsSearch}
          initValues={scJudgeInit}
          searchForText={searchForOfficials}
          items={teamOfficials}/>
        <InputDropdown
          id='referee'
          setSelectedIndex={setReferee}
          placeholderText={t('ui:officials.placeholderReferee')}
          onSelected={resetOfficialsSearch}
          searchForText={searchForOfficials}
          initValues={refereeInit}
          items={teamOfficials}/>
        <InputDropdown
          id='downJudge'
          setSelectedIndex={setDownJudge}
          placeholderText={t('ui:officials.placeholderDownJudge')}
          onSelected={resetOfficialsSearch}
          searchForText={searchForOfficials}
          initValues={downJudgeInit}
          items={teamOfficials}/>
        <InputDropdown
          id='fieldJudge'
          setSelectedIndex={setFieldJudge}
          placeholderText={t('ui:officials.placeholderFieldJudge')}
          onSelected={resetOfficialsSearch}
          searchForText={searchForOfficials}
          initValues={fieldJudgeInit}
          items={teamOfficials}/>
        <InputDropdown
          id='sideJudge'
          setSelectedIndex={setSideJudge}
          placeholderText={t('ui:officials.placeholderSideJudge')}
          onSelected={resetOfficialsSearch}
          searchForText={searchForOfficials}
          initValues={sideJudgeInit}
          items={teamOfficials}/>
        <div className="row mt-3">
          <div>
            {t('ui:officials.coinTossHas')}{' '}
            <span className="fw-bold" data-testid="ctTeam">
              {selectedGame.away}
            </span>
          </div>
        </div>
        <div className="row mt-3">
          <RadioButton
            id="ctWon"
            name="coinToss"
            color="secondary"
            onChange={setCt}
            text={t('ui:officials.won')}
            value="Gewonnen"
            checked={ct == 'Gewonnen'}
          />
          <RadioButton
            id="ctLost"
            name="coinToss"
            color="secondary"
            onChange={setCt}
            text={t('ui:officials.lost')}
            value="Verloren"
            checked={ct == 'Verloren'}
          />
        </div>
        <div className="row mt-3">
          <div>{t('ui:officials.firstHalfPossession')}</div>
        </div>
        <div className="row mt-3">
          <RadioButton
            id="possessionHome"
            name="fhPossesion"
            color="secondary"
            onChange={setFhPossession}
            text={selectedGame.home}
            checked={fhPossession == selectedGame.home}
          />
          <RadioButton
            id="possessionAway"
            name="fhPossesion"
            color="secondary"
            onChange={setFhPossession}
            text={selectedGame.away}
            checked={fhPossession == selectedGame.away}
          />
        </div>

        <div className="row mt-3">
          <div>{t('ui:officials.firstHalfDirection')}</div>
        </div>
        <div className="row mt-3">
          <RadioButton
            id="directionLeft"
            name="direction"
            color="secondary"
            onChange={setDirection}
            text={<FaArrowLeft title={t('ui:officials.directionLeft')} />}
            value="directionLeft"
            checked={direction == 'directionLeft'}
          />
          <RadioButton
            id="directionRight"
            name="direction"
            color="secondary"
            onChange={setDirection}
            text={<FaArrowRight title={t('ui:officials.directionRight')} />}
            value="directionRight"
            checked={direction == 'directionRight'}
          />
        </div>

        <div
          className={`alert alert-${summaryVariant} mt-3 mb-0`}
          data-testid="officialsSummary">
          {t('ui:officials.identified', {count: identifiedCount})}
          <br />
          {t('ui:officials.validLicenses', {valid: validLicenseCount, count: identifiedCount})}
        </div>
        <div className="d-grid mt-3">
          <button className="btn btn-primary" type="submit">
            {t('ui:officials.startGame')}
          </button>
        </div>
      </form>
    </div>
  );
};

Officials.propTypes = {
  selectedGame: PropTypes.object.isRequired,
  gameSetupOfficials: PropTypes.array.isRequired,
  gameSetup: PropTypes.object.isRequired,
  saveGameSetup: PropTypes.func.isRequired,
  saveOfficials: PropTypes.func.isRequired,
  searchForOfficials: PropTypes.func.isRequired,
  searchOfficialsResult: PropTypes.array.isRequired,
  teamOfficials: PropTypes.array,
  teamOfficialsLoading: PropTypes.bool,
  teamOfficialsError: PropTypes.object,
  getGameLog: PropTypes.func.isRequired,
  updateTeamInPossession: PropTypes.func.isRequired,
};

const mapStateToProps = (state) => ({
  selectedGame: state.gamesReducer.selectedGame,
  gameSetupOfficials: state.gamesReducer.gameSetupOfficials,
  gameSetup: state.gamesReducer.gameSetup,
  searchOfficialsResult: state.officialsReducer.searchOfficialsResult,
  teamOfficials: state.officialsReducer.teamOfficials,
  teamOfficialsLoading: state.officialsReducer.teamOfficialsLoading,
  teamOfficialsError: state.officialsReducer.teamOfficialsError,
});

export default connect(mapStateToProps,
    {getGameLog,
      saveGameSetup,
      saveOfficials,
      searchForOfficials,
      updateTeamInPossession})(Officials);
