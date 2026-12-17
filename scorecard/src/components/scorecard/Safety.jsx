
import React, {useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {digitsOnly} from '../../util/sanitize';
import {wireOf} from 'ls-client';

const SAFETY_1 = wireOf('safety1');
const SAFETY_2 = wireOf('safety2');

const Safety = (props) => {
  const {t} = useTranslation();
  const {update} = props;
  const [pointsInput, setPointsInput] = useState('');
  const [pointsRadio, setPointsRadio] = useState(SAFETY_2);
  const [twoPointsSelected, setTwoPointsSelected] = useState(true);

  update({
    event: [{name: pointsRadio, player: pointsInput}],
  }, true);

  return (
    <>
      <div className='row mt-2'>
        <div className='col text-muted text-center'>
          {t('ui:safety.opponentGetsPoints')}
        </div>
      </div>
      <div className='row' role='toolbar' aria-label={t('ui:safety.pointsbarAria')}>
        <div className='col-9'>
          <div className='input-group'>
            <div className='input-group-text' id='btnGroupAddon'>
              #
            </div>
            <input
              type='text'
              inputMode='numeric'
              pattern='[0-9]*'
              className='form-control'
              placeholder={t('ui:common.jerseyNumber')}
              aria-label={t('ui:safety.numberAria')}
              aria-describedby='btnGroupAddon'
              onChange={(ev) => setPointsInput(digitsOnly(ev.target.value))}
              required
              value={pointsInput}
            />
          </div>
        </div>
        <div className='col-3 d-grid'>
          <div className='btn-group' role='group' aria-label={t('ui:safety.pointsGroupAria')}>
            <input
              type='radio'
              id='point1'
              name='Safety'
              className='btn-check'
              onChange={(ev) => {
                setPointsRadio(ev.target.value);
                setTwoPointsSelected(!twoPointsSelected);
              }}
              defaultValue={SAFETY_1}
              checked={!twoPointsSelected}
            />
            <label className='btn btn-outline-warning' htmlFor='point1'>
              1
            </label>
            <input
              type='radio'
              id='point2'
              name='Safety'
              className='btn-check'
              defaultValue={SAFETY_2}
              checked={twoPointsSelected}
              onChange={(ev) => {
                setPointsRadio(ev.target.value);
                setTwoPointsSelected(!twoPointsSelected);
              }}
            />
            <label className='btn btn-outline-warning' htmlFor='point2'>
              2
            </label>
          </div>
        </div>
      </div>
    </>
  );
};

Safety.propTypes = {
  update: PropTypes.func.isRequired,
};

export default Safety;
