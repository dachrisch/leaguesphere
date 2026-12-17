
import React, {useState} from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {digitsOnly} from '../../../util/sanitize';

const InputWithNumber = (props) => {
  const {t} = useTranslation();
  const {update, label, isOpponentAction, isRequired=false} = props;
  const [playerNumber, setPlayerNumber] = useState('');

  update({
    event: [{name: label, player: playerNumber}],
  }, isOpponentAction);
  return (
    <>
      <div>
        <div className='mt-2' style={{position: 'relative'}}>
          <div className='input-group'>
            <div className='input-group-text'>
            #
            </div>
            <input
              type='text'
              inputMode='numeric'
              pattern='[0-9]*'
              className='form-control'
              placeholder={isRequired ? t('ui:inputWithNumber.jersey', {label}) : t('ui:inputWithNumber.optional', {label})}
              aria-label={t('ui:inputWithNumber.numberAria')}
              onChange={(ev) => setPlayerNumber(digitsOnly(ev.target.value))}
              value={playerNumber}
              required={isRequired}
            />
          </div>
        </div>
      </div>
    </>
  );
};

InputWithNumber.propTypes = {
  update: PropTypes.func.isRequired,
  label: PropTypes.string.isRequired,
  isOpponentAction: PropTypes.bool.isRequired,
  isRequired: PropTypes.bool,
};

export default InputWithNumber;
