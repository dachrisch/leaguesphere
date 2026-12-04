/**
 * Test harness: render ``MetadataTeamPoolRow`` with the flat props its tests
 * use.
 *
 * The row reads the team pool data and the highlight/team-selection
 * callbacks from ``DesignerListProvider``. This harness takes them as props,
 * as the row used to, and provides them, so the assertions stay unchanged.
 */

import React from 'react';
import MetadataTeamPoolRow from '../MetadataTeamPoolRow';
import type { MetadataTeamPoolRowProps } from '../MetadataTeamPoolRow';
import {
  DesignerListProvider,
  type DesignerDataValue,
  type DesignerSelectionValue,
} from '../list/context/DesignerListContext';
import type { FlowNode } from '../../types/flowchart';

export type LegacyMetadataTeamPoolRowProps = MetadataTeamPoolRowProps &
  Pick<DesignerDataValue, 'globalTeams' | 'globalTeamGroups'> &
  Pick<DesignerSelectionValue, 'onHighlightElement' | 'highlightedElement' | 'onShowTeamSelection'> & {
    allNodes: FlowNode[];
  };

const noop = () => {};

export const MetadataTeamPoolRowHarness: React.FC<LegacyMetadataTeamPoolRowProps> = ({
  allNodes,
  globalTeams,
  globalTeamGroups,
  onHighlightElement,
  highlightedElement,
  onShowTeamSelection,
  ...rowProps
}) => (
  <DesignerListProvider
    value={{
      data: { nodes: allNodes, edges: [], globalTeams, globalTeamGroups },
      selection: {
        selectedNodeId: null,
        highlightedElement,
        onSelectNode: noop,
        onHighlightElement,
        onDynamicReferenceClick: noop,
        onShowTeamSelection,
      },
      actions: {
        onUpdate: noop,
        onDelete: noop,
        onAddStage: noop,
        onAssignTeam: noop,
        onSwapTeams: noop,
        onAddGame: noop,
        onAddGameToGameEdge: noop,
        onAddStageToGameEdge: noop,
        onRemoveEdgeFromSlot: noop,
        onOpenResultModal: noop,
      },
      view: {},
    }}
  >
    <MetadataTeamPoolRow {...rowProps} />
  </DesignerListProvider>
);
