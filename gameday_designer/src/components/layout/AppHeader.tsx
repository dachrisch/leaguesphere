import React from 'react';
import { Button } from 'react-bootstrap';
import { useNavigate, useLocation } from 'react-router-dom';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import LanguageSelector from '../LanguageSelector';
import FlowToolbar from '../FlowToolbar';
import { useGamedayContext } from '../../context/GamedayContext';
import { useCurrentUser } from '../../hooks/useCurrentUser';
import { BRAND, BRAND_ASSETS } from '../../brand';
import './AppHeader.css';

interface HeaderStyle extends React.CSSProperties {
  '--gd-navy': string;
  '--gd-orange': string;
  '--gd-cream': string;
  '--gd-coral': string;
}

const headerStyle: HeaderStyle = {
  '--gd-navy': BRAND.navy,
  '--gd-orange': BRAND.orange,
  '--gd-cream': BRAND.cream,
  '--gd-coral': BRAND.coral,
};

const initialsFor = (username: string): string => username.slice(0, 2).toUpperCase();

/**
 * Global App Header for Gameday Designer (option D).
 *
 * The navy brand bar holds the LeagueSphere brand, search entry point, help
 * and account state. The designer's own controls (back, title, tour, templates,
 * flow toolbar and language) live in a separate toolbar below the bar.
 */
const AppHeader: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const { gamedayName, onOpenTemplates, toolbarProps, replayTourA } = useGamedayContext();
  const { username } = useCurrentUser();
  const navigate = useNavigate();
  const location = useLocation();

  const isEditor = location.pathname.includes('/designer/');
  const pageTitle = isEditor
    ? (gamedayName || t('ui:placeholder.gamedayName'))
    : t('ui:button.gamedayDesigner');

  return (
    <header className="gd-header" data-testid="app-header" style={headerStyle}>
      <div className="gd-header__bar">
        <a className="gd-header__brand" href="/" aria-label={t('ui:header.brandHome')}>
          <img
            alt=""
            className="gd-header__mark"
            height={32}
            src={BRAND_ASSETS.ballOnDark}
            width={32}
          />
          <img
            alt=""
            className="gd-header__word"
            height={20}
            src={BRAND_ASSETS.wordmarkLight}
            width={159}
          />
        </a>

        <span className="gd-header__spacer" aria-hidden="true" />

        <a
          className="gd-header__icon"
          href="/?search=1"
          aria-label={t('ui:header.search')}
          title={t('ui:header.search')}
          data-testid="header-search-link"
        >
          <i aria-hidden="true" className="bi bi-search"></i>
        </a>
        <a
          className="gd-header__icon"
          href="/help/"
          aria-label={t('ui:header.help')}
          title={t('ui:header.help')}
          data-testid="header-help-link"
        >
          <i aria-hidden="true" className="bi bi-question-circle"></i>
        </a>

        {username ? (
          <span
            className="gd-header__avatar"
            role="img"
            aria-label={t('ui:header.accountNamed', { username })}
            title={username}
            data-testid="user-avatar"
          >
            {initialsFor(username)}
          </span>
        ) : (
          <a className="gd-header__signin" href="/login/" data-testid="header-signin-link">
            {t('ui:header.signIn')}
          </a>
        )}
      </div>

      <div className="gd-header__toolbar" data-testid="app-toolbar">
        {isEditor && (
          <>
            <Button
              variant="outline-secondary"
              size="sm"
              onClick={() => navigate('/')}
              className="d-flex align-items-center"
              title={t('ui:button.backToDashboard')}
            >
              <i className="bi bi-arrow-left me-1" aria-hidden="true"></i>
              {t('ui:label.back')}
            </Button>
            <span className="gd-header__divider" aria-hidden="true">|</span>
          </>
        )}

        <span className="gd-header__page-title">{pageTitle}</span>
        <div className="gd-header__toolbar-spacer" />

        {replayTourA && (
          <Button
            variant="outline-secondary"
            size="sm"
            onClick={replayTourA}
            title={t('ui:tooltip.replayTour')}
            aria-label={t('ui:tooltip.replayTour')}
            data-testid="replay-tour-button"
          >
            ?
          </Button>
        )}

        {isEditor && onOpenTemplates && (
          <Button
            variant="primary"
            onClick={onOpenTemplates}
            size="sm"
            className="btn-adaptive fw-bold shadow-sm"
            data-testid="open-template-library-button"
          >
            {t('ui:button.templates')}
          </Button>
        )}

        {isEditor && toolbarProps && (
          <div className="header-toolbar-wrapper">
            <FlowToolbar {...toolbarProps} />
          </div>
        )}

        <div className="d-flex align-items-center">
          <LanguageSelector />
        </div>
      </div>
    </header>
  );
};

export default AppHeader;
