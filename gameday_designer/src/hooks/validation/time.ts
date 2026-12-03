/**
 * Validation rule family: time.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationError,
  GameNodeData,
} from '../../types/flowchart';
import {
  getFieldNodes,
  isGameNode,
  isStageNode,
} from '../../types/flowchart';
import { DEFAULT_GAME_DURATION } from '../../utils/tournamentConstants';
import { parseTime } from '../../utils/timeCalculation';

/**
 * Check for time overlaps on fields (Phase 3).
 * Detects if games on the same field have overlapping time slots.
 */
export function checkTimeOverlaps(
  nodes: FlowNode[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);
  const fieldNodes = getFieldNodes(nodes);

  // Helper to find the field ID for a game
  const getFieldId = (game: GameNodeData, parentId?: string): string | null => {
    // 1. Direct field assignment (legacy)
    if (game.fieldId) return game.fieldId;

    // 2. Hierarchy: Game -> Stage -> Field
    if (parentId) {
      const parentStage = stageNodes.find(s => s.id === parentId);
      if (parentStage && parentStage.parentId) {
        // Parent of stage is field
        return parentStage.parentId;
      }
    }
    return null;
  };

  // Group games by field
  const gamesByField = new Map<string, { id: string; start: number; end: number; standing: string; order: number }[]>();

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    const startTimeStr = data.startTime;
    
    // Skip games without start time
    if (!startTimeStr) continue;

    const fieldId = getFieldId(data, node.parentId);
    if (!fieldId) continue;

    try {
      const startMinutes = parseTime(startTimeStr);
      const duration = data.duration || DEFAULT_GAME_DURATION;
      const endMinutes = startMinutes + duration;

      // Basic linear time heuristic for validation (since validation doesn't know absolute day)
      // If a game in a higher-order stage appears to start 'before' an earlier stage,
      // it likely means it's on the next day.
      // But for validation purposes, we mainly care about intra-stage and intra-field conflicts.
      
      if (!gamesByField.has(fieldId)) {
        gamesByField.set(fieldId, []);
      }
      gamesByField.get(fieldId)!.push({
        id: node.id,
        start: startMinutes,
        end: endMinutes,
        standing: data.standing || node.id,
        order: (node.data as { order?: number }).order ?? 0 // Use order if available
      });
    } catch {
      // Ignore invalid time formats
      continue;
    }
  }

  // Check for overlaps in each field
  for (const [fieldId, games] of gamesByField) {
    // Sort by order then by start time
    games.sort((a, b) => {
      if (a.order !== b.order) return a.order - b.order;
      return a.start - b.start;
    });

    for (let i = 0; i < games.length - 1; i++) {
      const current = games[i];
      const next = games[i + 1];

      // If next appears to start before current, but it's a higher order,
      // it's likely the next day and NOT an overlap.
      let isOverlap = false;
      if (next.order > current.order) {
        // If next order, only overlap if next.start is actually within current's duration 
        // on the SAME logical day. Since we can't be sure about days here without full state,
        // we assume if it's a later order and start is 'earlier' or 'same', it's next day.
        if (next.start < current.end && next.start >= current.start) {
           isOverlap = true;
        }
      } else {
        // Same order: standard overlap check
        if (next.start < current.end) {
          isOverlap = true;
        }
      }

      if (isOverlap) {
        const fieldName = fieldNodes.find(f => f.id === fieldId)?.data.name ?? 'Unknown Field';

        errors.push({
          id: `overlap_${current.id}_${next.id}`,
          type: 'field_overlap',
          message: `Game "${current.standing}" overlaps with "${next.standing}" on field "${fieldName}"`,
          messageKey: 'field_overlap',
          messageParams: {
            game1: current.standing,
            game2: next.standing,
            field: fieldName
          },
          affectedNodes: [current.id, next.id],
        });
      }
    }
  }

  return errors;
}
