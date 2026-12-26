/**
 * Plays the built-in templates to the end (bug 1 of #3423): no result may ever
 * send a team into a game against itself or make it officiate its own game.
 */

import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import i18n from '../../i18n/config';
import { useDesignerController } from '../../hooks/useDesignerController';
import { useFlowState } from '../../hooks/useFlowState';
import { checkProgressionReferences } from '../../hooks/validation/progression';
import type { FlowEdge, FlowNode, FlowState, GameNode, GlobalTeam } from '../../types/flowchart';
import { isGameNode, isStageNode } from '../../types/flowchart';
import type { TournamentTemplate } from '../../types/tournament';
import { simulateProgression } from '../progressionSimulator';
import { applyGenericTemplate, genericizeFlowState } from '../templateMapper';
import { parseTime } from '../timeCalculation';
import { generateTournament } from '../tournamentGenerator';
import { getAllTemplates, TEMPLATE_F6_2_2, TEMPLATE_F8_2_3 } from '../tournamentTemplates';

vi.mock('../../trackEvent', () => ({ trackEvent: vi.fn() }));

type Graph = { nodes: FlowNode[]; edges: FlowEdge[]; globalTeams: GlobalTeam[] };
type Fixture = { home: string; away: string; official: string; startTime: string; duration: number };

/** Generates the template through the designer, as a click on "generate" does. */
async function generate(template: TournamentTemplate, fieldCount: number, autoAssignTeams = true): Promise<FlowState> {
  const { result } = renderHook(() => {
    const flow = useFlowState();
    return { flow, controller: useDesignerController(undefined, flow) };
  });
  await act(async () => {
    await result.current.controller.handlers.handleGenerateTournament({
      template,
      fieldCount,
      startTime: '10:00',
      gameDuration: 30, // keeps 24 games on one field within a day
      breakDuration: 5,
      generateTeams: true,
      autoAssignTeams,
    });
  });
  act(() => {
    vi.runAllTimers();
  });
  return result.current.flow.exportState();
}

/** Plays every game; `strength` lists the team labels from best to worst. */
function play({ nodes, edges, globalTeams }: Graph, strength: string[]): Map<string, Fixture> {
  let current = nodes;
  for (;;) {
    const { cellsByGameId } = simulateProgression(current, edges, globalTeams);
    let played = 0;
    current = current.map((node) => {
      const cell = cellsByGameId.get(node.id);
      if (!isGameNode(node) || node.data.status === 'COMPLETED') return node;
      if (cell?.home.basis !== 'actual' || cell.away.basis !== 'actual') return node;
      played += 1;
      const homeWins = strength.indexOf(cell.home.teamLabel!) < strength.indexOf(cell.away.teamLabel!);
      const final_score = homeWins ? { home: 20, away: 6 } : { home: 6, away: 20 };
      return { ...node, data: { ...node.data, status: 'COMPLETED', final_score } } as GameNode;
    });
    if (played > 0) continue;

    return new Map(
      current.filter(isGameNode).map((game) => {
        const cell = cellsByGameId.get(game.id)!;
        return [
          game.data.standing,
          {
            home: cell.home.teamLabel!,
            away: cell.away.teamLabel!,
            official: globalTeams.find((team) => team.id === cell.official.teamLabel)?.label ?? cell.official.teamLabel!,
            startTime: game.data.startTime!,
            duration: game.data.duration!,
          },
        ];
      })
    );
  }
}

/** Different orders of strength; the first keeps the generated order, so group A's first team is unbeaten. */
function strengthOrders(labels: string[]): string[][] {
  const rotations = labels.map((_, i) => [...labels.slice(i), ...labels.slice(0, i)]);
  const interleaved = labels.filter((_, i) => i % 2 === 0).concat(labels.filter((_, i) => i % 2 === 1));
  return [...rotations, ...rotations.map((r) => [...r].reverse()), interleaved];
}

