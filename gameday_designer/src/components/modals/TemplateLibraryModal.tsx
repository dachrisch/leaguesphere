import React, { useState, useCallback, useEffect, useRef } from 'react';
import { Modal, Button, Form, InputGroup } from 'react-bootstrap';
import TemplateList, { SelectedTemplate } from './TemplateLibraryModal/TemplateList';
import TemplatePreview, { TournamentConfig } from './TemplateLibraryModal/TemplatePreview';
import TeamPickerStep from './TemplateLibraryModal/TeamPickerStep';
import SwissSetupStep from './TemplateLibraryModal/SwissSetupStep';
import SaveTemplateSheet from './TemplateLibraryModal/SaveTemplateSheet';
import { useTemplateLibraryActions } from '../../hooks/api/useTemplateLibraryActions';
import { useDesignerPermissions } from '../../hooks/useDesignerPermissions';
import { GlobalTeam } from '../../types/flowchart';
import { ScheduleTemplate } from '../../types/api';
import { TournamentTemplate } from '../../utils/tournamentTemplates';
import { NotificationType } from '../../types/designer';
import { getTeamColor } from '../../utils/tournamentConstants';
import { trackEvent } from '../../trackEvent';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';

type FilterScope = 'all' | 'personal' | 'association' | 'global';
type Step = 'library' | 'team-picker' | 'swiss-setup';

interface TemplateLibraryModalProps {
  show: boolean;
  onHide: () => void;
  gamedayId: number;
  currentUserId: number;
  isLocked?: boolean;
  onScheduleApplied?: () => void;
  onGenerateFromBuiltin?: (config: {
    templateId: string;
    fieldCount: number;
    startTime: string;
    gameDuration: number;
    breakDuration: number;
    selectedTeams: GlobalTeam[];
    generateTeams: boolean;
  }) => void;
  onGenerateFromSavedTemplate?: (templateId: number, config: TournamentConfig | undefined, selectedTeams: GlobalTeam[]) => void;
  onGenerateSwiss?: (config: {
    seedTeamIds: number[];
    rounds: number;
    fields: number;
    gameDuration: number;
    teams: GlobalTeam[];
  }) => void;
  dayStartTime?: string;
  onSaveTemplate?: (name: string, description: string, sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL') => Promise<void>;
  onNotify?: (message: string, type: NotificationType, title?: string, onConfirm?: () => void, timeout?: number) => void;
}

const TemplateLibraryModal: React.FC<TemplateLibraryModalProps> = ({
  show, onHide, gamedayId, currentUserId, isLocked = false,
  onGenerateFromBuiltin, onGenerateFromSavedTemplate, onGenerateSwiss, dayStartTime,
  onSaveTemplate, onNotify,
}) => {
  const { t } = useTypedTranslation(['ui']);
  const permissions = useDesignerPermissions();
  const designerApi = useTemplateLibraryActions();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<SelectedTemplate | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterScope, setFilterScope] = useState<FilterScope>('all');
  const [step, setStep] = useState<Step>('library');
  const [showSave, setShowSave] = useState(false);
  const [showCloneModal, setShowCloneModal] = useState(false);
  const [cloneName, setCloneName] = useState('');
  const [cloneItem, setCloneItem] = useState<SelectedTemplate | null>(null);
  const [applyConfig, setApplyConfig] = useState<TournamentConfig | undefined>();
  const [leagueTeams, setLeagueTeams] = useState<GlobalTeam[]>([]);
  const [swissTeams, setSwissTeams] = useState<GlobalTeam[]>([]);
  const searchResetTimers = useRef<Set<ReturnType<typeof setTimeout>>>(new Set());

  useEffect(() => () => {
    searchResetTimers.current.forEach((timer) => clearTimeout(timer));
    searchResetTimers.current.clear();
  }, []);

  const scheduleSearchReset = useCallback((update: (query: string) => string) => {
    const timer = setTimeout(() => {
      searchResetTimers.current.delete(timer);
      setSearchQuery(update);
    }, 100);
    searchResetTimers.current.add(timer);
  }, []);

