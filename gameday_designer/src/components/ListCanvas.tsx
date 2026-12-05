/**
 * ListCanvas Component
 *
 * Main container for the list-based UI that displays the global team pool
 * and fields with their nested stages/games.
 *
 * Props are grouped into a handful of typed values (data / selection / actions
 * / view / metadata / teamPool / results / swiss) instead of the ~59 flat props
 * this component used to take. The shared groups are also published through
 * ``DesignerListProvider`` so the nested sections can read them without prop
 * drilling.
 */

import React, { useMemo } from 'react';
import { Card, Button } from 'react-bootstrap';
import { useTypedTranslation } from '../i18n/useTypedTranslation';
import FieldSection from './list/FieldSection';
import { GameResultsTable } from './GameResultsTable';
import type { ScoreEdit } from './GameResultsTable';
import MetadataTeamPoolRow from './MetadataTeamPoolRow';
import ProgressionInspectorPanel from './ProgressionInspectorPanel';
import SwissStandingsPanel from './SwissStandingsPanel';
import type {
  StageNode,
  FieldNode,
  GlobalTeam,
  GlobalTeamGroup,
  GamedayMetadata,
  FlowValidationResult,
  HighlightedElement,
  SwissTournamentState,
} from '../types/flowchart';
import { isStageNode, getFieldNodes } from '../types/flowchart';
import type { GameResultsDisplay } from '../types/designer';
import type { ProgressionSimulationResult } from '../types/progression';
import { ICONS } from '../utils/iconConstants';
import {
  DesignerListProvider,
  type DesignerActionsValue,
  type DesignerDataValue,
  type DesignerSelectionValue,
  type DesignerViewValue,
} from './list/context/DesignerListContext';
import './ListCanvas.css';

/** Metadata accordion + its write callbacks. */
export interface DesignerMetadataValue {
  metadata: GamedayMetadata;
  onUpdateMetadata: (data: Partial<GamedayMetadata>) => void;
  onClearAll: () => void;
  onDeleteGameday: () => void;
  onPublishGameday: () => void;
  onUnlockGameday: () => Promise<void>;
  validation: FlowValidationResult;
  /** Whether the metadata/team-pool top row is collapsed. */
  isRowCollapsed: boolean;
}

/** Global team pool editing callbacks. */
export interface DesignerTeamPoolValue {
  onAddGlobalTeam: (groupId: string) => void;
  onUpdateGlobalTeam: (
    teamId: string,
    data: Partial<Omit<GlobalTeam, 'id'>>
  ) => void;
  onDeleteGlobalTeam: (teamId: string) => void;
  onReorderGlobalTeam: (teamId: string, direction: 'up' | 'down') => void;
  onAddGlobalTeamGroup: () => void;
  onUpdateGlobalTeamGroup: (
    groupId: string,
    data: Partial<Omit<GlobalTeamGroup, 'id'>>
  ) => void;
  onDeleteGlobalTeamGroup: (groupId: string) => void;
  onReorderGlobalTeamGroup: (groupId: string, direction: 'up' | 'down') => void;
  getTeamUsage: (teamId: string) => { gameId: string; slot: 'home' | 'away' }[];
  onAddOfficials?: () => void;
}

/** Results-entry mode (bulk save) and the auto-assign officials control. */
export interface DesignerResultsValue {
  resultsMode?: boolean;
  gameResults?: GameResultsDisplay[];
  onSaveBulkResults?: (results: Record<string, ScoreEdit>) => Promise<void>;
  onOpenTemplates?: () => void;
  onAutoAssignOfficials?: () => void;
  isAutoAssigning?: boolean;
}

/** Swiss panel state and the expert-mode progression panel. */
export interface DesignerSwissValue {
  swiss?: SwissTournamentState;
  onProgressSwissRound?: (roundNumber: number) => void;
  swissGenerating?: boolean;
  swissResultsVersion?: number;
  progression?: ProgressionSimulationResult;
  onHighlightProgressionElement?: (
    id: string,
    type: HighlightedElement['type']
  ) => void;
}

export interface ListCanvasProps {
  data: DesignerDataValue;
  selection: DesignerSelectionValue;
  actions: DesignerActionsValue;
  view: DesignerViewValue;
  metadata: DesignerMetadataValue;
  teamPool: DesignerTeamPoolValue;
  results: DesignerResultsValue;
  swiss: DesignerSwissValue;
}

/** Results-entry mode: the bulk game-results table. */
const ResultsModeView: React.FC<{
  gameResults: GameResultsDisplay[];
  onSaveBulkResults?: (results: Record<string, ScoreEdit>) => Promise<void>;
  t: import('i18next').TFunction;
}> = ({ gameResults, onSaveBulkResults, t }) => (
  <div className="list-canvas px-3">
    <Card className="shadow-sm">
      <Card.Header className="bg-white">
        <i className="bi bi-table me-2" />
        <strong>{t('ui:label.gameResults')}</strong>
      </Card.Header>
      <Card.Body>
        <GameResultsTable
          games={gameResults}
          onSave={onSaveBulkResults || (async () => {})}
        />
      </Card.Body>
    </Card>
  </div>
);

