import React from 'react';
import PropTypes from 'prop-types';
import {FaInfinity} from 'react-icons/fa';
import {GiCancel} from 'react-icons/gi';
import { useTranslation } from 'react-i18next';

const DisplayAllTicks = (props) => {
  const { t } = useTranslation();
  const {loadAllTicks, setLoadAllTicks} = props;
  return (
    <div onClick={() => setLoadAllTicks(!loadAllTicks)}>
      { loadAllTicks &&
        <GiCancel title={t('ui:v1.showLastTicks')} />
      }
      {!loadAllTicks &&
      <>
        <FaInfinity title={t('ui:v1.showAllTicks')} /><br/>
      </>
      }

    </div>
  );
};

DisplayAllTicks.propTypes = {
  loadAllTicks: PropTypes.bool.isRequired,
  setLoadAllTicks: PropTypes.func.isRequired,
};

export default DisplayAllTicks;