  const pills: { scope: FilterScope; label: React.ReactNode }[] = [
    { scope: 'all', label: t('ui:templateLibrary.filterAll') },
    { scope: 'personal', label: <><i className="bi bi-lock me-2"></i>{t('ui:templateLibrary.filterPersonal')}</> },
    { scope: 'association', label: <><i className="bi bi-bank me-2"></i>{t('ui:templateLibrary.filterAssociation')}</> },
    { scope: 'global', label: <><i className="bi bi-globe me-2"></i>{t('ui:templateLibrary.filterCommunity')}</> },
  ];

  const handleHide = useCallback(() => {
    setStep('library');
    setSelected(null);
    setSelectedId(null);
    setSwissTeams([]);
    onHide();
  }, [onHide]);

  // Track template library opened
  useEffect(() => {
    if (show) {
      trackEvent('template_library_opened', {
        gameday_id: gamedayId,
      });
    }
  }, [show, gamedayId]);

  // Fetch league teams when entering team-picker step
  useEffect(() => {
    if (step !== 'team-picker') return;
    designerApi.getLeagueTeams(gamedayId)
      .then(teams => setLeagueTeams(
        teams.map((t, i) => ({
          id: String(t.id),
          label: t.name,
          groupId: null,
          order: i,
          color: getTeamColor(i),
          associationAbbr: t.association_abbr ?? null
        }))
      ))
      .catch(() => onNotify?.(t('ui:templateLibrary.loadTeamsFailed'), 'danger'));
  }, [step, gamedayId, onNotify, designerApi, t]);

  const handleSelect = useCallback((item: SelectedTemplate) => {
    const id = item.type === 'builtin'
      ? `builtin-${(item.template as TournamentTemplate).id}`
      : `saved-${(item.template as ScheduleTemplate).id}`;
    setSelectedId(id);
    setSelected(item);
  }, []);

  const handleApply = useCallback((_item: SelectedTemplate, config?: TournamentConfig) => {
    if (isLocked) return;
    setApplyConfig(config);
    setStep('team-picker');
  }, [isLocked]);

  const handleTeamConfirm = useCallback(async (selectedTeams: GlobalTeam[]) => {
    if (!selected) return;

    try {
      if (selected.type === 'builtin') {
        const builtin = selected.template as TournamentTemplate;
        if (builtin.id === 'SWISS') {
          setSwissTeams(selectedTeams);
          setStep('swiss-setup');
          return;
        }
        trackEvent('template_used', {
          gameday_id: gamedayId,
          template_name: builtin.name,
          template_id: builtin.id,
        });
        onGenerateFromBuiltin?.({
          templateId: builtin.id,
          fieldCount: applyConfig?.numFields ?? builtin.fieldOptions[0] ?? 2,
          startTime: applyConfig?.startTime ?? '09:00',
          gameDuration: applyConfig?.gameDuration ?? 15,
          breakDuration: applyConfig?.breakDuration ?? 5,
          selectedTeams,
          generateTeams: true,
        });
        handleHide();
        return;
      }
      const template = selected.template as ScheduleTemplate;
      trackEvent('template_used', {
        gameday_id: gamedayId,
        template_name: template.name,
        template_id: String(template.id),
      });
      onGenerateFromSavedTemplate?.(template.id, applyConfig, selectedTeams);
      handleHide();
    } catch (e) {
      console.error('Failed to apply template', e);
      onNotify?.(t('ui:templateLibrary.applyFailed'), 'danger');
    }
  }, [selected, applyConfig, gamedayId, handleHide, onGenerateFromBuiltin, onGenerateFromSavedTemplate, onNotify, t]);

  const handleSwissConfirm = useCallback((config: {
    seedTeamIds: number[];
    rounds: number;
    fields: number;
    gameDuration: number;
  }) => {
    // Locked modals cannot reach here: the swiss-setup Confirm button is
    // disabled via disabled={isLocked}, and disabled buttons never dispatch
    // clicks to handlers in this stack. Any programmatic call is rejected by
    // the backend draft-gate (400 swissSetupFailed inline).
    onGenerateSwiss?.({ ...config, teams: swissTeams });
    handleHide();
  }, [onGenerateSwiss, handleHide, swissTeams]);

