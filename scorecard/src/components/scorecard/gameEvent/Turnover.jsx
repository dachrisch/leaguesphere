import React from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {wireOf} from 'ls-client';

const TURNOVER = wireOf('turnover');

const Turnover = (props) => {
  const {t} = useTranslation();
  const {update} = props;
  update({
    event: [
      {name: TURNOVER},
    ],
  });
  return (
    <div className="row">
      <div className="mt-2 text-center">
      {t('ui:turnover.hint')}</div>
    </div>
  );
};

Turnover.propTypes = {
  update: PropTypes.func.isRequired,
};

export default Turnover;
