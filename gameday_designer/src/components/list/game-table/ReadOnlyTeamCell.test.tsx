import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import i18n from '../../../i18n/testConfig';
import { createFieldNode, createGameNodeInStage, createStageNode, type GameNodeData } from '../../../types/flowchart';
import type { TeamReference } from '../../../types/designer';
import ReadOnlyTeamCell, { dynamicReferenceLabel } from './ReadOnlyTeamCell';

const GAME = createGameNodeInStage('game-2', 'stage-final', {
  standing: 'HF1',
  stage: 'Playoffs',
});
const FIELD = createFieldNode('field-1', { name: 'Feld 1' });
const STAGE = createStageNode('stage-rank', 'field-1', {
  name: 'Gruppenphase A',
  stageType: 'RANKING',
});

const ref = (value: TeamReference) => value;

describe('dynamicReferenceLabel', () => {
  it('labels winner, loser, rank and group rank references', async () => {
    const t = i18n.t;
    expect(dynamicReferenceLabel(ref({ type: 'winner', matchName: 'HF1' }), t)).toBe(
      'Winner HF1',
    );
    expect(dynamicReferenceLabel(ref({ type: 'loser', matchName: 'HF1' }), t)).toBe(
      'Loser HF1',
    );
    expect(
      dynamicReferenceLabel(
        ref({
          type: 'rank',
          place: 1,
          stageId: 'stage-rank',
          stageName: 'Gruppenphase A',
        }),
        t,
      ),
    ).toBe('Place 1 from Gruppenphase A');
    expect(
      dynamicReferenceLabel(
        ref({
          type: 'groupRank',
          place: 2,
          groupName: 'A',
          stageId: 'stage-rank',
          stageName: 'Gruppenphase',
        }),
        t,
      ),
    ).toBe('Place 2 in A (Gruppenphase)');

    await i18n.changeLanguage('de');
    try {
      expect(
        dynamicReferenceLabel(
          ref({
            type: 'rank',
            place: 1,
            stageId: 'stage-rank',
            stageName: 'Gruppenphase A',
          }),
          t,
        ),
      ).toBe('1. Platz Gruppenphase A');
    } finally {
      await i18n.changeLanguage('en');
    }
  });

  it('falls back to the shared display name for other references', () => {
    expect(
      dynamicReferenceLabel(ref({ type: 'static', name: 'Team Officials' }), i18n.t),
    ).toBe('Team Officials');
    expect(
      dynamicReferenceLabel(ref({ type: 'standing', place: 1, groupName: 'A' }), i18n.t),
    ).toBe('P1 A');
  });
});

describe('ReadOnlyTeamCell', () => {
  const baseProps = {
    game: GAME,
    slot: 'home' as const,
    resolvedName: 'Team A',
    isWinner: false,
    isReferencingUpstream: false,
    edges: [],
    allNodes: [FIELD, STAGE],
    onSelectNode: vi.fn(),
    onHighlightElement: vi.fn(),
    t: i18n.t,
  };

  it('shows the group place label above the resolved team', () => {
    render(
      <ReadOnlyTeamCell
        {...baseProps}
        dynamicRef={{
          type: 'rank',
          place: 1,
          stageId: 'stage-rank',
          stageName: 'Gruppenphase A',
        }}
      />,
    );

    expect(screen.getByText('Place 1 from Gruppenphase A')).toBeInTheDocument();
    expect(screen.getByText('Team A')).toBeInTheDocument();
  });

  it('keeps the reference label visible while the team is still open', () => {
    render(
      <ReadOnlyTeamCell
        {...baseProps}
        resolvedName={undefined}
        dynamicRef={{
          type: 'rank',
          place: 1,
          stageId: 'stage-rank',
          stageName: 'Gruppenphase A',
        }}
      />,
    );

    expect(screen.getByText('Place 1 from Gruppenphase A')).toBeInTheDocument();
    expect(screen.getByText(i18n.t('ui:label.tbd'))).toBeInTheDocument();
  });

  it('does not throw when a rank reference has no edge yet', async () => {
    const onDynamicReferenceClick = vi.fn();
    render(
      <ReadOnlyTeamCell
        {...baseProps}
        dynamicRef={{
          type: 'rank',
          place: 1,
          stageId: 'stage-rank',
          stageName: 'Gruppenphase A',
        }}
        onDynamicReferenceClick={onDynamicReferenceClick}
      />,
    );

    await userEvent.click(screen.getByText('Place 1 from Gruppenphase A'));
    expect(onDynamicReferenceClick).not.toHaveBeenCalled();
    expect(baseProps.onSelectNode).toHaveBeenCalledWith('game-2');
  });

  it('does not throw when an unresolved game reference has no edge', async () => {
    const onDynamicReferenceClick = vi.fn();
    render(
      <ReadOnlyTeamCell
        {...baseProps}
        dynamicRef={{ type: 'winner', matchName: 'HF1' }}
        onDynamicReferenceClick={onDynamicReferenceClick}
      />,
    );

    await userEvent.click(screen.getByText('Winner HF1'));
    expect(onDynamicReferenceClick).not.toHaveBeenCalled();
  });

  it('shows the reference and resolved team for an away-place group ref without a handler', () => {
    const dynamicRef: NonNullable<GameNodeData['awayTeamDynamic']> = {
      type: 'groupRank',
      place: 2,
      groupName: 'A',
      stageId: 'stage-rank',
      stageName: 'Gruppenphase',
    };
    render(<ReadOnlyTeamCell {...baseProps} slot="away" dynamicRef={dynamicRef} />);

    expect(screen.getByText('Place 2 in A (Gruppenphase)')).toBeInTheDocument();
  });
});
