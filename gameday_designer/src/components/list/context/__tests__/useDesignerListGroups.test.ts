/**
 * Tests for useDesignerListGroups: the grouped list-canvas values
 * ListDesignerApp hands to ListCanvas.
 */

import { describe, expect, it, vi } from 'vitest';
import { renderHook } from '@testing-library/react';

import {
  useDesignerListGroups,
  type DesignerListGroupsInput,
} from '../useDesignerListGroups';

const handlerNames = [
  'handleSelectNode',
  'handleHighlightElement',
  'handleDynamicReferenceClick',
  'handleUpdateNode',
  'handleDeleteNode',
  'handleAddStage',
  'handleAssignTeam',
  'handleSwapTeams',
  'handleUpdateGameSlot',
  'handleAddGameToGameEdge',
  'handleAddStageToGameEdge',
  'handleRemoveEdgeFromSlot',
  'addNotification',
  'handleMoveGame',
  'handleAddFieldContainer',
  'handleAddGlobalTeam',
  'handleUpdateGlobalTeam',
  'handleDeleteGlobalTeam',
  'handleReorderGlobalTeam',
  'handleAddGlobalTeamGroup',
  'handleUpdateGlobalTeamGroup',
  'handleDeleteGlobalTeamGroup',
  'handleReorderGlobalTeamGroup',
] as const;

function makeInput(overrides: Partial<DesignerListGroupsInput> = {}): DesignerListGroupsInput {
  const handlers = Object.fromEntries(handlerNames.map((n) => [n, vi.fn()]));
  return {
    id: '7',
    flowState: { nodes: [], edges: [], globalTeams: [], globalTeamGroups: [] },
    ui: {
      selectedNodeId: 'n1',
      highlightedElement: { id: 'g1', type: 'game' },
      highlightedSourceGameId: 's1',
      expandedFieldIds: new Set(['f1']),
      expandedStageIds: new Set(['s1']),
    } as unknown as DesignerListGroupsInput['ui'],
    handlers: handlers as unknown as DesignerListGroupsInput['handlers'],
    readOnly: false,
    expertMode: true,
    progressionByGameId: new Map(),
    isAutoAssigning: false,
    onShowTeamSelection: vi.fn(),
    onOpenResultModal: vi.fn(),
    onAutoAssignOfficials: vi.fn(),
    getTeamUsage: vi.fn(() => []),
    onAddOfficials: vi.fn(),
    ...overrides,
  };
}

describe('useDesignerListGroups', () => {
  it('maps the controller state and handlers into the canvas groups', () => {
    const input = makeInput();
    const h = input.handlers as unknown as Record<string, unknown>;
    const { result } = renderHook(() => useDesignerListGroups(input));
    const { data, selection, actions, view, teamPool } = result.current;

    expect(data.gamedayId).toBe(7);
    expect(data.nodes).toBe(input.flowState.nodes);
    expect(selection).toEqual({
      selectedNodeId: 'n1',
      highlightedElement: { id: 'g1', type: 'game' },
      highlightedSourceGameId: 's1',
      onSelectNode: h.handleSelectNode,
      onHighlightElement: h.handleHighlightElement,
      onDynamicReferenceClick: h.handleDynamicReferenceClick,
      onShowTeamSelection: input.onShowTeamSelection,
    });
    expect(actions.onAddGame).toBe(h.handleUpdateGameSlot);
    expect(actions.onNotify).toBe(h.addNotification);
    expect(actions.onOpenResultModal).toBe(input.onOpenResultModal);
    expect(view.expandedFieldIds).toBe(input.ui!.expandedFieldIds);
    expect(view.expandedStageIds).toBe(input.ui!.expandedStageIds);
    expect(view.onAddField).toBe(h.handleAddFieldContainer);
    expect(view.expertMode).toBe(true);
    expect(teamPool.onReorderGlobalTeamGroup).toBe(h.handleReorderGlobalTeamGroup);
    expect(teamPool.getTeamUsage).toBe(input.getTeamUsage);
    expect(teamPool.onAddOfficials).toBe(input.onAddOfficials);
  });

  it('falls back when there is no route id and no ui state yet', () => {
    const { result } = renderHook(() =>
      useDesignerListGroups(
        makeInput({ id: undefined, ui: undefined as unknown as DesignerListGroupsInput['ui'] })
      )
    );
    const { data, selection, view } = result.current;

    expect(data.gamedayId).toBeUndefined();
    expect(selection.selectedNodeId).toBeUndefined();
    expect(view.expandedFieldIds).toEqual(new Set());
    expect(view.expandedStageIds).toEqual(new Set());
  });

  it('keeps every group identical across renders with unchanged inputs', () => {
    const input = makeInput();
    const { result, rerender } = renderHook((props: DesignerListGroupsInput) =>
      useDesignerListGroups(props), { initialProps: input });
    const first = result.current;

    rerender({ ...input });

    expect(result.current.data).toBe(first.data);
    expect(result.current.selection).toBe(first.selection);
    expect(result.current.actions).toBe(first.actions);
    expect(result.current.view).toBe(first.view);
    expect(result.current.teamPool).toBe(first.teamPool);
  });
});
