import React, { useState } from 'react';
import { Button, Badge, Form, Row, Col } from 'react-bootstrap';
import { ScheduleTemplate } from '../../../types/api';
import type { DesignerPermissions } from '../../../api/designerApiTypes';
import { SelectedTemplate } from './TemplateList';
import { TournamentTemplate } from '../../../utils/tournamentTemplates';
import { useTypedTranslation } from '../../../i18n/useTypedTranslation';

export interface TournamentConfig {
  startTime: string;
  gameDuration: number;
  breakDuration: number;
  numFields: number;
}

interface TemplatePreviewProps {
  selected: SelectedTemplate | null;
  currentUserId: number;
  permissions: DesignerPermissions;
  isLocked?: boolean;
  /** The gameday's own start (HH:MM or HH:MM:SS), the default for the first game. */
  dayStartTime?: string;
  onApply: (selected: SelectedTemplate, config?: TournamentConfig) => void;
  onClone: (selected: SelectedTemplate) => void;
  onDelete: (template: ScheduleTemplate) => void;
  onSave: () => void;
}

const TemplatePreview: React.FC<TemplatePreviewProps> = ({
  selected, currentUserId, permissions, isLocked = false, dayStartTime = '09:00', onApply, onClone, onDelete,
}) => {
  const { t } = useTypedTranslation(['ui']);
  const [startTime, setStartTime] = useState(() => dayStartTime.slice(0, 5));
  const [gameDuration, setGameDuration] = useState(() => {
    if (!selected) return 15;
    if (selected.type === 'builtin') return (selected.template as TournamentTemplate).timing?.defaultGameDuration ?? 15;
    return (selected.template as ScheduleTemplate).game_duration;
  });
  const [breakDuration, setBreakDuration] = useState(() => {
    if (!selected || selected.type !== 'builtin') return 0;
    return (selected.template as TournamentTemplate).timing?.defaultBreakBetweenGames ?? 5;
  });
  const [numFields, setNumFields] = useState(() => {
    if (!selected) return 2;
    if (selected.type === 'builtin') return (selected.template as TournamentTemplate).fieldOptions?.[0] ?? 2;
    return (selected.template as ScheduleTemplate).num_fields;
  });

  if (!selected) {
    return (
      <div className="d-flex align-items-center justify-content-center h-100 text-muted">
        {t('ui:templatePreview.selectPrompt')}
      </div>
    );
  }

  const isBuiltin = selected.type === 'builtin';
  const name = isBuiltin
    ? (selected.template as TournamentTemplate).name
    : (selected.template as ScheduleTemplate).name;
  const savedTemplate = isBuiltin ? null : (selected.template as ScheduleTemplate);
  const canDelete = savedTemplate && savedTemplate.created_by === currentUserId;

  const sharingBadge = isBuiltin
    ? <Badge bg="secondary">{t('ui:templatePreview.builtIn')}</Badge>
    : savedTemplate?.sharing === 'PRIVATE'
      ? <Badge bg="primary">{t('ui:templatePreview.personal')}</Badge>
      : savedTemplate?.sharing === 'ASSOCIATION'
        ? <Badge bg="success">{t('ui:templatePreview.association')}</Badge>
        : <Badge style={{ background: '#6f42c1' }}>{t('ui:templatePreview.community')}</Badge>;

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom">
        <h5 className="mb-1">{name}</h5>
        <div className="d-flex gap-2 flex-wrap">
          {sharingBadge}
          {savedTemplate && (
            <>
              <Badge bg="light" text="dark">{t('ui:templatePreview.teams', { count: savedTemplate.num_teams })}</Badge>
              <Badge bg="light" text="dark">{t('ui:templatePreview.fields', { count: savedTemplate.num_fields })}</Badge>
              <Badge bg="light" text="dark">{t('ui:templatePreview.minutesPerGame', { count: savedTemplate.game_duration })}</Badge>
            </>
          )}
          {isBuiltin && (
            <Badge bg="light" text="dark">{t('ui:templatePreview.teams', { count: (selected.template as TournamentTemplate).teamCount.min })}</Badge>
          )}
        </div>
      </div>

      <div className="flex-grow-1 p-3 overflow-auto">
        {savedTemplate?.description && (
          <p className="text-muted small mb-3">{savedTemplate.description}</p>
        )}

        <div className="bg-light border rounded p-3 mb-3">
          <h6 className="mb-3 d-flex align-items-center gap-2 text-dark">
            <i className="bi bi-gear"></i>{t('ui:templatePreview.configure')}
          </h6>
          <Row className="g-2">
            <Col xs={12} sm={3}>
              <Form.Label className="small fw-semibold">{t('ui:templatePreview.startTime')}</Form.Label>
              <Form.Control type="time" size="sm" value={startTime} onChange={e => setStartTime(e.target.value)} data-testid="configure-start-time" />
            </Col>
            <Col xs={12} sm={3}>
              <Form.Label className="small fw-semibold">{t('ui:templatePreview.gameDuration')}</Form.Label>
              <Form.Control type="number" size="sm" min={5} max={90} value={gameDuration} onChange={e => setGameDuration(+e.target.value)} data-testid="configure-game-duration" />
            </Col>
            <Col xs={12} sm={3}>
              <Form.Label className="small fw-semibold">{t('ui:templatePreview.breakAfter')}</Form.Label>
              <Form.Control type="number" size="sm" min={0} max={30} value={breakDuration} onChange={e => setBreakDuration(+e.target.value)} data-testid="configure-break-duration" />
            </Col>
            <Col xs={12} sm={3}>
              <Form.Label htmlFor="num-fields-input" className="small fw-semibold">{t('ui:templatePreview.numberOfFields')}</Form.Label>
              <Form.Control id="num-fields-input" type="number" size="sm" min={1} max={10} value={numFields} onChange={e => setNumFields(+e.target.value)} data-testid="configure-num-fields" />
            </Col>
          </Row>
        </div>
      </div>

      <div className="p-3 border-top bg-light d-flex gap-2">
        {/* A coarse hint only (C-89): the boot payload has no per-template or
            per-gameday answer, so this guard reads the config's
            template.share flag - "held in some league" - and the server's
            per-template apply gate decides the write (C-87: the template's
            write right AND gameday.edit on the target). Off, the flag is the
            legacy staff rule, so the button set does not change. */}
        {permissions['template.share'] && (
          <Button
            variant="primary"
            data-testid="apply-template-button"
            onClick={() => onApply(selected, { startTime, gameDuration, breakDuration, numFields })}
            disabled={isLocked}
          >
            {t('ui:templatePreview.applyToGameday')} <i className="bi bi-arrow-right ms-2"></i>
          </Button>
        )}
        <Button variant="outline-secondary" onClick={() => onClone(selected)} disabled={isLocked}>
          {t('ui:templatePreview.cloneAndEdit')}
        </Button>
        <div className="ms-auto">
          {canDelete && (
            <Button variant="outline-danger" onClick={() => onDelete(savedTemplate)}>
              {t('ui:templatePreview.delete')}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
};

export default TemplatePreview;