/** The Fields card: header actions + the grid of field sections (or empty state). */
const FieldsCard: React.FC<{
  fields: FieldNode[];
  fieldStagesMap: Map<string, StageNode[]>;
  expandedFieldIds: Set<string>;
  readOnly: boolean;
  highlightedElement?: HighlightedElement | null;
  hasData: boolean;
  gamedayStatus?: string;
  isAutoAssigning: boolean;
  onAddField?: () => void;
  onAutoAssignOfficials?: () => void;
  onOpenTemplates?: () => void;
  t: import('i18next').TFunction;
}> = ({
  fields,
  fieldStagesMap,
  expandedFieldIds,
  readOnly,
  highlightedElement,
  hasData,
  gamedayStatus,
  isAutoAssigning,
  onAddField,
  onAutoAssignOfficials,
  onOpenTemplates,
  t,
}) => (
  <Card
    id="field-fields-card"
    className={`fields-card ${highlightedElement?.id === 'fields-card' ? 'is-highlighted' : ''}`}
  >
    <Card.Header className="d-flex align-items-center">
      <i className={`bi ${ICONS.FIELD} me-2`} />
      <strong>{t('ui:label.fields')}</strong>
      {!readOnly && (
        <div className="ms-auto d-flex gap-2">
          <Button
            size="sm"
            variant="outline-primary"
            onClick={onAddField}
            className="btn-adaptive"
            title={t('ui:tooltip.addField')}
            data-testid="add-field-button"
          >
            <i className={`bi ${ICONS.ADD} me-2`} />
            <span className="btn-label-adaptive">
              {t('ui:button.addField')}
            </span>
          </Button>
          {onAutoAssignOfficials && (
            <Button
              size="sm"
              variant="outline-info"
              onClick={onAutoAssignOfficials}
              disabled={
                !hasData ||
                gamedayStatus !== 'DRAFT' ||
                isAutoAssigning
              }
              data-testid="auto-assign-officials-button"
            >
              <i className="bi bi-people me-2" />
              {isAutoAssigning
                ? t('ui:message.loading')
                : t('ui:button.autoAssignOfficials')}
            </Button>
          )}
        </div>
      )}
    </Card.Header>
    <Card.Body>
      {fields.length === 0 ? (
        <div className="text-center py-5">
          <i
            className={`bi ${ICONS.FIELD}`}
            style={{ fontSize: '4rem', opacity: 0.3 }}
          />
          <h3 className="mt-3">{t('ui:message.noFieldsYet')}</h3>
          <p className="text-muted mb-3">
            {t('ui:message.createFirstField')}
          </p>
          {!readOnly && (
            <div className="d-flex justify-content-center gap-3">
              <Button
                variant="outline-success"
                onClick={() => onOpenTemplates?.()}
                className="btn-adaptive px-4"
                title={t('ui:tooltip.generateTournament')}
              >
                <i className={`bi bi-magic me-2`} />
                <span className="btn-label-adaptive">
                  {t('ui:button.generateTournament')}
                </span>
              </Button>
              <Button
                variant="outline-primary"
                onClick={onAddField}
                className="btn-adaptive px-4"
                title={t('ui:tooltip.addField')}
              >
                <i className={`bi ${ICONS.ADD} me-2`} />
                <span className="btn-label-adaptive">
                  {t('ui:button.addField')}
                </span>
              </Button>
            </div>
          )}
        </div>
      ) : (
        <div className="fields-grid compact-actions">
          {fields.map((field) => (
            <FieldSection
              key={field.id}
              field={field}
              stages={fieldStagesMap.get(field.id) || []}
              isExpanded={expandedFieldIds?.has?.(field.id)}
            />
          ))}
        </div>
      )}
    </Card.Body>
  </Card>
);

