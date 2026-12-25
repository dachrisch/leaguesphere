import React, { useState, useEffect } from 'react';
import { Modal, Button, Badge, Alert } from 'react-bootstrap';
import { GlobalTeam } from '../../../types/flowchart';
import { useTemplateLibraryActions } from '../../../hooks/api/useTemplateLibraryActions';
import { useTypedTranslation } from '../../../i18n/useTypedTranslation';

interface TeamPickerStepProps {
  requiredTeams: number;
  availableTeams: GlobalTeam[];
  onConfirm: (selectedTeams: GlobalTeam[]) => void;
  onBack: () => void;
  onAutoGenerateTeams?: (count: number) => Promise<GlobalTeam[]>;
  backButtonLabel?: string;
  preselectedTeams?: GlobalTeam[];
  maxTeams?: number;
}

const TeamPickerStep: React.FC<TeamPickerStepProps> = ({
  requiredTeams, availableTeams, onConfirm, onBack,
  onAutoGenerateTeams, backButtonLabel, preselectedTeams = [],
  maxTeams,
}) => {
  const { t } = useTypedTranslation(['ui']);
  const designerApi = useTemplateLibraryActions();
  const [selectedIds, setSelectedIds] = useState<string[]>(() => {
    const preselectedNames = new Set(preselectedTeams.map(t => t.label.toLowerCase()));
    return availableTeams
      .filter(t => preselectedNames.has(t.label.toLowerCase()))
      .map(t => t.id);
  });
  const [creating, setCreating] = useState(false);
  const [localTeams, setLocalTeams] = useState<GlobalTeam[]>([]);
  const [associationFilter, setAssociationFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [mockTeams, setMockTeams] = useState<boolean>(false);
  // nothing held until the config answers; a failed request holds nothing too
  const [canCreateMockTeams, setCanCreateMockTeams] = useState<boolean>(false);

  useEffect(() => {
    designerApi.getConfig()
      .then(config => {
        setMockTeams(config.mock_teams);
        setCanCreateMockTeams(config.permissions['team.create_mock']);
      })
      .catch(() => {
        setMockTeams(false);
        setCanCreateMockTeams(false);
      });
  }, [designerApi]);

  const allTeams = [...availableTeams, ...localTeams];

  // Get unique associations from available teams
  const associations = Array.from(
    new Map(
      availableTeams
        .filter((t): t is typeof t & { associationAbbr: string } => !!t.associationAbbr)
        .map(t => [t.associationAbbr, t.associationAbbr] as [string, string])
    ).values()
  ).sort();

  // Filter teams by association/scope and search query
  const filteredTeams = allTeams.filter(team => {
    const matchesSearch = searchQuery === '' || team.label.toLowerCase().includes(searchQuery.toLowerCase());
    if (!matchesSearch) return false;

    if (associationFilter === 'all') return true;
    if (associationFilter === 'local') return localTeams.some(lt => lt.id === team.id);
    if (associationFilter === 'other') return availableTeams.some(at => at.id === team.id);
    
    return team.associationAbbr === associationFilter;
  });

  const toggleTeam = (id: string) => {
    setSelectedIds(prev =>
      prev.includes(id) ? prev.filter(t => t !== id) : [...prev, id]
    );
  };

  const canConfirm = selectedIds.length >= requiredTeams;
  const backLabel = backButtonLabel ?? t('ui:teamPicker.backToLibrary');

  const handleAutoGenerate = async () => {
    if (!onAutoGenerateTeams) return;
    const count = requiredTeams - selectedIds.length;
    if (count <= 0) return;
    setCreating(true);
    try {
      const teams = await onAutoGenerateTeams(count);
      setLocalTeams(prev => [...prev, ...teams]);
      setSelectedIds(prev => [...prev, ...teams.map(t => t.id)]);
    } finally {
      setCreating(false);
    }
  };

  return (
    <>
      <Modal.Header closeButton>
        <Modal.Title><i className="bi bi-people me-2"></i>{t('ui:teamPicker.title')}</Modal.Title>
      </Modal.Header>
      <Modal.Body>
        <p className="text-muted small mb-3">
          {t('ui:teamPicker.selectAtLeast')} <strong>{requiredTeams}</strong> {t('ui:teamPicker.teamsToApply')}
          {' '}{t('ui:teamPicker.currentlySelected')} <Badge bg={canConfirm ? 'success' : 'warning'}>{selectedIds.length}</Badge>
        </p>

        <div className="mb-3">
          <input
            type="text"
            className="form-control form-control-sm mb-3"
            placeholder={t('ui:teamPicker.searchPlaceholder')}
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
          />
          <div className="d-flex flex-wrap gap-2">
            <Button
              size="sm"
              variant={associationFilter === 'all' ? 'primary' : 'outline-primary'}
              aria-pressed={associationFilter === 'all'}
              onClick={() => setAssociationFilter('all')}
            >
              {t('ui:teamPicker.allTeams')}
            </Button>
            <Button
              size="sm"
              variant={associationFilter === 'local' ? 'primary' : 'outline-primary'}
              aria-pressed={associationFilter === 'local'}
              onClick={() => setAssociationFilter('local')}
            >
              {t('ui:teamPicker.localTeams')}
            </Button>
            <Button
              size="sm"
              variant={associationFilter === 'other' ? 'primary' : 'outline-primary'}
              aria-pressed={associationFilter === 'other'}
              onClick={() => setAssociationFilter('other')}
            >
              {t('ui:teamPicker.otherTeams')}
            </Button>
            {associations.map(abbr => (
              <Button
                key={abbr}
                size="sm"
                variant={associationFilter === abbr ? 'primary' : 'outline-primary'}
                aria-pressed={associationFilter === abbr}
                onClick={() => setAssociationFilter(abbr)}
              >
                {abbr}
              </Button>
            ))}
          </div>
        </div>

        {allTeams.length === 0 && !creating ? (
          <Alert variant="info" className="py-2 small">
            {t('ui:teamPicker.noTeams')}
          </Alert>
        ) : filteredTeams.length === 0 ? (
          <Alert variant="warning" className="py-2 small">
            {t('ui:teamPicker.noMatches')}
          </Alert>
        ) : (
          <div className="d-flex flex-wrap gap-2 mb-3" style={{ maxHeight: '300px', overflowY: 'auto' }}>
            {filteredTeams.map(team => {
              const isSelected = selectedIds.includes(team.id);
              const isLocal = localTeams.some(lt => lt.id === team.id);
              return (
                <Button
                  key={team.id}
                  size="sm"
                  variant={isSelected ? 'primary' : 'outline-primary'}
                  aria-pressed={isSelected}
                  className="d-flex align-items-center gap-2"
                  style={{
                    fontSize: 13,
                    padding: '8px 14px',
                    transition: 'all 0.1s ease-in-out',
                    opacity: isSelected ? 1 : 0.7
                  }}
                  onClick={() => toggleTeam(team.id)}
                >
                  {isSelected && <i className="bi bi-check"></i>}
                  {isLocal && <i className="bi bi-stars"></i>}
                  <span>{team.label}</span>
                </Button>
              );
            })}
          </div>
        )}

        {onAutoGenerateTeams && selectedIds.length < requiredTeams && mockTeams && canCreateMockTeams && (
          <Button
            size="sm"
            variant="outline-primary"
            className="w-100"
            disabled={creating}
            onClick={handleAutoGenerate}
          >
            {creating ? (
              <><span className="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>{t('ui:teamPicker.generating')}</>
            ) : (
              t('ui:teamPicker.autoGenerate', { count: requiredTeams - selectedIds.length })
            )}
          </Button>
        )}
      </Modal.Body>
      <Modal.Footer className="bg-light">
        <Button variant="outline-secondary" onClick={onBack}>
          {backLabel === t('ui:button.cancel') ? (
            <>{backLabel}</>
          ) : (
            <><i className="bi bi-arrow-left me-2"></i>{backLabel}</>
          )}
        </Button>
        <Button
          variant="primary"
          disabled={!canConfirm}
          onClick={() => {
            const teamMap = new Map(allTeams.map(t => [t.id, t]));
            const limit = maxTeams ?? requiredTeams;
            const selectedTeams = selectedIds.slice(0, limit)
              .map(id => teamMap.get(id))
              .filter(Boolean) as GlobalTeam[];
            onConfirm(selectedTeams);
          }}
          style={{ minWidth: '150px' }}
        >
          {t('ui:teamPicker.applyToGameday')} <i className="bi bi-arrow-right ms-2"></i>
        </Button>
      </Modal.Footer>
    </>
  );
};

export default TeamPickerStep;
