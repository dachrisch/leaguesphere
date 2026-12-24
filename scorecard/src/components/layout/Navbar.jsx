import React, {useEffect, useRef, useState} from 'react';
import {useTranslation} from 'react-i18next';
import {Link} from 'react-router-dom';
import {connect} from 'react-redux';
import PropTypes from 'prop-types';
import {BiHelpCircle, BiSearch} from 'react-icons/bi';

import {LanguageSelector} from 'ls-i18n';

import {logoutUser} from '../../actions/auth';
import {LOGIN_URL} from '../common/urls';
import {BRAND_ASSETS, BRAND_COLORS} from '../../brand';

const LIVE_STATUSES = ['gestartet', '1. halbzeit', '2. halbzeit'];

const isLiveGame = (game) =>
  LIVE_STATUSES.includes(String(game.status).trim().toLowerCase());

const brandStyles = {
  '--ls-navy': BRAND_COLORS.navy,
  '--ls-orange': BRAND_COLORS.orange,
  '--ls-cream': BRAND_COLORS.cream,
  '--ls-coral': BRAND_COLORS.coral,
  '--ls-muted': BRAND_COLORS.muted,
  '--ls-line': BRAND_COLORS.line,
};

export const Navbar = ({
  auth,
  logoutUser,
  games = [],
  requestCount = 0,
}) => {
  const {t} = useTranslation();
  const {isAuthenticated, user} = auth;
  const [accountOpen, setAccountOpen] = useState(false);
  const accountRef = useRef(null);
  const accountTriggerRef = useRef(null);

  useEffect(() => {
    if (!accountOpen) {
      return undefined;
    }
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setAccountOpen(false);
        accountTriggerRef.current.focus();
      }
    };
    const onPointerDown = (event) => {
      if (!accountRef.current.contains(event.target)) {
        setAccountOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('pointerdown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('pointerdown', onPointerDown);
    };
  }, [accountOpen]);

  const liveCount = games.filter(isLiveGame).length;
  const initials = isAuthenticated
    ? user.username.slice(0, 2).toUpperCase()
    : '';
  const accountLabel = requestCount > 0
    ? t('ui:navbar.accountWithRequests', {count: requestCount})
    : t('ui:navbar.account');

  const handleLogout = () => {
    setAccountOpen(false);
    logoutUser();
  };

  return (
    <header className='ls-app-header' style={brandStyles}>
      <div className='ls-app-bar'>
        <a
          className='ls-app-brand'
          href='/'
          aria-label={t('ui:navbar.brandHome')}
        >
          <img
            alt=''
            className='ls-app-brand__mark'
            src={BRAND_ASSETS.markOnDark}
          />
          <img
            alt=''
            className='ls-app-brand__word'
            src={BRAND_ASSETS.wordmarkLight}
          />
        </a>
        <div aria-hidden='true' className='ls-app-bar__spacer' />
        {liveCount > 0 && (
          <a
            aria-label={t('ui:navbar.liveTickerOpen', {count: liveCount})}
            className='ls-app-ticker'
            href='/liveticker/'
          >
            <span aria-hidden='true' className='ls-app-ticker__dot' />
            <span className='ls-app-ticker__word'>
              {t('ui:navbar.live')}
            </span>
            <span aria-hidden='true' className='ls-app-ticker__sep'>
              ·
            </span>
            <span className='ls-app-ticker__count'>{liveCount}</span>
          </a>
        )}
        <a
          className='ls-app-icon-btn'
          href='/?search=1'
          aria-label={t('ui:navbar.search')}
          title={t('ui:navbar.search')}
        >
          <BiSearch aria-hidden='true' />
        </a>
        <a
          className='ls-app-icon-btn'
          href='/help/'
          aria-label={t('ui:navbar.help')}
          title={t('ui:navbar.help')}
        >
          <BiHelpCircle aria-hidden='true' />
        </a>
        {isAuthenticated ? (
          <div className='ls-app-account' ref={accountRef}>
            <button
              aria-controls='scorecard-account-menu'
              aria-expanded={accountOpen}
              aria-haspopup='dialog'
              aria-label={accountLabel}
              className='ls-app-avatar'
              onClick={() => setAccountOpen((current) => !current)}
              ref={accountTriggerRef}
              type='button'
            >
              <span aria-hidden='true' className='ls-app-avatar__initials'>
                {initials}
              </span>
              {requestCount > 0 && (
                <span aria-hidden='true' className='ls-app-avatar__badge'>
                  {requestCount}
                </span>
              )}
            </button>
            {accountOpen && (
              <div
                aria-label={t('ui:navbar.account')}
                className='ls-app-account__menu'
                id='scorecard-account-menu'
                role='dialog'
              >
                <p className='ls-app-account__name'>{user.username}</p>
                <a className='ls-app-account__item' href='/access/my/'>
                  {t('ui:navbar.myAccesses')}
                </a>
                <a className='ls-app-account__item' href='/access/inbox/'>
                  {t('ui:navbar.requests')}
                </a>
                <div className='ls-app-account__language'>
                  <LanguageSelector />
                </div>
                <button
                  className='ls-app-account__item ls-app-account__logout'
                  onClick={handleLogout}
                  type='button'
                >
                  {t('ui:navbar.logout')}
                </button>
              </div>
            )}
          </div>
        ) : (
          <Link className='ls-app-signin' to={LOGIN_URL}>
            {t('ui:navbar.login')}
          </Link>
        )}
      </div>
    </header>
  );
};

Navbar.propTypes = {
  auth: PropTypes.shape({
    isAuthenticated: PropTypes.bool,
    user: PropTypes.shape({
      username: PropTypes.string.isRequired,
    }),
  }).isRequired,
  logoutUser: PropTypes.func.isRequired,
  games: PropTypes.arrayOf(PropTypes.object),
  requestCount: PropTypes.number,
};

const mapStateToProps = (state) => ({
  auth: state.authReducer,
  games: state.gamesReducer.games,
});

export default connect(mapStateToProps, {logoutUser})(Navbar);
