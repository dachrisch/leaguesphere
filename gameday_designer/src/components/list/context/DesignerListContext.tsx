/**
 * The list canvas context.
 *
 * The canvas used to pass ~59 props from ``ListDesignerApp`` -> ``ListCanvas``
 * -> ``FieldSection`` -> ``StageSection`` -> ``GameTable``. The shared values
 * are grouped here instead:
 *
 * - ``data``      - nodes/edges/team pool and the gameday ids
 * - ``selection`` - selected node + highlight state and their callbacks
 * - ``actions``   - the editing callbacks
 * - ``view``      - read-only / expert-mode / progression flags
 *
 * ``ListDesignerApp`` builds one value and provides it; the sections read only
 * the group they need. Local props (the field/stage/games shown, expansion)
 * stay normal props, so the components remain testable in isolation by
 * wrapping them in ``DesignerListProvider``.
 */

import { createContext, useContext } from 'react';
import type { ReactNode } from 'react';
import type {
  FlowNode,
  FlowEdge,
  GlobalTeam,
  GlobalTeamGroup,
  HighlightedElement,
} from '../../../types/flowchart';
import type { NotificationType } from '../../../types/designer';
import type { GameProgressionCellResult } from '../../../types/progression';

export interface DesignerDataValue {
  nodes: FlowNode[];
  edges: FlowEdge[];
  globalTeams: GlobalTeam[];
  globalTeamGroups: GlobalTeamGroup[];
  gamedayId?: number;
  /** Generated Swiss round count; later rounds are future-only placeholders. */
  swissCompletedRounds?: number;
}

export type TeamSelectionMode = 'group' | 'replace' | 'official' | 'home' | 'away';

export interface DesignerSelectionValue {
  selectedNodeId: string | null;
  highlightedElement?: HighlightedElement | null;
  highlightedSourceGameId?: string | null;
  onSelectNode: (nodeId: string | null) => void;
  onHighlightElement: (id: string, type: HighlightedElement['type']) => void;
  onDynamicReferenceClick: (sourceGameId: string) => void;
  onShowTeamSelection: (
    id: string,
    mode: TeamSelectionMode
  ) => void;
}

export interface DesignerActionsValue {
  onUpdate: (nodeId: string, data: Record<string, unknown>) => void;
  onDelete: (nodeId: string) => void;
  onAddStage: (fieldId: string) => void;
  onAssignTeam: (gameId: string, teamId: string, slot: 'home' | 'away') => void;
  onSwapTeams: (gameId: string) => void;
  onAddGame: (stageId: string) => void;
  onAddGameToGameEdge: (
    sourceGameId: string,
    outputType: 'winner' | 'loser',
    targetGameId: string,
    targetSlot: 'home' | 'away'
  ) => void;
  onAddStageToGameEdge: (
    sourceStageId: string,
    sourceRank: number,
    targetGameId: string,
    targetSlot: 'home' | 'away',
    sourceGroup?: string
  ) => void;
  onRemoveEdgeFromSlot: (
    targetGameId: string,
    targetSlot: 'home' | 'away'
  ) => void;
  onOpenResultModal: (gameId: string) => void;
  onNotify?: (message: string, type: NotificationType, title?: string) => void;
  onMoveGame?: (gameId: string, targetStageId: string) => void;
}

export interface DesignerViewValue {
  readOnly?: boolean;
  expertMode?: boolean;
  progressionByGameId?: Map<string, GameProgressionCellResult>;
  /** Expanded container ids (fields/stages) — the disclosure state. */
  expandedFieldIds?: Set<string>;
  expandedStageIds?: Set<string>;
  onAddField?: () => void;
  onAutoAssignOfficials?: () => void;
  isAutoAssigning?: boolean;
}

export interface DesignerListContextValue {
  data: DesignerDataValue;
  selection: DesignerSelectionValue;
  actions: DesignerActionsValue;
  view: DesignerViewValue;
}

const DesignerListContext = createContext<DesignerListContextValue | null>(null);

export function DesignerListProvider({
  value,
  children,
}: {
  value: DesignerListContextValue;
  children: ReactNode;
}) {
  return (
    <DesignerListContext.Provider value={value}>
      {children}
    </DesignerListContext.Provider>
  );
}

function useDesignerListContext(): DesignerListContextValue {
  const value = useContext(DesignerListContext);
  if (value === null) {
    throw new Error(
      'DesignerListProvider is missing: render the list canvas inside it.'
    );
  }
  return value;
}

export function useDesignerData(): DesignerDataValue {
  return useDesignerListContext().data;
}

export function useDesignerSelection(): DesignerSelectionValue {
  return useDesignerListContext().selection;
}

export function useDesignerActions(): DesignerActionsValue {
  return useDesignerListContext().actions;
}

export function useDesignerView(): DesignerViewValue {
  return useDesignerListContext().view;
}
