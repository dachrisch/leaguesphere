/**
 * Tests for the FE6 API seam hooks under ``hooks/api``.
 *
 * Each hook returns an injected api, defaults to its live object, and the
 * live object forwards every call to the real api module **at call time**
 * with the arguments exactly as given (no padded ``undefined``), so module
 * spies and mocks keep working.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderHook } from '@testing-library/react';

import { designerApi } from '../../../api/designerApi';
import { gamedayApi } from '../../../api/gamedayApi';
import { liveDashboardActionsApi, useDashboardActions } from '../useDashboardActions';
import {
  liveGamedayMetadataActionsApi,
  useGamedayMetadataActions,
} from '../useGamedayMetadataActions';
import { liveMigrationActionsApi, useMigrationActions } from '../useMigrationActions';
import {
  liveSwissStandingsActionsApi,
  useSwissStandingsActions,
} from '../useSwissStandingsActions';
import {
  liveTeamSelectionActionsApi,
  useTeamSelectionActions,
} from '../useTeamSelectionActions';
import {
  liveTemplateLibraryActionsApi,
  useTemplateLibraryActions,
} from '../useTemplateLibraryActions';

type AnyApi = Record<string, (...args: never[]) => unknown>;

interface HookCase {
  name: string;
  hook: (api?: never) => unknown;
  live: AnyApi;
  module: AnyApi;
  calls: Record<string, unknown[]>;
}

const CASES: HookCase[] = [
  {
    name: 'useDashboardActions',
    hook: useDashboardActions as HookCase['hook'],
    live: liveDashboardActionsApi as unknown as AnyApi,
    module: gamedayApi as unknown as AnyApi,
    calls: {
      listGamedays: [{ search: 'x', has_designer_state: true }],
      getGameday: [4],
      createGameday: [{ name: 'n' }],
      deleteGameday: [4],
      listSeasons: [],
      listLeagues: [],
    },
  },
  {
    name: 'useGamedayMetadataActions',
    hook: useGamedayMetadataActions as HookCase['hook'],
    live: liveGamedayMetadataActionsApi as unknown as AnyApi,
    module: gamedayApi as unknown as AnyApi,
    calls: {
      listSeasons: [],
      listLeagues: [],
      getGameday: [4],
      patchGameday: [4, { resource_urls: [] }],
    },
  },
  {
    name: 'useMigrationActions',
    hook: useMigrationActions as HookCase['hook'],
    live: liveMigrationActionsApi as unknown as AnyApi,
    module: gamedayApi as unknown as AnyApi,
    calls: {
      getMigrationPlan: [4],
      getGameday: [4],
      updateDesignerState: [4, { nodes: [], edges: [] }],
    },
  },
  {
    name: 'useSwissStandingsActions',
    hook: useSwissStandingsActions as HookCase['hook'],
    live: liveSwissStandingsActionsApi as unknown as AnyApi,
    module: designerApi as unknown as AnyApi,
    calls: { getSwissStandings: [4] },
  },
  {
    name: 'useTeamSelectionActions',
    hook: useTeamSelectionActions as HookCase['hook'],
    live: liveTeamSelectionActionsApi as unknown as AnyApi,
    module: designerApi as unknown as AnyApi,
    calls: { getLeagueTeams: [4, { allTeams: true }] },
  },
  {
    name: 'useTemplateLibraryActions',
    hook: useTemplateLibraryActions as HookCase['hook'],
    live: liveTemplateLibraryActionsApi as unknown as AnyApi,
    module: designerApi as unknown as AnyApi,
    calls: {
      listTemplates: [{ sharing: 'personal' }],
      cloneTemplate: [4, { new_name: 'c' }],
      deleteTemplate: [4],
      createTeamsBulk: [2],
      getLeagueTeams: [4],
      getConfig: [],
    },
  },
];

afterEach(() => {
  vi.restoreAllMocks();
});

describe.each(CASES)('$name', ({ hook, live, module, calls }) => {
  it('defaults to the live api', () => {
    const { result } = renderHook(() => hook());
    expect(result.current).toBe(live);
  });

  it('returns an injected api', () => {
    const injected = { stub: vi.fn() } as never;
    const { result } = renderHook(() => hook(injected));
    expect(result.current).toBe(injected);
  });

  it('covers exactly the members it forwards', () => {
    expect(Object.keys(live).sort()).toEqual(Object.keys(calls).sort());
  });

  it.each(Object.entries(calls))(
    'forwards %s to the api module at call time with the same arguments',
    async (member, args) => {
      const result = { ok: member };
      const spy = vi
        .spyOn(module, member as never)
        .mockResolvedValue(result as never);

      await expect(live[member](...(args as never[]))).resolves.toBe(result);

      expect(spy).toHaveBeenCalledTimes(1);
      expect(spy.mock.calls[0]).toEqual(args);
    }
  );
});