function expectConflictFree(fixtures: Map<string, Fixture>, labels: string[]) {
  const games = [...fixtures.entries()];
  for (const [name, { home, away, official }] of games) {
    expect(labels, `${name} home`).toContain(home);
    expect(labels, `${name} away`).toContain(away);
    expect(labels, `${name} official`).toContain(official);
    expect(new Set([home, away, official]).size, `${name}: ${home} - ${away}, official ${official}`).toBe(3);
  }
  games.forEach(([name, a], i) =>
    games.slice(i + 1).forEach(([otherName, b]) => {
      const [startA, startB] = [parseTime(a.startTime), parseTime(b.startTime)];
      if (startA >= startB + b.duration || startB >= startA + a.duration) return;
      const teams = [a.home, a.away, a.official, b.home, b.away, b.official];
      expect(new Set(teams).size, `${name} and ${otherName} at the same time`).toBe(6);
    })
  );
}

const bracketTemplates = getAllTemplates().filter((t) => t.id !== 'SWISS');
const variants = bracketTemplates.flatMap((template) =>
  template.fieldOptions.map((fieldCount) => [template.id, fieldCount, template] as const)
);

describe('built-in templates played to the end', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it.each(variants)('%s on %i field(s) never pairs a team with itself or its own official', async (_id, fields, template) => {
    const state = await generate(template, fields);
    const labels = state.globalTeams.map((team) => team.label);

    for (const strength of strengthOrders(labels)) {
      const fixtures = play(state, strength);
      expectConflictFree(fixtures, labels);
      expect(fixtures.get('Final')!.home === strength[0] || fixtures.get('Final')!.away === strength[0]).toBe(true);
    }
  });

  it.each(variants)('%s on %i field(s) wires every playoff slot to exactly one existing source', async (_id, fields, template) => {
    const { nodes, edges } = await generate(template, fields);
    const slots = edges.map((edge) => `${edge.target}:${edge.targetHandle}`);

    expect(new Set(slots).size).toBe(slots.length);
    expect(checkProgressionReferences(nodes, edges)).toEqual([]);
    // Rank sources are only offered for ranking stages in the editor.
    const rankSources = nodes.filter((n) => edges.some((e) => e.type === 'stageToGame' && e.source === n.id));
    expect(rankSources).toHaveLength(2);
    expect(rankSources.every((n) => isStageNode(n) && n.data.stageType === 'RANKING')).toBe(true);
  });

  it.each(variants)('%s on %i field(s) survives saving and re-applying it as a template', async (_id, fields, template) => {
    const state = await generate(template, fields);
    const saved = genericizeFlowState(state, 'Saved');
    const reapplied = applyGenericTemplate(saved, { ...state, nodes: [], edges: [] });
    const labels = state.globalTeams.map((team) => team.label);

    expect(reapplied.warnings).toEqual([]);
    expect(play(reapplied, labels)).toEqual(
      new Map([...play(state, labels)].map(([name, f]) => [name, { ...f, duration: expect.any(Number) }]))
    );
  });

  it('crosses the first two of each group in the 6-team semifinals', async () => {
    const state = await generate(TEMPLATE_F6_2_2, 1);
    const fixtures = play(state, state.globalTeams.map((team) => team.label));

    // Team 1-3 are group A, Team 4-6 group B, each in order of strength.
    expect(fixtures.get('SF1')).toMatchObject({ home: 'Team 1', away: 'Team 5' });
    expect(fixtures.get('SF2')).toMatchObject({ home: 'Team 4', away: 'Team 2' });
    expect(fixtures.get('3rd Place')).toMatchObject({ home: 'Team 5', away: 'Team 4' });
    expect(fixtures.get('Final')).toMatchObject({ home: 'Team 1', away: 'Team 2' });
    for (const name of ['SF1', 'SF2', '3rd Place', 'Final']) {
      expect(['Team 3', 'Team 6']).toContain(fixtures.get(name)!.official);
    }
  });

  it('crosses the group ranks in the 8-team quarterfinals and sends the losers to the placement games', async () => {
    const state = await generate(TEMPLATE_F8_2_3, 1);
    const fixtures = play(state, state.globalTeams.map((team) => team.label));

    // Team 1-4 are group A, Team 5-8 group B, each in order of strength.
    expect(fixtures.get('QF1')).toMatchObject({ home: 'Team 1', away: 'Team 8' });
    expect(fixtures.get('QF2')).toMatchObject({ home: 'Team 6', away: 'Team 3' });
    expect(fixtures.get('QF3')).toMatchObject({ home: 'Team 5', away: 'Team 4' });
    expect(fixtures.get('QF4')).toMatchObject({ home: 'Team 2', away: 'Team 7' });
    expect(fixtures.get('5-8 SF1')).toMatchObject({ home: 'Team 8', away: 'Team 6' });
    expect(fixtures.get('5-8 SF2')).toMatchObject({ home: 'Team 5', away: 'Team 7' });
  });

  it('names stages, games and officials in German and still resolves them', async () => {
    await i18n.changeLanguage('de');
    try {
      const state = await generate(TEMPLATE_F8_2_3, 1);
      const stageNames = state.nodes.filter(isStageNode).map((stage) => stage.data.name);
      const games = state.nodes.filter(isGameNode);
      const labels = state.globalTeams.map((team) => team.label);

      expect(stageNames).toEqual(['Gruppenphase A', 'Gruppenphase B', 'Finalrunde', 'Platz 5-8']);
      expect(games.map((game) => game.data.standing).filter((name) => !/^[AB] Spiel [1-6]$/.test(name))).toEqual([
        ...['VF1', 'VF2', 'VF3', 'VF4', 'HF1', 'HF2', 'Finale', 'Spiel um Platz 3'],
        ...['5-8 HF1', '5-8 HF2', 'Spiel um Platz 5', 'Spiel um Platz 7'],
      ]);
      expect(games.find((game) => game.data.standing === 'VF1')!.data).toMatchObject({
        homeTeamDynamic: { type: 'rank', place: 1, stageName: 'Gruppenphase A' },
        official: { type: 'rank', place: 2, stageName: 'Gruppenphase A' },
      });
      expect(checkProgressionReferences(state.nodes, state.edges)).toEqual([]);
      expectConflictFree(play(state, labels), labels);
    } finally {
      await i18n.changeLanguage('en');
    }
  });

  it('assigns no official while the group games have no teams', async () => {
    const { nodes } = await generate(TEMPLATE_F6_2_2, 2, false);
    const groupGames = nodes.filter((n): n is GameNode => isGameNode(n) && n.data.standing.includes('Game'));

    expect(groupGames).toHaveLength(6);
    expect(groupGames.every((game) => game.data.official === null)).toBe(true);
  });

  it('resolves the group ranks anew for every generation, without changing the shared template', () => {
    const [groupStage, playoffs] = TEMPLATE_F6_2_2.stages;
    const firstOf = { type: 'rank' as const, sourceIndex: 0, sourceStageIndex: 0 }; // no group: the first one
    const template = {
      ...TEMPLATE_F6_2_2,
      stages: [
        groupStage,
        { ...playoffs, progressionMapping: { SF1: { home: firstOf, away: { ...firstOf, sourceGroupIndex: 1 } } } },
      ],
    };
    const teams = Array.from({ length: 6 }, (_, order) => ({ id: `${order}`, label: `${order}`, groupId: null, order }));
    const config = { template, fieldCount: 1, startTime: '10:00' };

    generateTournament(teams, config);
    const { stages, edges } = generateTournament(teams, config);

    expect(edges.filter((e) => e.type === 'stageToGame').map((e) => e.source)).toEqual([stages[0].id, stages[1].id]);
    expect(firstOf).toEqual({ type: 'rank', sourceIndex: 0, sourceStageIndex: 0 });
  });
});
