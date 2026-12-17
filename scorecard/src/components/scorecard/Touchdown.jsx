
import React, {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {wireOf} from 'ls-client';
import {digitsOnly} from '../../util/sanitize';

const TOUCHDOWN = wireOf('touchdown');
const PAT1 = wireOf('pat1');
const PAT2 = wireOf('pat2');

 
const Touchdown = (props) => {
  const {t} = useTranslation();
  const {resetRequested, setResetRequested, update} = props;
  const [tdInput, setTdInput] = useState('');
  const [patInput, setPatInput] = useState('');
  const [patRadio, setPatRadio] = useState(PAT1);
  const [pat1Selected, setPat1Selected] = useState(true);
  useEffect(() => {
    if (resetRequested) {
      setTdInput('');
      setPatInput('');
      setPatRadio(PAT1);
      setPat1Selected(true);
      setResetRequested(false);
    }
  }, [resetRequested]);

  update({
    event: [
      {name: TOUCHDOWN, player: tdInput},
      {name: patRadio, player: patInput},
    ],
  });
  return (
    <><div className="input-group mt-2">
      <div className="input-group-text" id="btnGroupAddon">#TD&nbsp;</div>
      <input type="text" inputMode="numeric" pattern="[0-9]*"
        className="form-control" placeholder={t('ui:touchdown.jerseyTD')}
        aria-label={t('ui:touchdown.numberAria')} aria-describedby="btnGroupAddon"
        onChange={(ev) => setTdInput(digitsOnly(ev.target.value))} required
        value={tdInput} />
    </div>
    <div className="row mt-1" role="toolbar" aria-label={t('ui:touchdown.patbarAria')}>
      <div className="col-9">
        <div className="input-group">
          <div className="input-group-text" id="btnGroupAddon">#PAT</div>
          <input type="text" inputMode="numeric" pattern="[0-9]*"
            className="form-control" placeholder={t('ui:touchdown.jerseyPAT')}
            aria-label={t('ui:touchdown.patNumberAria')} aria-describedby="btnGroupAddon"
            onChange={(ev) => setPatInput(digitsOnly(ev.target.value))}
            value={patInput} />
        </div>
      </div>
      <div className="col-3 d-grid">
        <div className="btn-group" role="group" aria-label={t('ui:touchdown.patGroupAria')}>
          <input type="radio" id='pat1' name="pat" className="btn-check"
            onChange={(ev) => {
              setPatRadio(ev.target.value); setPat1Selected(!pat1Selected);
            }}
            defaultValue={PAT1} checked={pat1Selected} />
          <label className="btn btn-outline-warning" htmlFor='pat1'>1</label>
          <input type="radio" id='pat2' name="pat"
            className="btn-check" defaultValue={PAT2} checked={!pat1Selected}
            onChange={(ev) => {
              setPatRadio(ev.target.value); setPat1Selected(!pat1Selected);
            }}/>
          <label className="btn btn-outline-warning" htmlFor='pat2'>2</label>
        </div>
      </div>
    </div>
    </>
  );
};

Touchdown.propTypes = {
  update: PropTypes.func.isRequired,
  resetRequested: PropTypes.bool.isRequired,
  setResetRequested: PropTypes.func.isRequired,
};

export default Touchdown;
