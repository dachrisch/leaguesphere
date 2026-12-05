import { describe, it, expect } from 'vitest';
import { renderHook } from '@testing-library/react';
import { useFlowValidation } from '../useFlowValidation';
import type { FlowNode, FlowEdge, GlobalTeam, FieldNodeData, StageNodeData, GameNodeData, TeamToGameEdge } from '../../types/flowchart';
import type { TeamReference } from '../../types/designer';

const validMetadata = { id: 1, name: 'Test', date: '2026-01-01', start: '10:00', status: 'DRAFT', format: '6_2', author: 1, address: 'Field', season: 1, league: 1 };

describe('useFlowValidation - Team Capacity', () => {
  const teams: GlobalTeam[] = [
    { id: 't1', label: 'Team 1', groupId: null, order: 0 },
    { id: 't2', label: 'Team 2', groupId: null, order: 1 },
    { id: 't3', label: 'Team 3', groupId: null, order: 2 },
  ];

  it('should detect when a team plays in two overlapping games', () => {
    const nodes: FlowNode[] = [
      {
        id: 'field1',
        type: 'field',
        data: { name: 'Field 1', order: 0 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'field2',
        type: 'field',
        data: { name: 'Field 2', order: 1 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage1',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 1', order: 0, progressionMode: 'manual' } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage2',
        type: 'stage',
        parentId: 'field2',
        data: { name: 'Stage 2', order: 0, progressionMode: 'manual' } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 1',
          startTime: '10:00',
          duration: 60,
          breakAfter: 0,
          homeTeamId: 't1',
          awayTeamId: 't2',
          official: null,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage2',
        data: {
          standing: 'Game 2',
          startTime: '10:30', // Overlaps with Game 1
          duration: 60,
          breakAfter: 0,
          homeTeamId: 't1', // Team 1 is playing here too!
          awayTeamId: 't3',
          official: null,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], teams, [], validMetadata));

    expect(result.current.isValid).toBe(false);
    const capacityError = result.current.errors.find(e => e.type === 'team_overlap');
    expect(capacityError).toBeDefined();
    expect(capacityError?.messageParams).toEqual({
      team: 'Team 1',
      game1: 'Game 1',
      game2: 'Game 2',
    });
    expect(capacityError?.affectedNodes).toContain('game1');
    expect(capacityError?.affectedNodes).toContain('game2');
  });

  it('should detect when a team is officiating and playing simultaneously', () => {
    const nodes: FlowNode[] = [
      {
        id: 'field1',
        type: 'field',
        data: { name: 'Field 1', order: 0 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'field2',
        type: 'field',
        data: { name: 'Field 2', order: 1 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage1',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 1', order: 0, progressionMode: 'manual' } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage2',
        type: 'stage',
        parentId: 'field2',
        data: { name: 'Stage 2', order: 0, progressionMode: 'manual' } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 1',
          startTime: '10:00',
          duration: 60,
          breakAfter: 0,
          homeTeamId: 't1',
          awayTeamId: 't2',
          official: null,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage2',
        data: {
          standing: 'Game 2',
          startTime: '10:30', // Overlaps
          duration: 60,
          breakAfter: 0,
          homeTeamId: 't3',
          awayTeamId: 't2',
          official: 't1' as unknown as TeamReference, // Team 1 is officiating here while playing in Game 1
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], teams, [], validMetadata));

    expect(result.current.isValid).toBe(false);
    const capacityError = result.current.errors.find(e => e.type === 'team_overlap');
    expect(capacityError).toBeDefined();
    expect(capacityError?.messageParams).toEqual({
      team: 'Team 1',
      game1: 'Game 1',
      game2: 'Game 2',
    });
  });

  it('should handle invalid time formats gracefully in capacity check', () => {
    const nodes: FlowNode[] = [
      {
        id: 'field1',
        type: 'field',
        data: { name: 'Field 1', order: 0 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage1',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 1', order: 0 } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'G1',
          startTime: 'invalid',
          homeTeamId: 'team1',
          awayTeamId: 'team2',
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [{ id: 'team1', label: 'Team 1', groupId: null, order: 0 }], [], validMetadata));
    expect(result.current.isValid).toBe(true);
  });

  it('should use official ID as fallback string if team label is not found', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          homeTeamId: 't1',
          official: 't1' as unknown as TeamReference,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    // Pass empty globalTeams
    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    const officialError = result.current.errors.find(e => e.type === 'official_playing');
    expect(officialError).toBeDefined();
    expect(officialError?.messageParams?.team).toBe('t1');
  });

  it('should handle object-based official references (v1 style)', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          homeTeamId: 'My Static Team',
          official: { type: 'static', name: 'My Static Team' },
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    const officialError = result.current.errors.find(e => e.type === 'official_playing');
    expect(officialError).toBeDefined();
    expect(officialError?.messageParams?.team).toBe('My Static Team');
  });

  it('should detect when official is playing in away slot (v2 ID style)', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          awayTeamId: 't1',
          official: 't1' as unknown as TeamReference,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    const officialError = result.current.errors.find(e => e.type === 'official_playing');
    expect(officialError).toBeDefined();
    expect(officialError?.id).toContain('official_playing_away_v2');
  });

  // Characterization: v1 (teamToGame edge) officials. Pins the error ids and
  // the home-before-away push order that the refactor must preserve.
  it('reports v1 home then away when an official plays both slots via edges', () => {
    const nodes: FlowNode[] = [
      {
        id: 'field1',
        type: 'field',
        data: { name: 'Field 1', order: 0 } as FieldNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'stage1',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 1', order: 0, progressionMode: 'manual' } as StageNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'teamA',
        type: 'team',
        parentId: 'stage1',
        data: { label: 'Team A', reference: { type: 'static', name: 'Team A' } },
        position: { x: 0, y: 0 },
      } as unknown as FlowNode,
      {
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 1',
          homeTeamId: null,
          awayTeamId: null,
          official: { type: 'static', name: 'Team A' },
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];
    const edges: FlowEdge[] = [
      { id: 'eh', type: 'teamToGame', source: 'teamA', target: 'game1', targetHandle: 'home', data: { targetPort: 'home' } } as unknown as TeamToGameEdge,
      { id: 'ea', type: 'teamToGame', source: 'teamA', target: 'game1', targetHandle: 'away', data: { targetPort: 'away' } } as unknown as TeamToGameEdge,
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, edges, [], [], validMetadata));

    const officialErrors = result.current.errors.filter(e => e.type === 'official_playing');
    expect(officialErrors.map(e => e.id)).toEqual([
      'game1_official_playing_home',
      'game1_official_playing_away',
    ]);
    expect(officialErrors[0].affectedNodes).toEqual(['game1', 'teamA']);
    expect(officialErrors[1].affectedNodes).toEqual(['game1', 'teamA']);
  });

  // Characterization: a timed game with no `standing` falls back to node.id
  // (groupGamesByTeam `data.standing || node.id`). No overlap => still valid.
  it('falls back to node id as standing for capacity grouping', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          startTime: '10:00',
          duration: 60,
          homeTeamId: 't1',
          awayTeamId: 't2',
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], teams, [], validMetadata));
    expect(result.current.errors.find(e => e.type === 'team_overlap')).toBeUndefined();
  });

  // Characterization: an official that is neither a string ID nor an object
  // resolves to an empty reference (resolveOfficial fallback return).
  it('ignores an official that is neither a string nor an object', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          homeTeamId: 't1',
          awayTeamId: 't2',
          official: 42 as unknown as TeamReference,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], teams, [], validMetadata));
    expect(result.current.errors.find(e => e.type === 'official_playing')).toBeUndefined();
  });

  // Characterization: a v1 teamToGame edge whose source node is missing is
  // ignored (checkOfficialVsEdge `!teamNode` guard).
  it('ignores a v1 official edge whose source team node is missing', () => {
    const nodes: FlowNode[] = [
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          homeTeamId: null,
          awayTeamId: null,
          official: { type: 'static', name: 'Team A' },
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];
    const edges: FlowEdge[] = [
      { id: 'e1', type: 'teamToGame', source: 'ghost', target: 'game1', targetHandle: 'home', data: { targetPort: 'home' } } as unknown as TeamToGameEdge,
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, edges, [], [], validMetadata));
    expect(result.current.errors.find(e => e.type === 'official_playing')).toBeUndefined();
  });

  // Characterization: a v1 teamToGame edge whose team differs from the official
  // does not error (checkOfficialVsEdge `teamStr === officialStr` else).
  it('does not error when a v1 official edge team differs from the official', () => {
    const nodes: FlowNode[] = [
      {
        id: 'teamB',
        type: 'team',
        data: { label: 'Team B', reference: { type: 'static', name: 'Team B' } },
        position: { x: 0, y: 0 },
      } as unknown as FlowNode,
      {
        id: 'game1',
        type: 'game',
        data: {
          standing: 'G1',
          homeTeamId: null,
          awayTeamId: null,
          official: { type: 'static', name: 'Team A' },
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];
    const edges: FlowEdge[] = [
      { id: 'e1', type: 'teamToGame', source: 'teamB', target: 'game1', targetHandle: 'home', data: { targetPort: 'home' } } as unknown as TeamToGameEdge,
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, edges, [], [], validMetadata));
    expect(result.current.errors.find(e => e.type === 'official_playing')).toBeUndefined();
  });
});