  const handleAutoGenerateTeams = useCallback(async (count: number): Promise<GlobalTeam[]> => {
    try {
      const results = await designerApi.createTeamsBulk(count);
      return results.map((r, i) => ({ 
        id: String(r.id), 
        label: r.name, 
        groupId: null, 
        order: leagueTeams.length + i,
        color: getTeamColor(leagueTeams.length + i)
      }));
    } catch (e) {
      onNotify?.(t('ui:templateLibrary.generateTeamsFailed'), 'danger');
      throw e;
    }
  }, [leagueTeams.length, onNotify, designerApi, t]);

  const handleClone = useCallback((item: SelectedTemplate) => {
    const srcName = item.type === 'builtin'
      ? (item.template as TournamentTemplate).name
      : (item.template as ScheduleTemplate).name;
    setCloneName(t('ui:templateLibrary.copyOf', { name: srcName }));
    setCloneItem(item);
    setShowCloneModal(true);
  }, [t]);

  const executeClone = useCallback(async () => {
    if (!cloneItem || !cloneName) return;

    try {
      if (cloneItem.type === 'saved') {
        await designerApi.cloneTemplate((cloneItem.template as ScheduleTemplate).id, { new_name: cloneName });
      } else {
        const builtin = cloneItem.template as TournamentTemplate;
        await onSaveTemplate?.(cloneName, t('ui:templateLibrary.cloneOfBuiltin', { name: builtin.name }), 'PRIVATE');
      }
      setShowCloneModal(false);
      setCloneItem(null);
      // Trigger re-fetch by toggling search query
      setSearchQuery(q => q + '\u200b');
      scheduleSearchReset(q => q.replace('\u200b', ''));
      onNotify?.(t('ui:templateLibrary.cloneSuccess'), 'success', t('ui:templateLibrary.titleSuccess'));
    } catch (e) {
      console.error('Failed to clone template', e);
      onNotify?.(t('ui:templateLibrary.cloneFailed'), 'danger', t('ui:templateLibrary.titleError'));
    }
  }, [cloneItem, cloneName, onSaveTemplate, onNotify, designerApi, t, scheduleSearchReset]);

  const handleDelete = useCallback((template: ScheduleTemplate) => {
    onNotify?.(t('ui:templateLibrary.deleteConfirm', { name: template.name }), 'warning', t('ui:templateLibrary.deleteTitle'), async () => {
      try {
        await designerApi.deleteTemplate(template.id);
        setSelected(null);
        setSelectedId(null);
        setSearchQuery(q => q + ' ');
        scheduleSearchReset(q => q.trim());
        onNotify?.(t('ui:templateLibrary.deleteSuccess'), 'success', t('ui:templateLibrary.titleSuccess'));
      } catch (e) {
        console.error('Failed to delete template', e);
        onNotify?.(t('ui:templateLibrary.deleteFailed'), 'danger', t('ui:templateLibrary.titleError'));
      }
    }, 10000);
  }, [onNotify, designerApi, t, scheduleSearchReset]);

