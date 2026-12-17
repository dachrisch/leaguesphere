import React, { useEffect, useState, useCallback } from 'react';
import { Alert, Button, ListGroup } from 'react-bootstrap';
import { ScheduleTemplate } from '../../../types/api';
import { useTemplateLibraryActions } from '../../../hooks/api/useTemplateLibraryActions';
import { getAllTemplates, TournamentTemplate } from '../../../utils/tournamentTemplates';
import { useTypedTranslation } from '../../../i18n/useTypedTranslation';

export type SelectedTemplate =
  | { type: 'builtin'; template: TournamentTemplate }
  | { type: 'saved'; template: ScheduleTemplate };

interface TemplateListProps {
  selectedId: string | null;
  onSelect: (item: SelectedTemplate) => void;
  searchQuery: string;
  filterScope: 'all' | 'personal' | 'association' | 'global';
}

interface GroupedTemplates {
  personal: ScheduleTemplate[];
  association: ScheduleTemplate[];
  global: ScheduleTemplate[];
}

const SCOPE_ICONS: Record<string, React.ReactNode> = {
  personal: <i className="bi bi-lock me-1"></i>,
  association: <i className="bi bi-bank me-1"></i>,
  global: <i className="bi bi-globe me-1"></i>,
};

const TemplateList: React.FC<TemplateListProps> = ({ selectedId, onSelect, searchQuery, filterScope }) => {
  const { t } = useTypedTranslation(['ui']);
  const scopeLabels: Record<string, string> = {
    personal: t('ui:templateList.myTemplates'),
    association: t('ui:templateList.association'),
    global: t('ui:templateList.community'),
  };
  const designerApi = useTemplateLibraryActions();
  const [groups, setGroups] = useState<GroupedTemplates>({ personal: [], association: [], global: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchTemplates = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [personal, association, global] = await Promise.all([
        designerApi.listTemplates({ sharing: 'personal', search: searchQuery || undefined }),
        designerApi.listTemplates({ sharing: 'association', search: searchQuery || undefined }),
        designerApi.listTemplates({ sharing: 'global', search: searchQuery || undefined }),
      ]);
      setGroups({
        personal: personal.results,
        association: association.results,
        global: global.results,
      });
    } catch {
      setError(t('ui:templateList.loadFailed'));
    } finally {
      setLoading(false);
    }
  }, [searchQuery, designerApi, t]);

  useEffect(() => { 
    Promise.resolve().then(() => fetchTemplates()); 
  }, [fetchTemplates]);

  const builtins = getAllTemplates().filter(t =>
    !searchQuery || t.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const showBuiltins = filterScope === 'all' || filterScope === 'global';
  const showPersonal = filterScope === 'all' || filterScope === 'personal';
  const showAssociation = filterScope === 'all' || filterScope === 'association';
  const showCommunity = filterScope === 'all' || filterScope === 'global';

  return (
    <div className="overflow-auto h-100">
      {showBuiltins && builtins.length > 0 && (
        <>
          <div className="px-3 pt-2 pb-1 text-uppercase text-secondary" style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.5px' }}>
            <i className="bi bi-trophy me-2"></i> <span>{t('ui:templateList.tournamentFormats')}</span> <span className="badge bg-secondary ms-1">{builtins.length}</span>
          </div>
          <ListGroup variant="flush">
            {builtins.map(template => {
              const id = `builtin-${template.id}`;
              return (
                <ListGroup.Item
                  key={id}
                  action
                  active={selectedId === id}
                  onClick={() => onSelect({ type: 'builtin', template })}
                  className="border-0 py-2 px-3"
                  data-testid={`builtin-template-${template.id}`}
                >
                  <i className="bi bi-trophy me-2"></i> <span>{template.name}</span>
                  <div className="text-muted" style={{ fontSize: 11 }}>{t('ui:templateList.builtIn')}</div>
                </ListGroup.Item>
              );
            })}
          </ListGroup>
        </>
      )}

      {loading && (
        <div data-testid="template-list-loading" className="p-3">
          {[...Array(3)].map((_, i) => (
            <div key={i} className="placeholder-glow mb-2">
              <span className="placeholder col-8 rounded" style={{ height: 32 }} />
            </div>
          ))}
        </div>
      )}

      {error && !loading && (
        <div className="p-3">
          <Alert variant="danger" className="mb-2">{error}</Alert>
          <Button size="sm" variant="outline-secondary" onClick={fetchTemplates}>{t('ui:templateList.retry')}</Button>
        </div>
      )}

      {!loading && !error && (['personal', 'association', 'global'] as const).map(scope => {
        const items = groups[scope];
        const show = scope === 'personal' ? showPersonal : scope === 'association' ? showAssociation : showCommunity;
        if (!show || items.length === 0) return null;
        return (
          <React.Fragment key={scope}>
            <div className="px-3 pt-2 pb-1 text-uppercase text-secondary" style={{ fontSize: 10, fontWeight: 800, letterSpacing: '0.5px' }}>
              {SCOPE_ICONS[scope]} {scopeLabels[scope]} <span className="badge bg-secondary ms-1">{items.length}</span>
            </div>
            <ListGroup variant="flush">
              {items.map(template => {
                const id = `saved-${template.id}`;
                return (
                  <ListGroup.Item
                    key={id}
                    action
                    active={selectedId === id}
                    onClick={() => onSelect({ type: 'saved', template })}
                    className="border-0 py-2 px-3"
                  >
                    {SCOPE_ICONS[scope]} <span>{template.name}</span>
                    <div className="text-muted" style={{ fontSize: 11 }}>
                      {scope === 'global'
                        ? t('ui:templateList.byAuthor', { author: template.created_by_username ?? t('ui:templateList.unknownAuthor') })
                        : template.created_at?.split('T')[0]}
                    </div>
                  </ListGroup.Item>
                );
              })}
            </ListGroup>
          </React.Fragment>
        );
      })}
    </div>
  );
};

export default TemplateList;
