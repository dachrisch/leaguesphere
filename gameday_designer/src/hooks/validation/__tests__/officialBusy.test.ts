import { describe, it, expect, afterEach } from 'vitest';
import { createGameNode } from '../../../types/flowchart';
import type { GameNode, GameNodeData, GlobalTeam } from '../../../types/flowchart';
import { runValidation } from '../registry';
import i18n from '../../../i18n/config';

const teams: GlobalTeam[] = ['a', 'b', 'c', 'd', 'e'].map((id, order) => ({
  id, label: `Team ${id.toUpperCase()}`, groupId: null, order,
}));

function game(id: string, startTime: string, data: Partial<GameNodeData>): GameNode {
  const node = createGameNode(id, { x: 0, y: 0 });
  return { ...node, data: { ...node.data, standing: id, startTime, duration: 60, ...data } };
}

function busyWarnings(nodes: GameNode[]) {
  const { errors, warnings } = runValidation({ nodes, edges: [], globalTeams: teams, globalTeamGroups: [] });
  // Must never block publishing.
  expect(errors.map((e) => e.type)).not.toContain('official_busy');
  return warnings.filter((w) => w.type === 'official_busy');
}

const official = (name: string) => ({ type: 'static' as const, name });

describe('official_busy warning', () => {
  afterEach(async () => { await i18n.changeLanguage('de'); });

  it.each([
    [{ homeTeamId: 'c', awayTeamId: 'd' }],
    [{ homeTeamId: 'd', awayTeamId: 'c' }],
  ])('reports an official playing on the other field: %o', async (parallel) => {
    const [warning, ...rest] = busyWarnings([
      game('G1', '10:00', { homeTeamId: 'a', awayTeamId: 'b', official: official('c') }),
      game('G2', '10:30', { ...parallel, official: official('e') }),
    ]);
    expect(rest).toEqual([]);
    expect(warning.affectedNodes).toEqual(['G1', 'G2']);
    expect(warning.messageParams).toEqual({ game: 'G1', team: 'Team C', other: 'G2' });
    const text = () => i18n.t(`validation:${warning.messageKey}`, warning.messageParams ?? {});
    await i18n.changeLanguage('de');
    expect(text()).toBe('Spiel "G1": Schiedsrichter-Team "Team C" spielt oder pfeift gleichzeitig bei "G2"');
    await i18n.changeLanguage('en');
    expect(text()).toBe('Game "G1": officiating team "Team C" plays or officiates "G2" at the same time');
  });

  it('reports a shared official once', () => {
    const warnings = busyWarnings([
      game('G1', '10:00', { homeTeamId: 'a', awayTeamId: 'b', official: official('e') }),
      game('G2', '10:00', { homeTeamId: 'c', awayTeamId: 'd', official: official('e') }),
    ]);
    expect(warnings).toHaveLength(1);
  });

  it('compares references with the slots of the other game', () => {
    const loser = { type: 'loser' as const, matchName: 'HF1' };
    const winner = { type: 'winner' as const, matchName: 'HF1' };
    const p5 = (ref: GameNodeData['official']) =>
      game('P5', '10:00', { homeTeamId: 'a', awayTeamId: 'b', official: ref });
    const p3 = game('P3', '10:00', { homeTeamDynamic: loser, awayTeamId: 'c' });
    expect(busyWarnings([p5(loser), p3])[0].messageParams).toMatchObject({ team: 'Verlierer HF1' });
    expect(busyWarnings([p5(winner), p3])).toEqual([]);
  });

  it('stays quiet without a clash', () => {
    expect(busyWarnings([
      game('G1', '10:00', { homeTeamId: 'a', awayTeamId: 'b', official: official('c') }),
      game('G2', '11:00', { homeTeamId: 'c', awayTeamId: 'd', official: null }),
      game('G3', '10:00', { homeTeamId: 'd', awayTeamId: 'e', official: 'c' as unknown as GameNodeData['official'] }),
    ])).toEqual([]);
  });
});
