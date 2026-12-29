/**
 * Validation rule family: stages.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationWarning,
  GameNode,
  StageNode,
} from '../../types/flowchart';
import {
  isGameNode,
  isStageNode,
} from '../../types/flowchart';
import { DEFAULT_GAME_DURATION } from '../../utils/tournamentConstants';
import { formatTime, parseTime } from '../../utils/timeCalculation';

/**
 * Check for logical stage sequence (Phase 3).
 * Ensures stages follow a logical time order if times are set.
 */
export function checkStageSequence(
  nodes: FlowNode[]
): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];
  const stageNodes = nodes.filter(isStageNode);

  // Group stages by field
  const stagesByField = new Map<string, StageNode[]>();
  for (const node of stageNodes) {
    if (node.parentId) {
      const fieldStages = stagesByField.get(node.parentId) || [];
      fieldStages.push(node);
      stagesByField.set(node.parentId, fieldStages);
    }
  }

  for (const stages of stagesByField.values()) {
    // Sort by order within field
    stages.sort((a, b) => (a.data.order || 0) - (b.data.order || 0));

    for (let i = 0; i < stages.length - 1; i++) {
      const current = stages[i];
      const next = stages[i + 1];

      // 1. Check category progression (preliminary -> final -> placement)
      const categoryOrder: Record<string, number> = {
        'preliminary': 0,
        'final': 1,
        'placement': 2,
        'custom': 3
      };

      if (categoryOrder[next.data.category] < categoryOrder[current.data.category]) {
        warnings.push({
          id: `stage_sequence_type_${current.id}_${next.id}`,
          type: 'stage_sequence_type',
          message: `Stage "${next.data.name}" (${next.data.category}) follows "${current.data.name}" (${current.data.category}) which might be out of order`,
          messageKey: 'stage_sequence_type',
          messageParams: {
            stage1: current.data.name,
            type1: current.data.category,
            stage2: next.data.name,
            type2: next.data.category
          },
          affectedNodes: [current.id, next.id],
        });
      }

      // 2. Check start times if both are set
      if (current.data.startTime && next.data.startTime) {
        try {
          const currentTime = parseTime(current.data.startTime);
          const nextTime = parseTime(next.data.startTime);
          
          if (nextTime < currentTime) {
            warnings.push({
              id: `stage_sequence_time_${current.id}_${next.id}`,
              type: 'stage_time_conflict',
              message: `Stage "${next.data.name}" starts at ${next.data.startTime}, which is before preceding stage "${current.data.name}" starts (${current.data.startTime})`,
              messageKey: 'stage_sequence_time',
              messageParams: {
                stage1: current.data.name,
                time1: current.data.startTime,
                stage2: next.data.name,
                time2: next.data.startTime
              },
              affectedNodes: [current.id, next.id],
            });
          }
        } catch {
          // Ignore invalid time formats
        }
      }
    }
  }

  return warnings;
}


/**
 * Warn when the plan runs past midnight.
 *
 * Game times carry no date, so a long tournament wraps around the clock.
 * `base` is the earliest start time of the first stage order; elapsed minutes
 * are measured from it, and the midnight boundary sits `1440 - base` minutes
 * later. Without a timed first stage there is nothing to measure.
 */
function findFirstStageBase(stages: StageNode[]): number | null {
  const baseOrder = Math.min(...stages.map((stage) => stage.data.order ?? 0));
  let base: number | null = null;
  for (const stage of stages) {
    if ((stage.data.order ?? 0) !== baseOrder || !stage.data.startTime) continue;
    try {
      const start = parseTime(stage.data.startTime);
      if (base === null || start < base) base = start;
    } catch {
      // Ignore an invalid time format on the first stage.
    }
  }
  return base;
}

function findLatestGamePastMidnight(
  games: GameNode[],
  base: number,
  midnightAfterStart: number
): { id: string; endElapsed: number } | null {
  let latest: { id: string; endElapsed: number } | null = null;
  for (const game of games) {
    if (!game.data.startTime) continue;
    let start: number;
    try {
      start = parseTime(game.data.startTime);
    } catch {
      continue;
    }
    const elapsed = (((start - base) % 1440) + 1440) % 1440;
    const endElapsed = elapsed + (game.data.duration ?? DEFAULT_GAME_DURATION);
    if (
      endElapsed > midnightAfterStart &&
      (latest === null || endElapsed > latest.endElapsed)
    ) {
      latest = { id: game.id, endElapsed };
    }
  }
  return latest;
}

export function checkSchedulePastMidnight(
  nodes: FlowNode[]
): FlowValidationWarning[] {
  const stages = nodes.filter(isStageNode);
  const games = nodes.filter(isGameNode);
  if (stages.length === 0 || games.length === 0) {
    return [];
  }
  const base = findFirstStageBase(stages);
  if (base === null) {
    return [];
  }
  const latest = findLatestGamePastMidnight(games, base, 1440 - base);
  if (latest === null) {
    return [];
  }
  const endTime = formatTime(base + latest.endElapsed);
  return [
    {
      id: `schedule_past_midnight_${latest.id}`,
      type: 'schedule_past_midnight',
      message: `The schedule runs past midnight (last game ends at ${endTime})`,
      messageKey: 'schedule_past_midnight',
      messageParams: { time: endTime },
      affectedNodes: [latest.id],
    },
  ];
}
