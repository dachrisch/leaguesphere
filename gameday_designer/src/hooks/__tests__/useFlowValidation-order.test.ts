/**
 * Order pin for the flowchart validation messages.
 *
 * The N4 FE1 extraction turns the rule functions into a registry. The order of
 * the displayed messages must not change, so this test pins the exact ordered
 * id list for a fixture that trips several error and several warning rules at
 * once: all errors first (in registry order), then all warnings.
 */

import { describe, expect, it } from 'vitest';
import { validateFlowchart } from '../useFlowValidation';
import type { FlowNode, FlowEdge, GlobalTeam } from '../../types/flowchart';

const metadata = {
  id: 1,
  name: 'Test',
  date: '2099-01-01',
  start: '10:00',
  status: 'DRAFT',
  format: '6_2',
  author: 1,
  address: '',
  season: 1,
  league: 1,
};

function field(id: string, name: string): FlowNode {
  return {
    id,
    type: 'field',
    data: { type: 'field', name, order: 0 },
    position: { x: 0, y: 0 },
  };
}

function stage(id: string, parentId: string, name: string, order: number): FlowNode {
  return {
    id,
    type: 'stage',
    parentId,
    data: {
      type: 'stage',
      name,
      category: 'preliminary',
      stageType: 'STANDARD',
      order,
      progressionMode: 'manual',
    },
    position: { x: 0, y: 0 },
  };
}

function game(
  id: string,
  parentId: string,
  standing: string,
  homeTeamId: string | null,
  awayTeamId: string | null
): FlowNode {
  return {
    id,
    type: 'game',
    parentId,
    data: {
      type: 'game',
      stage: 'Vorrunde',
      stageType: 'STANDARD',
      breakAfter: 0,
      homeTeamDynamic: null,
      awayTeamDynamic: null,
      standing,
      homeTeamId,
      awayTeamId,
      fieldId: null,
      official: null,
    },
    position: { x: 0, y: 0 },
  };
}

function team(id: string, label: string, groupId: string | null = null): GlobalTeam {
  return { id, label, groupId, order: 0 };
}

describe('validation message order', () => {
  it('lists errors before warnings, each in registry order', () => {
    const nodes: FlowNode[] = [
      field('field1', 'Feld 1'),
      // An empty field trips the unused-field warning.
      stage('stage1', 'field1', 'Vorrunde', 0),
      // Missing both team connections -> incomplete_game_inputs.
      game('game1', 'stage1', 'Spiel 1', null, null),
      // Same team on both sides -> self_play.
      game('game2', 'stage1', 'Spiel 2', 'teamA', 'teamA'),
      // Duplicate standing name -> duplicate_standings (with game2 above).
      game('game3', 'stage1', 'Spiel 2', 'teamA', 'teamB'),
    ];
    const edges: FlowEdge[] = [];
    const teams: GlobalTeam[] = [team('teamA', 'Alpha'), team('teamB', 'Beta')];

    const result = validateFlowchart(nodes, edges, teams, [], metadata);

    const errorTypes = result.errors.map((error) => error.type);
    const warningTypes = result.warnings.map((warning) => warning.type);

    expect(errorTypes).toEqual(['incomplete_game_inputs', 'self_reference']);
    expect(warningTypes).toEqual(['unassigned_field', 'duplicate_standing']);
  });

  it('keeps the empty-flowchart warnings in order', () => {
    const result = validateFlowchart([], [], [], [], metadata);

    expect(result.errors).toEqual([]);
    expect(result.warnings.map((warning) => warning.type)).toEqual([
      'unassigned_field',
      'no_teams',
      'no_games',
    ]);
  });
});
