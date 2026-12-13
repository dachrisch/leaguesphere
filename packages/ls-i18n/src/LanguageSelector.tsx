import type { ChangeEvent } from 'react';

import { useTypedTranslation } from './useTypedTranslation';
import { writeLanguage, type Language } from './language';

export interface LanguageSelectorProps {
  hidden?: boolean;
}

export function LanguageSelector({ hidden = false }: LanguageSelectorProps) {
  if (hidden) {
    return null;
  }
  return <VisibleLanguageSelector />;
}

function VisibleLanguageSelector() {
  const { i18n, t } = useTypedTranslation('ui');
  const language: Language = i18n.language.toLowerCase().startsWith('de') ? 'de' : 'en';
  const onChange = (event: ChangeEvent<HTMLSelectElement>) => {
    const nextLanguage = event.currentTarget.value as Language;
    writeLanguage(nextLanguage);
    void i18n.changeLanguage(nextLanguage);
  };

  return (
    <select aria-label={t('label.language')} onChange={onChange} value={language}>
      <option value="de">🇩🇪 {t('label.german')}</option>
      <option value="en">🇬🇧 {t('label.english')}</option>
    </select>
  );
}
