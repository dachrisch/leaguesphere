import React from 'react';
import {useTranslation} from 'react-i18next';
import PropTypes from 'prop-types';
import {FaInfo, FaUserInjured} from 'react-icons/fa';

const MessageToasterContent = (props) => {
  const {t} = useTranslation();
  return (
    <>
      <div className={`toast-header text-white bg-${props.type}`}>
        { props.isError &&
        <>
          <FaUserInjured className="me-2"/>
          <strong className="me-auto">{t('ui:toast.error')}</strong>
        </>

        }
        { !props.isError &&
        <>
          <FaInfo />
          <strong className="me-auto">{t('ui:toast.information')}</strong>
        </>
        }
        <button type="button" className="btn-close" onClick={props.onClick} aria-label={t('ui:toast.close')}></button>
      </div>
      <div className="toast-body">
        {props.content}
      </div>
    </>
  );
};

MessageToasterContent.propTypes = {
  content: PropTypes.any.isRequired,
  type: PropTypes.string.isRequired,
  onClick: PropTypes.func.isRequired,
  isError: PropTypes.bool,
};

export default MessageToasterContent;