  const handleSave = useCallback(async (data: { name: string; description: string; sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL' }) => {
    try {
      await onSaveTemplate?.(data.name, data.description, data.sharing);
    } catch {
      onNotify?.(t('ui:templateLibrary.saveFailed'), 'danger');
      return;
    }
    setShowSave(false);
    setSearchQuery(q => q + '\u200b');
    setTimeout(() => setSearchQuery(q => q.replace('\u200b', '')), 100);
  }, [onSaveTemplate, onNotify, t]);

  const requiredTeams = selected?.type === 'builtin'
    ? (selected.template as TournamentTemplate).teamCount.min
    : (selected?.template as ScheduleTemplate)?.num_teams ?? 0;
  const maxTeams = selected?.type === 'builtin'
    ? (selected.template as TournamentTemplate).teamCount.max
    : undefined;

  return (
    <>
      <Modal
        show={show}
        onHide={step === 'swiss-setup' ? () => setStep('team-picker') : step === 'team-picker' ? () => setStep('library') : handleHide}
        size={step === 'library' ? 'xl' : undefined}
        fullscreen={step === 'library' ? 'lg-down' : undefined}
        centered
        dialogClassName="template-library-modal"
      >
        {step === 'library' ? (
          <>
            <Modal.Header className="bg-dark text-white">
              <Modal.Title><i className="bi bi-book-half me-2"></i>{t('ui:templateLibrary.title')}</Modal.Title>
              <div className="ms-auto d-flex gap-2 align-items-center">
                <Button size="sm" variant="outline-light" onClick={() => setShowSave(true)} data-testid="save-current-as-template-button">
                  <i className="bi bi-download me-2"></i>{t('ui:templateLibrary.saveCurrent')}
                </Button>
                <Button size="sm" variant="outline-light" onClick={handleHide} aria-label={t('ui:templateLibrary.close')} data-testid="close-template-library-button">
                  <i className="bi bi-x-lg"></i>
                </Button>
              </div>
            </Modal.Header>

            <div className="p-2 border-bottom bg-light d-flex flex-wrap gap-2 align-items-center">
              <InputGroup size="sm" style={{ maxWidth: 260 }}>
                <InputGroup.Text><i className="bi bi-search"></i></InputGroup.Text>
                <Form.Control
                  placeholder={t('ui:templateLibrary.searchPlaceholder')}
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                />
              </InputGroup>
              {pills.map(pill => (
                <Button
                  key={pill.scope}
                  size="sm"
                  variant={filterScope === pill.scope ? 'primary' : 'outline-secondary'}
                  aria-pressed={filterScope === pill.scope}
                  className="rounded-pill"
                  onClick={() => setFilterScope(pill.scope)}
                >
                  {pill.label}
                </Button>
              ))}
            </div>

            <Modal.Body className="p-0 d-flex" style={{ height: '60vh' }}>
              <div style={{ width: 240, flexShrink: 0, borderRight: '1px solid var(--bs-border-color)' }}>
                <TemplateList
                  selectedId={selectedId}
                  onSelect={handleSelect}
                  searchQuery={searchQuery}
                  filterScope={filterScope}
                />
              </div>
              <div className="flex-grow-1">
                <TemplatePreview
                  key={selectedId ?? 'none'}
                  selected={selected}
                  currentUserId={currentUserId}
                  permissions={permissions}
                  isLocked={isLocked}
                  dayStartTime={dayStartTime}
                  onApply={handleApply}
                  onClone={handleClone}
                  onDelete={handleDelete}
                  onSave={() => setShowSave(true)}
                />
              </div>
            </Modal.Body>
          </>
        ) : step === 'swiss-setup' ? (
          <SwissSetupStep
            teams={swissTeams}
            fields={applyConfig?.numFields ?? (selected?.type === 'builtin' ? (selected.template as TournamentTemplate).fieldOptions[0] : undefined) ?? 2}
            gameDuration={applyConfig?.gameDuration ?? 30}
            dayStartTime={dayStartTime}
            disabled={isLocked}
            onBack={() => setStep('team-picker')}
            onConfirm={handleSwissConfirm}
          />
        ) : (
          <TeamPickerStep
            requiredTeams={requiredTeams}
            maxTeams={maxTeams}
            availableTeams={leagueTeams}
            onBack={() => setStep('library')}
            onConfirm={handleTeamConfirm}
            onAutoGenerateTeams={handleAutoGenerateTeams}
          />
        )}
      </Modal>

      <SaveTemplateSheet
        show={showSave}
        onHide={() => setShowSave(false)}
        onSave={handleSave}
        permissions={permissions}
      />

      <Modal show={showCloneModal} onHide={() => setShowCloneModal(false)} centered>
        <Modal.Header closeButton>
          <Modal.Title>{t('ui:templateLibrary.cloneTitle')}</Modal.Title>
        </Modal.Header>
        <Modal.Body>
          <Form.Group>
            <Form.Label>{t('ui:templateLibrary.cloneNameLabel')}</Form.Label>
            <Form.Control
              type="text"
              value={cloneName}
              onChange={e => setCloneName(e.target.value)}
              autoFocus
              onKeyDown={e => e.key === 'Enter' && executeClone()}
            />
          </Form.Group>
        </Modal.Body>
        <Modal.Footer>
          <Button variant="secondary" onClick={() => setShowCloneModal(false)}>{t('ui:templateLibrary.cancel')}</Button>
          <Button variant="primary" onClick={executeClone} disabled={!cloneName.trim()}>{t('ui:templateLibrary.clone')}</Button>
        </Modal.Footer>
      </Modal>
    </>
  );
};

export default TemplateLibraryModal;
