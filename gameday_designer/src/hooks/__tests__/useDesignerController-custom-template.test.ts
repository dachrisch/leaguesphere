/**
 * Characterization tests for handleGenerateTournament's custom-template branch
 * and its helpers. Pins behaviour the complexity refactor must preserve and
 * exercises the branch arms (group scaffolding, team generation/redistribution,
 * timing, metadata fallback) introduced by the refactor.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useDesignerController } from '../useDesignerController';
import { useFlowState } from '../useFlowState';
import type { TournamentGenerationConfig } from '../../types/tournament';
import type { FlowNode, GlobalTeam, GamedayMetadata } from '../../types/flowchart';
import type { GenericTemplate } from '../../utils/templateMapper';

vi.mock('../../utils/tournamentGenerator', () => ({
  generateTournament: vi.fn(),
}));

vi.mock('../../utils/teamAssignment', () => ({
  generateTeamsForTournament: vi.fn(() => []),
  assignTeamsToTournamentGames: vi.fn(() => []),
}));

vi.mock('../../utils/templateMapper', () => ({
  genericizeFlowState: vi.fn(),
  applyGenericTemplate: vi.fn(() => ({
    nodes: [],
    edges: [],
    globalTeams: [],
    globalTeamGroups: [],
    warnings: [],
  })),
}));

vi.mock('../../trackEvent', () => ({
  trackEvent: vi.fn(),
}));

const getTemplateDetail = vi.fn();
const updateDesignerState = vi.fn();
const resetSwissTournament = vi.fn();

vi.mock('../../api/gamedayApi', () => ({
  gamedayApi: {
    getTemplateDetail: (...args: unknown[]) => getTemplateDetail(...args),
    updateDesignerState: (...args: unknown[]) => updateDesignerState(...args),
    saveTemplate: vi.fn(),
  },
}));

vi.mock('../../api/designerApi', () => ({
  designerApi: {
    resetSwissTournament: (...args: unknown[]) => resetSwissTournament(...args),
  },
}));

import { applyGenericTemplate, genericizeFlowState } from '../../utils/templateMapper';
import { gamedayApi } from '../../api/gamedayApi';
import { generateTournament } from '../../utils/tournamentGenerator';
import { generateTeamsForTournament } from '../../utils/teamAssignment';

type GenConfig = TournamentGenerationConfig & {
  generateTeams: boolean;
  autoAssignTeams: boolean;
  selectedTeams?: GlobalTeam[];
  customTemplate?: GenericTemplate;
};

const emptyStructure = { fields: [], stages: [], games: [], edges: [] } as unknown as ReturnType<
  typeof generateTournament
>;

function fullTemplate(overrides: Partial<GenericTemplate> = {}): GenericTemplate {
  return {
    id: 1,
    name: 'Custom',
    description: '',
    num_teams: 0,
    num_fields: 1,
    num_groups: 1,
    game_duration: 15,
    sharing: 'PRIVATE',
    slots: [],
    ...overrides,
  };
}

function baseConfig(overrides: Partial<GenConfig> = {}): GenConfig {
  return {
    template: { id: 'builtin', teamCount: { exact: 4 } } as unknown as GenConfig['template'],
    fieldCount: 1,
    startTime: '09:00',
    gameDuration: 15,
    breakDuration: 5,
    generateTeams: false,
    autoAssignTeams: false,
    customTemplate: { id: 1 } as GenericTemplate,
    ...overrides,
  };
}

describe('useDesignerController - custom template generation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getTemplateDetail.mockResolvedValue(fullTemplate());
    vi.mocked(generateTournament).mockReturnValue(emptyStructure);
    vi.mocked(applyGenericTemplate).mockReturnValue({
      nodes: [],
      edges: [],
      globalTeams: [],
      globalTeamGroups: [],
      warnings: [],
    });
  });

  it('applies a custom template and reports success', async () => {
    const selectedTeams: GlobalTeam[] = [{ id: 't1', label: 'T1', groupId: null, order: 0 }];

    let captured!: ReturnType<typeof useFlowState>;
    const { result } = renderHook(() => {
      const flowState = useFlowState();
      captured = { ...flowState, metadata: undefined } as unknown as typeof flowState;
      return { flowState, controller: useDesignerController(undefined, captured) };
    });
    const importStateSpy = vi.spyOn(captured, 'importState');

    await act(async () => {
      await result.current.controller.handlers.handleGenerateTournament(baseConfig({ selectedTeams }));
    });

    expect(getTemplateDetail).toHaveBeenCalledWith(1);
    expect(applyGenericTemplate).toHaveBeenCalled();
    expect(importStateSpy).toHaveBeenCalled();
    expect(result.current.controller.ui.showTournamentModal).toBe(false);
    expect(
      result.current.controller.notifications.some(
        (n) => n.type === 'success' && n.message.includes('custom template')
      )
    ).toBe(true);
  });

  it('sends the gameday id with the saved template, and omits it without one', async () => {
    vi.mocked(genericizeFlowState).mockReturnValue(fullTemplate());
    const saveTemplate = vi.mocked(gamedayApi.saveTemplate);

    const withId = renderHook(() => {
      const flowState = useFlowState();
      return useDesignerController('42', flowState);
    });
    await act(async () => {
      await withId.result.current.handlers.handleSaveTemplate('N', '', 'PRIVATE');
    });
    expect(saveTemplate).toHaveBeenLastCalledWith(
      expect.objectContaining({ gameday_id: 42 })
    );

    const withoutId = renderHook(() => {
      const flowState = useFlowState();
      return useDesignerController(undefined, flowState);
    });
    await act(async () => {
      await withoutId.result.current.handlers.handleSaveTemplate('N', '', 'PRIVATE');
    });
    expect(saveTemplate).toHaveBeenLastCalledWith(
      expect.objectContaining({ gameday_id: undefined })
    );
  });

  it('scaffolds groups from group_config, generates teams, times nodes and keeps metadata', async () => {
    getTemplateDetail.mockResolvedValue(
      fullTemplate({
        num_teams: 4,
        num_groups: 2,
        group_config: [
          { name: 'A', team_count: 2 },
          { name: 'B', team_count: 2 },
        ],
      })
    );
    vi.mocked(generateTeamsForTournament).mockReturnValue([
      { label: 'Gen 1', color: '#111' },
      { label: 'Gen 2', color: '#222' },
      { label: 'Gen 3', color: '#333' },
    ]);

    // Imported nodes: a field, an order-0 stage, a later-order stage, a stage
    // without a parent (its game is never timed), a timed game and an untimed one.
    const importedNodes: FlowNode[] = [
      { id: 'f1', type: 'field', data: { name: 'F1', order: 0 }, position: { x: 0, y: 0 } } as unknown as FlowNode,
      { id: 's1', type: 'stage', parentId: 'f1', data: { name: 'S1', order: 0, startTime: '09:00' }, position: { x: 0, y: 0 } } as unknown as FlowNode,
      { id: 's2', type: 'stage', parentId: 'f1', data: { name: 'S2', order: 1 }, position: { x: 0, y: 0 } } as unknown as FlowNode,
      { id: 's3', type: 'stage', data: { name: 'S3', order: 2 }, position: { x: 0, y: 0 } } as unknown as FlowNode,
      { id: 'g1', type: 'game', parentId: 's1', data: { standing: 'G1', duration: 30 }, position: { x: 0, y: 0 } } as unknown as FlowNode,
      { id: 'g3', type: 'game', parentId: 's3', data: { standing: 'G3', duration: 30 }, position: { x: 0, y: 0 } } as unknown as FlowNode,
    ];
    vi.mocked(applyGenericTemplate).mockReturnValue({
      nodes: importedNodes,
      edges: [],
      globalTeams: [],
      globalTeamGroups: [],
      warnings: [],
    });

    const metadata: GamedayMetadata = { id: 1, name: 'M', date: '2026-01-01', start: '09:00', status: 'DRAFT', format: '6_2', author: 1, address: 'A', season: 1, league: 1 };
    const selectedTeams: GlobalTeam[] = [{ id: 't1', label: 'T1', groupId: 'g1', order: 0 }];

    let captured!: ReturnType<typeof useFlowState>;
    const { result } = renderHook(() => {
      const flowState = useFlowState();
      captured = { ...flowState, metadata } as unknown as typeof flowState;
      return { flowState, controller: useDesignerController(undefined, captured) };
    });
    const importStateSpy = vi.spyOn(captured, 'importState');

    await act(async () => {
      await result.current.controller.handlers.handleGenerateTournament(
        baseConfig({ selectedTeams, generateTeams: true })
      );
    });

    // group_config used (2 groups), 3 generated + 1 selected = 4 teams gathered.
    expect(importStateSpy).toHaveBeenCalled();
    const preState = vi.mocked(applyGenericTemplate).mock.calls[0][1];
    expect(preState.globalTeamGroups).toHaveLength(2);
    expect(preState.globalTeams).toHaveLength(4);
    // Metadata preserved from the (overridden) flow state.
    const imported = importStateSpy.mock.calls[0][0];
    expect(imported.metadata).toBe(metadata);
    // The untimed game (g3) survives via the `?? n` fallback.
    expect(imported.nodes.some((n) => n.id === 'g3')).toBe(true);
    expect(result.current.controller.ui.showTournamentModal).toBe(false);
  });

  it('returns early from group scaffolding when groups already exist', async () => {
    getTemplateDetail.mockResolvedValue(
      fullTemplate({
        num_teams: 0,
        num_groups: 2,
        group_config: [
          { name: 'A', team_count: 2 },
          { name: 'B', team_count: 2 },
        ],
      })
    );

    const { result } = renderHook(() => {
      const flowState = useFlowState({
        globalTeamGroups: [{ id: 'keep', name: 'Existing', order: 0 }],
      });
      return { flowState, controller: useDesignerController(undefined, flowState) };
    });
    const importStateSpy = vi.spyOn(result.current.flowState, 'importState');

    await act(async () => {
      await result.current.controller.handlers.handleGenerateTournament(baseConfig());
    });

    // Existing group kept, no scaffolding from group_config (early return).
    const preState = vi.mocked(applyGenericTemplate).mock.calls[0][1];
    expect(preState.globalTeamGroups.map((g) => g.id)).toEqual(['keep']);
    expect(importStateSpy).toHaveBeenCalled();
  });

  it('falls back to an empty team pool when globalTeams is undefined (builtin path)', async () => {
    const { result } = renderHook(() => {
      const flowState = useFlowState();
      return {
        flowState,
        controller: useDesignerController(undefined, { ...flowState, globalTeams: undefined, metadata: undefined } as unknown as typeof flowState),
      };
    });

    await act(async () => {
      await result.current.controller.handlers.handleGenerateTournament(baseConfig({ customTemplate: undefined }));
    });

    expect(generateTournament).toHaveBeenCalledWith([], expect.any(Object));
    expect(result.current.controller.ui.showTournamentModal).toBe(false);
  });

  it('builtin path: scaffolds split groups, keeps metadata and skips generation when enough teams exist', async () => {
    const metadata: GamedayMetadata = { id: 1, name: 'M', date: '2026-01-01', start: '09:00', status: 'DRAFT', format: '6_2', author: 1, address: 'A', season: 1, league: 1 };
    const selectedTeams: GlobalTeam[] = [
      { id: 't1', label: 'T1', groupId: null, order: 0 },
      { id: 't2', label: 'T2', groupId: null, order: 1 },
    ];

    let captured!: ReturnType<typeof useFlowState>;
    const { result } = renderHook(() => {
      const flowState = useFlowState();
      captured = { ...flowState, metadata } as unknown as typeof flowState;
      return { flowState, controller: useDesignerController(undefined, captured) };
    });
    const importStateSpy = vi.spyOn(captured, 'importState');

    await act(async () => {
      await result.current.controller.handlers.handleGenerateTournament(
        baseConfig({
          customTemplate: undefined,
          generateTeams: true,
          autoAssignTeams: true,
          selectedTeams,
          template: {
            id: 'builtin',
            teamCount: { exact: 2 },
            stages: [{ fieldAssignment: 'split', splitCount: 2 }],
          } as unknown as GenConfig['template'],
        })
      );
    });

    // targetGroupCount 2 (>1) => "Gruppe A"/"Gruppe B" scaffolding; neededCount 0
    // => no teams generated; metadata preserved.
    expect(generateTeamsForTournament).not.toHaveBeenCalled();
    const imported = importStateSpy.mock.calls[0][0];
    expect(imported.globalTeamGroups).toHaveLength(2);
    expect(imported.metadata).toBe(metadata);
    expect(result.current.controller.ui.showTournamentModal).toBe(false);
  });
});