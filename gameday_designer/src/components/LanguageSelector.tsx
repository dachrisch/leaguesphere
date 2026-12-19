/**
 * LanguageSelector Component
 *
 * Provides a dropdown for switching between German and English languages.
 * Language selection is persisted in localStorage and updates the HTML lang attribute.
 */

import React from 'react';
import { Dropdown, ButtonGroup } from 'react-bootstrap';
import { writeLanguage } from 'ls-i18n';
import { useTypedTranslation } from '../i18n/useTypedTranslation';

/**
 * LanguageSelector component.
 */
const LanguageSelector: React.FC = () => {
  const { t, i18n } = useTypedTranslation('ui');

  const changeLanguage = (lng: 'de' | 'en') => {
    // The django_language cookie is the source of truth shared with the
    // Django pages and the API; localStorage alone would be overridden by it.
    writeLanguage(lng);
    i18n.changeLanguage(lng);
  };

  const currentLanguage = i18n.language.startsWith('de') ? 'DE' : 'EN';

  return (
    <Dropdown as={ButtonGroup}>
      <Dropdown.Toggle variant="outline-secondary" size="sm">
        <i className="bi bi-globe me-1"></i>
        {currentLanguage}
      </Dropdown.Toggle>
      <Dropdown.Menu align="end">
        <Dropdown.Item
          onClick={() => changeLanguage('de')}
          active={i18n.language.startsWith('de')}
        >
          🇩🇪 {t('ui:label.german')}
        </Dropdown.Item>
        <Dropdown.Item
          onClick={() => changeLanguage('en')}
          active={i18n.language.startsWith('en')}
        >
          🇬🇧 {t('ui:label.english')}
        </Dropdown.Item>
      </Dropdown.Menu>
    </Dropdown>
  );
};

export default LanguageSelector;
