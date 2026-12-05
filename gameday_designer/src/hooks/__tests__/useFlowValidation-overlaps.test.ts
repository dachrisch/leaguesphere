import { describe, it, expect } from 'vitest';
import { renderHook } from '@testing-library/react';
import { useFlowValidation } from '../useFlowValidation';
import type { FlowNode, FieldNodeData, StageNodeData, GameNodeData } from '../../types/flowchart';

const validMetadata = { id: 1, name: 'Test', date: '2026-01-01', start: '10:00', status: 'DRAFT', format: '6_2', author: 1, address: 'Field', season: 1, league: 1 };

describe('useFlowValidation - Time Overlaps', () => {
  it('should detect overlaps on the same field', () => {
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
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 1',
          homeTeamId: 'team1',
          awayTeamId: 'team2',
          fieldId: null,
          official: null,
          startTime: '10:00',
          duration: 60,
          breakAfter: 0,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 2',
          homeTeamId: 'team3',
          awayTeamId: 'team4',
          fieldId: null,
          official: null,
          startTime: '10:30', // Overlaps with Game 1 (10:00 - 11:00)
          duration: 60,
          breakAfter: 0,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.isValid).toBe(false);
    expect(result.current.errors).toHaveLength(1);
    expect(result.current.errors[0].type).toBe('field_overlap');
    expect(result.current.errors[0].messageKey).toBe('field_overlap');
    expect(result.current.errors[0].messageParams).toEqual({
      game1: 'Game 1',
      game2: 'Game 2',
      field: 'Field 1',
    });
    expect(result.current.errors[0].affectedNodes).toContain('game1');
    expect(result.current.errors[0].affectedNodes).toContain('game2');
  });

  it('should not flag non-overlapping games', () => {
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
        id: 'game1',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 1',
          homeTeamId: 'team1',
          awayTeamId: 'team2',
          fieldId: null,
          official: null,
          startTime: '10:00',
          duration: 60,
          breakAfter: 0,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage1',
        data: {
          standing: 'Game 2',
          homeTeamId: 'team3',
          awayTeamId: 'team4',
          fieldId: null,
          official: null,
          startTime: '11:00', // Starts exactly when Game 1 ends
          duration: 60,
          breakAfter: 0,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.isValid).toBe(true);
    expect(result.current.errors).toHaveLength(0);
  });

  it('should handle games in different stages on the same field', () => {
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
        id: 'stage2',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 2', order: 1, progressionMode: 'manual' } as StageNodeData,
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
          order: 0,
          homeTeamId: 't1', awayTeamId: 't2', official: null,
        } as unknown as GameNodeData,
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
          homeTeamId: 't3', awayTeamId: 't4', official: null,
        } as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.isValid).toBe(false);
    expect(result.current.errors).toHaveLength(1);
    expect(result.current.errors[0].type).toBe('field_overlap');
  });

  // Characterization: the higher-order "next day" heuristic. A later-order game
  // that starts earlier is treated as the next day, NOT an overlap.
  it('does not flag a later-order game that starts earlier as an overlap', () => {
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
        id: 'stage2',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 2', order: 1, progressionMode: 'manual' } as StageNodeData,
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
          order: 0,
          homeTeamId: 't1', awayTeamId: 't2', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage2',
        data: {
          standing: 'Game 2',
          startTime: '09:00', // Earlier clock time, but a later-order stage => next day
          duration: 60,
          breakAfter: 0,
          order: 1,
          homeTeamId: 't3', awayTeamId: 't4', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.errors.find(e => e.type === 'field_overlap')).toBeUndefined();
  });

  // Characterization: a later-order game that starts within the current game's
  // slot on the same logical day IS an overlap (isOverlap higher-order branch,
  // both `&&` arms true).
  it('flags a later-order game starting within the current game slot', () => {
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
        id: 'stage2',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 2', order: 1, progressionMode: 'manual' } as StageNodeData,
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
          order: 0,
          homeTeamId: 't1', awayTeamId: 't2', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage2',
        data: {
          standing: 'Game 2',
          startTime: '10:30', // Within Game 1's 10:00-11:00 slot, later order
          duration: 60,
          breakAfter: 0,
          order: 1,
          homeTeamId: 't3', awayTeamId: 't4', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.errors.find(e => e.type === 'field_overlap')).toBeDefined();
  });

  // Characterization: a later-order game starting at/after the current game's
  // end is NOT an overlap (isOverlap higher-order branch, left `&&` arm false).
  it('does not flag a later-order game starting after the current game ends', () => {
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
        id: 'stage2',
        type: 'stage',
        parentId: 'field1',
        data: { name: 'Stage 2', order: 1, progressionMode: 'manual' } as StageNodeData,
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
          order: 0,
          homeTeamId: 't1', awayTeamId: 't2', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
      {
        id: 'game2',
        type: 'game',
        parentId: 'stage2',
        data: {
          standing: 'Game 2',
          startTime: '11:30', // After Game 1 ends (11:00), later order
          duration: 60,
          breakAfter: 0,
          order: 1,
          homeTeamId: 't3', awayTeamId: 't4', official: null,
        } as unknown as GameNodeData,
        position: { x: 0, y: 0 },
      },
    ];

    const { result } = renderHook(() => useFlowValidation(nodes, [], [], [], validMetadata));

    expect(result.current.errors.find(e => e.type === 'field_overlap')).toBeUndefined();
  });
});
