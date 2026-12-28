import { describe, expect, it } from 'vitest';
import { renderHook } from '@testing-library/react';
import type {
  FieldNodeData,
  FlowNode,
  GameNodeData,
  StageNodeData,
} from '../../types/flowchart';
import { checkSchedulePastMidnight } from '../validation/stages';
import { useFlowValidation } from '../useFlowValidation';

const field = (id: string): FlowNode => ({
  id,
  type: 'field',
  data: { name: id, order: 0 } as FieldNodeData,
  position: { x: 0, y: 0 },
});

const stage = (
  id: string,
  fieldId: string,
  order: number,
  startTime?: string
): FlowNode => ({
  id,
  type: 'stage',
  parentId: fieldId,
  data: {
    name: id,
    order,
    startTime,
    category: 'preliminary',
  } as StageNodeData,
  position: { x: 0, y: 0 },
});

const game = (
  id: string,
  stageId: string,
  startTime?: string,
  duration?: number
): FlowNode => ({
  id,
  type: 'game',
  parentId: stageId,
  data: {
    standing: id,
    startTime,
    duration,
  } as GameNodeData,
  position: { x: 0, y: 0 },
});

describe('checkSchedulePastMidnight', () => {
  it('ignores schedules without stages, games or a timed first stage', () => {
    expect(checkSchedulePastMidnight([])).toEqual([]);
    expect(checkSchedulePastMidnight([field('f1'), stage('s1', 'f1', 0, '09:00')])).toEqual([]);
    expect(checkSchedulePastMidnight([stage('s1', 'f1', 0), game('g1', 's1', '10:00')])).toEqual([]);
    expect(
      checkSchedulePastMidnight([stage('s1', 'f1', 0, 'bad'), game('g1', 's1', '10:00')])
    ).toEqual([]);
  });

  it('skips games without a parseable start time and stays quiet during the day', () => {
    expect(
      checkSchedulePastMidnight([
        stage('s1', 'f1', 0, '09:00'),
        game('g1', 's1', undefined),
        game('g2', 's1', 'bad'),
        game('g3', 's1', '10:00'),
      ])
    ).toEqual([]);
  });

  it('warns for a game that crosses midnight and names its end clock', () => {
    const warnings = checkSchedulePastMidnight([
      stage('s1', 'f1', 0, '09:00'),
      game('early', 's1', '09:00'),
      game('late', 's1', '23:50', 30),
    ]);
    expect(warnings).toHaveLength(1);
    expect(warnings[0]).toMatchObject({
      type: 'schedule_past_midnight',
      messageKey: 'schedule_past_midnight',
      messageParams: { time: '00:20' },
      affectedNodes: ['late'],
    });
  });

  it('warns for a wrapped next-day stage and picks the latest end', () => {
    const warnings = checkSchedulePastMidnight([
      field('f1'),
      stage('group', 'f1', 0, '09:00'),
      stage('playoffs', 'f1', 1, '00:20'),
      game('next-day', 'playoffs', '00:20', 60),
      game('later', 'playoffs', '01:00', 60),
    ]);
    expect(warnings).toEqual([
      expect.objectContaining({
        type: 'schedule_past_midnight',
        messageParams: { time: '02:00' },
        affectedNodes: ['later'],
      }),
    ]);
  });

  it('defaults a stage without an order to order 0', () => {
    const unnumbered: FlowNode = {
      id: 's1',
      type: 'stage',
      parentId: 'f1',
      position: { x: 0, y: 0 },
      data: {
        name: 's1',
        startTime: '09:00',
        category: 'preliminary',
      } as StageNodeData,
    };

    expect(
      checkSchedulePastMidnight([unnumbered, game('g1', 's1', '10:00')])
    ).toEqual([]);
  });

  it('is part of the flow validation warnings', () => {
    const nodes: FlowNode[] = [
      field('f1'),
      stage('s1', 'f1', 0, '09:00'),
      game('late', 's1', '23:50', 30),
    ];
    const { result } = renderHook(() =>
      useFlowValidation(nodes, [], [], [], {
        id: 1,
        name: 'Test',
        date: '2026-01-01',
        start: '09:00',
        status: 'DRAFT',
        format: '6_2',
        author: 1,
        address: 'Field',
        season: 1,
        league: 1,
      })
    );
    expect(
      result.current.warnings.some((warning) => warning.type === 'schedule_past_midnight')
    ).toBe(true);
  });
});
