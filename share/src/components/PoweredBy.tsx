/**
 * Attribution footer. LeagueSphere is always credited on embedded widgets —
 * this is deliberately not configurable.
 */
import { useTranslation } from 'react-i18next';

export function PoweredBy() {
  const { t } = useTranslation();
  return (
    <footer className="share-powered">
      <a
        href="https://leaguesphere.app"
        target="_blank"
        rel="noopener noreferrer"
      >
        {t('ui:poweredBy')}
      </a>
    </footer>
  );
}