const ListCanvas: React.FC<ListCanvasProps> = ({
  data,
  selection,
  actions,
  view,
  metadata,
  teamPool,
  results,
  swiss,
}) => {
  const {
    gamedayId,
    nodes,
    globalTeams,
    swissCompletedRounds: dataSwissCompletedRounds,
  } = data;
  const { highlightedElement } = selection;
  const {
    expandedFieldIds = new Set<string>(),
    onAddField,
    onAutoAssignOfficials,
    isAutoAssigning = false,
    readOnly = false,
  } = view;
  const {
    metadata: gamedayMetadata,
    onUpdateMetadata,
    onClearAll,
    onDeleteGameday,
    onPublishGameday,
    onUnlockGameday,
    validation,
    isRowCollapsed,
  } = metadata;
  const { resultsMode = false, gameResults = [], onSaveBulkResults, onOpenTemplates } =
    results;
  const {
    swiss: swissState,
    onProgressSwissRound,
    swissGenerating = false,
    swissResultsVersion = 0,
    progression,
    onHighlightProgressionElement,
  } = swiss;

  const { t } = useTypedTranslation(['ui']);

  const fields = useMemo(() => getFieldNodes(nodes), [nodes]);

  // Generated Swiss round count for StageSection (bare number, not the
  // whole swiss object): rounds at/below it keep their game times.
  const swissCompletedRounds =
    dataSwissCompletedRounds ?? swissState?.completedRounds?.length ?? 0;

  const getFieldStagesMap = useMemo(() => {
    const map = new Map<string, StageNode[]>();
    nodes.filter(isStageNode).forEach((stage) => {
      if (stage.parentId) {
        if (!map.has(stage.parentId)) map.set(stage.parentId, []);
        map.get(stage.parentId)!.push(stage as StageNode);
      }
    });
    map.forEach((stages) => stages.sort((a, b) => a.data.order - b.data.order));
    return map;
  }, [nodes]);

  const contextValue = useMemo(
    () => ({
      data: { ...data, swissCompletedRounds },
      selection,
      actions,
      view,
    }),
    [data, selection, actions, view, swissCompletedRounds]
  );

  const hasData = nodes.length > 0 || globalTeams.length > 0;

  // Swiss standings panel for the metadata/team-pool top row. Returns undefined
  // (so MetadataTeamPoolRow renders no wrapper) when there is no swiss state or
  // gameday id. Swiss progression (results + next round) is allowed when
  // published; structural edits stay behind readOnly. The backend draft-gates
  // setup/reset/round-times while generate/standings stay open, so passing the
  // handler here is safe for locked gamedays.
  const renderSwissPanel = () => {
    if (!swissState || gamedayId === undefined) return undefined;
    const refreshKey = (swissState.completedRounds?.length ?? 0) + swissResultsVersion;
    const onGenerateNext = !onProgressSwissRound
      ? undefined
      : () => onProgressSwissRound((swissState.completedRounds?.length ?? 0) + 1);
    return (
      <SwissStandingsPanel
        gamedayId={gamedayId}
        refreshKey={refreshKey}
        swiss={swissState}
        forceCollapsed={isRowCollapsed}
        onGenerateNext={onGenerateNext}
        generating={swissGenerating}
      />
    );
  };

  if (resultsMode) {
    return (
      <ResultsModeView
        gameResults={gameResults}
        onSaveBulkResults={onSaveBulkResults}
        t={t}
      />
    );
  }

  return (
    <DesignerListProvider value={contextValue}>
      <div className="list-canvas px-3">
        <div className="list-canvas__content">
          {/* Metadata + Team Pool Row */}
          <MetadataTeamPoolRow
            metadata={gamedayMetadata}
            gamedayId={gamedayId}
            onUpdateMetadata={onUpdateMetadata}
            onClearAll={onClearAll}
            onDeleteGameday={onDeleteGameday}
            onPublishGameday={onPublishGameday}
            onUnlockGameday={onUnlockGameday}
            validation={validation}
            readOnly={readOnly}
            hasData={hasData}
            isCollapsed={isRowCollapsed}
            onAddGlobalTeam={teamPool.onAddGlobalTeam}
            onUpdateGlobalTeam={teamPool.onUpdateGlobalTeam}
            onDeleteGlobalTeam={teamPool.onDeleteGlobalTeam}
            onReorderGlobalTeam={teamPool.onReorderGlobalTeam}
            onAddGlobalTeamGroup={teamPool.onAddGlobalTeamGroup}
            onUpdateGlobalTeamGroup={teamPool.onUpdateGlobalTeamGroup}
            onDeleteGlobalTeamGroup={teamPool.onDeleteGlobalTeamGroup}
            onReorderGlobalTeamGroup={teamPool.onReorderGlobalTeamGroup}
            getTeamUsage={teamPool.getTeamUsage}
            onAddOfficials={teamPool.onAddOfficials}
            swissPanel={renderSwissPanel()}
          />

          {/* Expert Mode: Progression Inspector — off by default, doesn't even mount when off */}
          {view.expertMode && progression && onHighlightProgressionElement && (
            <ProgressionInspectorPanel
              nodes={nodes}
              progression={progression}
              onHighlightElement={onHighlightProgressionElement}
            />
          )}

          {/* Fields Card - Full width below team pool */}
          <FieldsCard
            fields={fields}
            fieldStagesMap={getFieldStagesMap}
            expandedFieldIds={expandedFieldIds}
            readOnly={readOnly}
            highlightedElement={highlightedElement}
            hasData={hasData}
            gamedayStatus={gamedayMetadata.status}
            isAutoAssigning={isAutoAssigning}
            onAddField={onAddField}
            onAutoAssignOfficials={onAutoAssignOfficials}
            onOpenTemplates={onOpenTemplates}
            t={t}
          />
        </div>
      </div>
    </DesignerListProvider>
  );
};

export default ListCanvas;
