/**
 * Validation rule family: stages.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationWarning,
  StageNode,
} from '../../types/flowchart';
import {
  isStageNode,
} from '../../types/flowchart';
import { parseTime } from '../../utils/timeCalculation';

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
