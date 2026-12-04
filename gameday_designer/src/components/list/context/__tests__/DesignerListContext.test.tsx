/**
 * Tests for the list canvas context and the API seam hook.
 */

import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';

import {
  DesignerListProvider,
  useDesignerActions,
  useDesignerData,
  useDesignerSelection,
  useDesignerView,
  type DesignerListContextValue,
} from '../DesignerListContext';
import {
  liveDesignerActionsApi,
  useDesignerActions as useDesignerApiActions,
} from '../../../../hooks/api/useDesignerActions';
import { designerApi } from '../../../../api/designerApi';
import { gamedayApi } from '../../../../api/gamedayApi';

function value(): DesignerListContextValue {
  return {
    data: {
      nodes: [],
      edges: [],
      globalTeams: [],
      globalTeamGroups: [],
      gamedayId: 7,
    },
    selection: {
      selectedNodeId: 'n1',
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
    },
    view: { readOnly: true, expertMode: false },
  };
}

function Probe() {
  const data = useDesignerData();
  const selection = useDesignerSelection();
  const actions = useDesignerActions();
  const view = useDesignerView();
  return (
    <div>
      <span data-testid="gameday">{data.gamedayId}</span>
      <span data-testid="selected">{selection.selectedNodeId}</span>
      <span data-testid="has-update">{typeof actions.onUpdate}</span>
      <span data-testid="read-only">{String(view.readOnly)}</span>
    </div>
  );
}

describe('DesignerListContext', () => {
  it('exposes each group through its own hook', () => {
    render(
      <DesignerListProvider value={value()}>
        <Probe />
      </DesignerListProvider>
    );

    expect(screen.getByTestId('gameday')).toHaveTextContent('7');
    expect(screen.getByTestId('selected')).toHaveTextContent('n1');
    expect(screen.getByTestId('has-update')).toHaveTextContent('function');
    expect(screen.getByTestId('read-only')).toHaveTextContent('true');
  });

  it('fails loudly when a component is rendered outside the provider', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    expect(() => render(<Probe />)).toThrow(/DesignerListProvider is missing/);
    spy.mockRestore();
  });
});

describe('useDesignerActions (API seam)', () => {
  function ApiProbe() {
    const api = useDesignerApiActions();
    return <span data-testid="publish">{typeof api.publish}</span>;
  }

  it('returns the injected api', () => {
    const injected = { ...liveDesignerActionsApi, publish: vi.fn() };
    function Injected() {
      const api = useDesignerApiActions(injected);
      api.publish(1);
      return null;
    }
    render(<Injected />);
    expect(injected.publish).toHaveBeenCalledWith(1);
  });

  it('defaults to the live api', () => {
    render(<ApiProbe />);
    expect(screen.getByTestId('publish')).toHaveTextContent('function');
  });

  it('forwards to the real modules at call time (spy-able)', async () => {
    const spy = vi
      .spyOn(gamedayApi, 'publish')
      .mockResolvedValue(undefined as never);
    await liveDesignerActionsApi.publish(3);
    expect(spy).toHaveBeenCalledWith(3);
    spy.mockRestore();
  });

  it('forwards the designer module calls too', async () => {
    const spy = vi
      .spyOn(designerApi, 'generateSwissRound')
      .mockResolvedValue({ round: 2 } as never);
    await liveDesignerActionsApi.generateSwissRound(3);
    expect(spy).toHaveBeenCalledWith(3, undefined);
    spy.mockRestore();
  });
});
