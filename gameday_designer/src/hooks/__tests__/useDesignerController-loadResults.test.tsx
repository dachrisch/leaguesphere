import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useDesignerController } from '../useDesignerController';
import { useFlowState } from '../useFlowState';
import { gamedayApi } from '../../api/gamedayApi';
import type { FlowState } from '../../types/flowchart';

vi.mock('../../api/gamedayApi', () => ({
  gamedayApi: {
    getDesignerState: vi.fn(),
    getGamedayGames: vi.fn(),
    updateDesignerState: vi.fn(),
  },
}));

const publishedState = (): FlowState => ({
  metadata: {
    id: 7,
    name: 'Gameday',
    date: '2026-05-01',
    start: '10:00',
    format: '6_2',
    author: 1,
    address: 'Field',
    season: 1,
    league: 1,
    status: 'PUBLISHED',
  },
  nodes: [
    {
      id: 'game-1',
      type: 'game',
      position: { x: 0, y: 0 },
      data: {
        type: 'game',
        stage: 'Vorrunde',
        stageType: 'STANDARD',
        standing: 'Spiel 1',
        fieldId: null,
        official: null,
        breakAfter: 0,
        homeTeamId: 't1',
        awayTeamId: 't2',
        homeTeamDynamic: null,
        awayTeamDynamic: null,
      },
    },
  ],
  edges: [],
  globalTeams: [],
  globalTeamGroups: [],
});

function renderController() {
  return renderHook(() => {
    const flowState = useFlowState();
    const controller = useDesignerController('7', flowState);
    return { flowState, controller };
  });
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('useDesignerController loading stored results', () => {
  it('loads scores from the games endpoint for a published gameday', async () => {
    vi.mocked(gamedayApi.getDesignerState).mockResolvedValue({
      state_data: publishedState(),
    });
    vi.mocked(gamedayApi.getGamedayGames).mockResolvedValue([
      {
        id: 10,
        designer_node_id: 'game-1',
        field: 1,
        scheduled: '10:00',
        status: 'beendet',
        halftime_score: { home: 7, away: 0 },
        final_score: { home: 14, away: 7 },
        results: [],
      },
    ]);
    const { result } = renderController();

    await act(async () => {
      await result.current.controller.handlers.loadData();
    });

    expect(gamedayApi.getGamedayGames).toHaveBeenCalledWith(7);
    const node = result.current.flowState.nodes[0];
    expect(node.type).toBe('game');
    if (node.type === 'game') {
      expect(node.data.status).toBe('COMPLETED');
      expect(node.data.halftime_score).toEqual({ home: 7, away: 0 });
      expect(node.data.final_score).toEqual({ home: 14, away: 7 });
    }
  });

  it('skips the results read when the state has no status', async () => {
    const state = publishedState();
    state.metadata = { ...state.metadata, status: undefined } as never;
    vi.mocked(gamedayApi.getDesignerState).mockResolvedValue({ state_data: state });
    const { result } = renderController();

    await act(async () => {
      await result.current.controller.handlers.loadData();
    });

    expect(gamedayApi.getGamedayGames).not.toHaveBeenCalled();
    expect(result.current.flowState.nodes).toHaveLength(1);
  });

  it('does not read results for a draft gameday', async () => {
    const draft = publishedState();
    draft.metadata = { ...draft.metadata, status: 'DRAFT' } as never;
    vi.mocked(gamedayApi.getDesignerState).mockResolvedValue({ state_data: draft });
    const { result } = renderController();

    await act(async () => {
      await result.current.controller.handlers.loadData();
    });

    expect(gamedayApi.getGamedayGames).not.toHaveBeenCalled();
    expect(result.current.flowState.nodes).toHaveLength(1);
  });

  it('still imports the canvas when the results read fails', async () => {
    vi.mocked(gamedayApi.getDesignerState).mockResolvedValue({
      state_data: publishedState(),
    });
    vi.mocked(gamedayApi.getGamedayGames).mockRejectedValue(new Error('offline'));
    const { result } = renderController();

    await act(async () => {
      await result.current.controller.handlers.loadData();
    });

    expect(result.current.flowState.nodes).toHaveLength(1);
    expect(result.current.controller.ui.isLoading).toBe(false);
  });
});
