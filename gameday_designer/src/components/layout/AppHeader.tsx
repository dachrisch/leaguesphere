import React from 'react';
import { Button } from 'react-bootstrap';
import { useNavigate, useLocation } from 'react-router-dom';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import FlowToolbar from '../FlowToolbar';
import { useGamedayContext } from '../../context/GamedayContext';
import './AppHeader.css';

/**
 * Toolbar of the Gameday Designer.
 *
 * The page extends base.html, so the Django site header above already shows
 * brand, search, help, account and the language switcher. This holds only the
 * designer's own controls: back, title, tour, templates and flow toolbar.
 */
const AppHeader: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const { gamedayName, onOpenTemplates, toolbarProps, replayTourA } = useGamedayContext();
  const navigate = useNavigate();
  const location = useLocation();

  const isEditor = location.pathname.includes('/designer/');
  const pageTitle = isEditor
    ? (gamedayName || t('ui:placeholder.gamedayName'))
    : t('ui:button.gamedayDesigner');

  return (
    <header className="gd-header" data-testid="app-header">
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
            variant="outline-secondary"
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
      </div>
    </header>
  );
};

export default AppHeader;
