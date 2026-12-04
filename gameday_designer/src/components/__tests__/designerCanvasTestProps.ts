/**
 * Test helper: build the grouped ``ListCanvas`` props from a flat override
 * object.
 *
 * The component takes eight grouped values (data/selection/actions/view/
 * metadata/teamPool/results/swiss); the component tests override single flat
 * keys (``nodes``, ``readOnly``, ``swiss`` …). This helper maps a flat override
 * into the matching group so the tests stay readable.
 */

import { vi } from 'vitest';
import type { ListCanvasProps } from '../ListCanvas';

type FlatOverrides = Record<string, unknown>;

const DATA_KEYS = new Set([
  'gamedayId',
  'nodes',
  'edges',
  'globalTeams',
  'globalTeamGroups',
  'swissCompletedRounds',
]);

const SELECTION_KEYS = new Set([
  'selectedNodeId',
  'highlightedElement',
  'highlightedSourceGameId',
  'onSelectNode',
  'onHighlightElement',
  'onDynamicReferenceClick',
  'onShowTeamSelection',
]);

const ACTION_KEYS = new Set([
  'onUpdate',
  'onDelete',
  'onAddStage',
  'onAssignTeam',
  'onSwapTeams',
  'onAddGame',
  'onAddGameToGameEdge',
  'onAddStageToGameEdge',
  'onRemoveEdgeFromSlot',
  'onOpenResultModal',
  'onNotify',
  'onMoveGame',
]);

const VIEW_KEYS = new Set([
  'readOnly',
  'expertMode',
  'progressionByGameId',
  'expandedFieldIds',
  'expandedStageIds',
  'onAddField',
  'onAutoAssignOfficials',
  'isAutoAssigning',
]);

const METADATA_KEYS = new Set([
  'metadata',
  'onUpdateMetadata',
  'onClearAll',
  'onDeleteGameday',
  'onPublishGameday',
  'onUnlockGameday',
  'validation',
  'isRowCollapsed',
]);

const TEAM_POOL_KEYS = new Set([
  'onAddGlobalTeam',
  'onUpdateGlobalTeam',
  'onDeleteGlobalTeam',
  'onReorderGlobalTeam',
  'onAddGlobalTeamGroup',
  'onUpdateGlobalTeamGroup',
  'onDeleteGlobalTeamGroup',
  'onReorderGlobalTeamGroup',
  'getTeamUsage',
  'onAddOfficials',
]);

const RESULT_KEYS = new Set([
  'resultsMode',
  'gameResults',
  'onSaveBulkResults',
  'onOpenTemplates',
]);

const SWISS_KEYS = new Set([
  'swiss',
  'onProgressSwissRound',
  'swissGenerating',
  'swissResultsVersion',
  'progression',
  'onHighlightProgressionElement',
]);

export function defaultDesignerCanvasProps(): ListCanvasProps {
  return {
    data: {
      gamedayId: 1,
      nodes: [],
      edges: [],
      globalTeams: [],
      globalTeamGroups: [],
    },
    selection: {
      selectedNodeId: null,
      highlightedElement: null,
      highlightedSourceGameId: null,
      onSelectNode: vi.fn(),
      onHighlightElement: vi.fn(),
      onDynamicReferenceClick: vi.fn(),
      onShowTeamSelection: vi.fn(),
    },
    actions: {
      onUpdate: vi.fn(),
      onDelete: vi.fn(),
      onAddStage: vi.fn(),
      onAssignTeam: vi.fn(),
      onSwapTeams: vi.fn(),
      onAddGame: vi.fn(),
      onAddGameToGameEdge: vi.fn(),
      onAddStageToGameEdge: vi.fn(),
      onRemoveEdgeFromSlot: vi.fn(),
      onOpenResultModal: vi.fn(),
      onNotify: vi.fn(),
    },
    view: {
      readOnly: false,
      expandedFieldIds: new Set(),
      expandedStageIds: new Set(),
      onAddField: vi.fn(),
    },
    metadata: {
      metadata: {
        id: 1,
        name: 'Test Gameday',
        date: '2025-01-01',
        start: '10:00',
        format: 'tournament',
        author: 1,
        address: 'Test Venue',
        season: 1,
        league: 1,
        status: 'DRAFT',
      },
      onUpdateMetadata: vi.fn(),
      onClearAll: vi.fn(),
      onDeleteGameday: vi.fn(),
      onPublishGameday: vi.fn(),
      onUnlockGameday: vi.fn(() => Promise.resolve()),
      validation: { isValid: true, errors: [], warnings: [] },
      isRowCollapsed: false,
    },
    teamPool: {
      onAddGlobalTeam: vi.fn(),
      onUpdateGlobalTeam: vi.fn(),
      onDeleteGlobalTeam: vi.fn(),
      onReorderGlobalTeam: vi.fn(),
      onAddGlobalTeamGroup: vi.fn(),
      onUpdateGlobalTeamGroup: vi.fn(),
      onDeleteGlobalTeamGroup: vi.fn(),
      onReorderGlobalTeamGroup: vi.fn(),
      getTeamUsage: vi.fn(() => []),
    },
    results: {},
    swiss: {},
  };
}

export function makeDesignerCanvasProps(
  overrides: FlatOverrides = {}
): ListCanvasProps {
  const base = defaultDesignerCanvasProps();
  const groups = {
    data: { ...base.data },
    selection: { ...base.selection },
    actions: { ...base.actions },
    view: { ...base.view },
    metadata: { ...base.metadata },
    teamPool: { ...base.teamPool },
    results: { ...base.results },
    swiss: { ...base.swiss },
  };

  for (const [key, value] of Object.entries(overrides)) {
    if (DATA_KEYS.has(key)) {
      (groups.data as Record<string, unknown>)[key] = value;
    } else if (SELECTION_KEYS.has(key)) {
      (groups.selection as Record<string, unknown>)[key] = value;
    } else if (ACTION_KEYS.has(key)) {
      (groups.actions as Record<string, unknown>)[key] = value;
    } else if (VIEW_KEYS.has(key)) {
      (groups.view as Record<string, unknown>)[key] = value;
    } else if (METADATA_KEYS.has(key)) {
      (groups.metadata as Record<string, unknown>)[key] = value;
    } else if (TEAM_POOL_KEYS.has(key)) {
      (groups.teamPool as Record<string, unknown>)[key] = value;
    } else if (RESULT_KEYS.has(key)) {
      (groups.results as Record<string, unknown>)[key] = value;
    } else if (SWISS_KEYS.has(key)) {
      (groups.swiss as Record<string, unknown>)[key] = value;
    } else {
      throw new Error(`Unknown ListCanvas prop override: ${key}`);
    }
  }

  return groups;
}
