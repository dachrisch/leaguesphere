/**
 * Test harness: render a list section with the flat props its tests use.
 *
 * ``FieldSection`` and ``StageSection`` read the
 * shared canvas values (nodes, selection, editing callbacks, view flags) from
 * ``DesignerListProvider`` and take only their local values as props. The
 * component tests keep their flat prop objects: each harness here splits the
 * flat props into the context value and the remaining component props, so the
 * assertions stay unchanged.
 */

import React from 'react';
import FieldSection from '../FieldSection';
import type { FieldSectionProps } from '../FieldSection';
import StageSection from '../StageSection';
import type { StageSectionProps } from '../StageSection';
import {
  DesignerListProvider,
  type DesignerActionsValue,
  type DesignerDataValue,
  type DesignerListContextValue,
  type DesignerSelectionValue,
  type DesignerViewValue,
} from '../context/DesignerListContext';
import type { FlowNode } from '../../../types/flowchart';

/** The shared values the sections used to take as props. */
interface SharedSectionProps
  extends Omit<DesignerDataValue, 'nodes'>,
    Partial<Pick<DesignerSelectionValue, 'onShowTeamSelection'>>,
    Omit<DesignerSelectionValue, 'onShowTeamSelection'>,
    Omit<DesignerActionsValue, 'onAddStage'>,
    Pick<DesignerViewValue, 'readOnly' | 'expertMode' | 'progressionByGameId'> {
  allNodes: FlowNode[];
}

export type LegacyStageSectionProps = StageSectionProps & SharedSectionProps;

export type LegacyFieldSectionProps = FieldSectionProps &
  SharedSectionProps &
  Pick<DesignerActionsValue, 'onAddStage'> & {
    expandedStageIds: Set<string>;
  };

const noop = () => {};

function contextValue(
  props: Partial<SharedSectionProps> & {
    onAddStage?: DesignerActionsValue['onAddStage'];
    expandedStageIds?: Set<string>;
  }
): DesignerListContextValue {
  return {
    data: {
      nodes: props.allNodes ?? [],
      edges: props.edges ?? [],
      globalTeams: props.globalTeams ?? [],
      globalTeamGroups: props.globalTeamGroups ?? [],
      gamedayId: props.gamedayId,
      swissCompletedRounds: props.swissCompletedRounds,
    },
    selection: {
      selectedNodeId: props.selectedNodeId ?? null,
      highlightedElement: props.highlightedElement,
      highlightedSourceGameId: props.highlightedSourceGameId,
      onSelectNode: props.onSelectNode ?? noop,
      onHighlightElement: props.onHighlightElement ?? noop,
      onDynamicReferenceClick: props.onDynamicReferenceClick ?? noop,
      onShowTeamSelection: props.onShowTeamSelection ?? noop,
    },
    actions: {
      onUpdate: props.onUpdate ?? noop,
      onDelete: props.onDelete ?? noop,
      onAddStage: props.onAddStage ?? noop,
      onAssignTeam: props.onAssignTeam ?? noop,
      onSwapTeams: props.onSwapTeams ?? noop,
      onAddGame: props.onAddGame ?? noop,
      onAddGameToGameEdge: props.onAddGameToGameEdge ?? noop,
      onAddStageToGameEdge: props.onAddStageToGameEdge ?? noop,
      onRemoveEdgeFromSlot: props.onRemoveEdgeFromSlot ?? noop,
      onOpenResultModal: props.onOpenResultModal ?? noop,
      onNotify: props.onNotify,
      onMoveGame: props.onMoveGame,
    },
    view: {
      readOnly: props.readOnly,
      expertMode: props.expertMode,
      progressionByGameId: props.progressionByGameId,
      expandedStageIds: props.expandedStageIds,
    },
  };
}

export const FieldSectionHarness: React.FC<LegacyFieldSectionProps> = (props) => (
  <DesignerListProvider value={contextValue(props)}>
    <FieldSection field={props.field} stages={props.stages} isExpanded={props.isExpanded} />
  </DesignerListProvider>
);

export const StageSectionHarness: React.FC<LegacyStageSectionProps> = (props) => (
  <DesignerListProvider value={contextValue(props)}>
    <StageSection stage={props.stage} isExpanded={props.isExpanded} />
  </DesignerListProvider>
);
