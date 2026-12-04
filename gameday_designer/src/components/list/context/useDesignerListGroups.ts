/**
 * Builds the grouped list-canvas values ``ListDesignerApp`` hands to
 * ``ListCanvas``: the four context groups (data / selection / actions / view)
 * and the team-pool callbacks.
 *
 * The groups used to be object literals in ``ListDesignerApp``'s JSX, rebuilt
 * on every render. Here each group is memoized, so ``DesignerListProvider``
 * only publishes a new value when something in it changed and the memoized
 * sections (``FieldSection``/``StageSection``) skip renders as before.
 */

import { useMemo } from 'react';
import type { useDesignerController } from '../../../hooks/useDesignerController';
import type { FlowState } from '../../../types/flowchart';
import type { GameProgressionCellResult } from '../../../types/progression';
import type { ListCanvasProps } from '../../ListCanvas';

type DesignerController = ReturnType<typeof useDesignerController>;

export interface DesignerListGroupsInput {
  /** Route id of the gameday (``undefined`` before routing resolves). */
  id: string | undefined;
  flowState: Pick<FlowState, 'nodes' | 'edges' | 'globalTeams' | 'globalTeamGroups'>;
  ui: DesignerController['ui'];
  handlers: DesignerController['handlers'];
  readOnly: boolean;
  expertMode: boolean;
  progressionByGameId: Map<string, GameProgressionCellResult> | undefined;
  isAutoAssigning: boolean;
  onShowTeamSelection: ListCanvasProps['selection']['onShowTeamSelection'];
  onOpenResultModal: ListCanvasProps['actions']['onOpenResultModal'];
  onAutoAssignOfficials: () => void;
  getTeamUsage: ListCanvasProps['teamPool']['getTeamUsage'];
  onAddOfficials: () => void;
}

export function useDesignerListGroups({
  id,
  flowState,
  ui,
  handlers,
  readOnly,
  expertMode,
  progressionByGameId,
  isAutoAssigning,
  onShowTeamSelection,
  onOpenResultModal,
  onAutoAssignOfficials,
  getTeamUsage,
  onAddOfficials,
}: DesignerListGroupsInput): Pick<
  ListCanvasProps,
  'data' | 'selection' | 'actions' | 'view' | 'teamPool'
> {
  const data = useMemo(
    () => ({
      gamedayId: id ? parseInt(id) : undefined,
      nodes: flowState.nodes,
      edges: flowState.edges,
      globalTeams: flowState.globalTeams,
      globalTeamGroups: flowState.globalTeamGroups,
    }),
    [id, flowState.nodes, flowState.edges, flowState.globalTeams, flowState.globalTeamGroups]
  );

  const selection = useMemo(
    () => ({
      selectedNodeId: ui?.selectedNodeId,
      highlightedElement: ui?.highlightedElement,
      highlightedSourceGameId: ui?.highlightedSourceGameId,
      onSelectNode: handlers.handleSelectNode,
      onHighlightElement: handlers.handleHighlightElement,
      onDynamicReferenceClick: handlers.handleDynamicReferenceClick,
      onShowTeamSelection,
    }),
    [
      ui?.selectedNodeId,
      ui?.highlightedElement,
      ui?.highlightedSourceGameId,
      handlers.handleSelectNode,
      handlers.handleHighlightElement,
      handlers.handleDynamicReferenceClick,
      onShowTeamSelection,
    ]
  );

  const actions = useMemo(
    () => ({
      onUpdate: handlers.handleUpdateNode,
      onDelete: handlers.handleDeleteNode,
      onAddStage: handlers.handleAddStage,
      onAssignTeam: handlers.handleAssignTeam,
      onSwapTeams: handlers.handleSwapTeams,
      onAddGame: handlers.handleUpdateGameSlot,
      onAddGameToGameEdge: handlers.handleAddGameToGameEdge,
      onAddStageToGameEdge: handlers.handleAddStageToGameEdge,
      onRemoveEdgeFromSlot: handlers.handleRemoveEdgeFromSlot,
      onOpenResultModal,
      onNotify: handlers.addNotification,
      onMoveGame: handlers.handleMoveGame,
    }),
    [handlers, onOpenResultModal]
  );

  const view = useMemo(
    () => ({
      readOnly,
      expertMode,
      progressionByGameId,
      expandedFieldIds: ui?.expandedFieldIds || new Set<string>(),
      expandedStageIds: ui?.expandedStageIds || new Set<string>(),
      onAddField: handlers.handleAddFieldContainer,
      onAutoAssignOfficials,
      isAutoAssigning,
    }),
    [
      readOnly,
      expertMode,
      progressionByGameId,
      ui?.expandedFieldIds,
      ui?.expandedStageIds,
      handlers.handleAddFieldContainer,
      onAutoAssignOfficials,
      isAutoAssigning,
    ]
  );

  const teamPool = useMemo(
    () => ({
      onAddGlobalTeam: handlers.handleAddGlobalTeam,
      onUpdateGlobalTeam: handlers.handleUpdateGlobalTeam,
      onDeleteGlobalTeam: handlers.handleDeleteGlobalTeam,
      onReorderGlobalTeam: handlers.handleReorderGlobalTeam,
      onAddGlobalTeamGroup: handlers.handleAddGlobalTeamGroup,
      onUpdateGlobalTeamGroup: handlers.handleUpdateGlobalTeamGroup,
      onDeleteGlobalTeamGroup: handlers.handleDeleteGlobalTeamGroup,
      onReorderGlobalTeamGroup: handlers.handleReorderGlobalTeamGroup,
      getTeamUsage,
      onAddOfficials,
    }),
    [handlers, getTeamUsage, onAddOfficials]
  );

  return { data, selection, actions, view, teamPool };
}
