/**
 * Validation rule family: time.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationError,
  GameNodeData,
  StageNode,
} from '../../types/flowchart';
import {
  getFieldNodes,
  isGameNode,
  isStageNode,
} from '../../types/flowchart';
import { DEFAULT_GAME_DURATION } from '../../utils/tournamentConstants';
import { parseTime } from '../../utils/timeCalculation';

interface FieldGame {
  id: string;
  start: number;
  end: number;
  standing: string;
  order: number;
}

/**
 * Resolve the field a game belongs to: a direct (legacy) assignment wins,
 * otherwise the game's parent stage's parent field is used.
 */
function resolveFieldId(
  game: GameNodeData,
  parentId: string | undefined,
  stageNodes: StageNode[]
): string | null {
  // 1. Direct field assignment (legacy)
  if (game.fieldId) return game.fieldId;

  // 2. Hierarchy: Game -> Stage -> Field
  if (parentId) {
    const parentStage = stageNodes.find((s) => s.id === parentId);
    if (parentStage && parentStage.parentId) {
      // Parent of stage is field
      return parentStage.parentId;
    }
  }
  return null;
}

/** Group every timed game by the field it is played on. */
function groupGamesByField(
  gameNodes: FlowNode[],
  stageNodes: StageNode[]
): Map<string, FieldGame[]> {
  const gamesByField = new Map<string, FieldGame[]>();

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    const startTimeStr = data.startTime;

    // Skip games without start time
    if (!startTimeStr) continue;

    const fieldId = resolveFieldId(data, node.parentId, stageNodes);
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
        order: (node.data as { order?: number }).order ?? 0, // Use order if available
      });
    } catch {
      // Ignore invalid time formats
      continue;
    }
  }

  return gamesByField;
}

/**
 * Whether two same-field games overlap. A later-order game that starts earlier
 * is treated as the next day (not an overlap); a later-order game only overlaps
 * when it starts within the current game's slot on the same logical day.
 */
function isOverlap(current: FieldGame, next: FieldGame): boolean {
  if (next.order > current.order) {
    return next.start < current.end && next.start >= current.start;
  }
  // Same order: standard overlap check
  return next.start < current.end;
}

/** Emit a field_overlap error for every overlapping pair on each field. */
function detectFieldOverlaps(
  gamesByField: Map<string, FieldGame[]>,
  fieldNodes: ReturnType<typeof getFieldNodes>
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  for (const [fieldId, games] of gamesByField) {
    // Sort by order then by start time
    games.sort((a, b) => {
      if (a.order !== b.order) return a.order - b.order;
      return a.start - b.start;
    });

    for (let i = 0; i < games.length - 1; i++) {
      const current = games[i];
      const next = games[i + 1];

      if (isOverlap(current, next)) {
        const fieldName = fieldNodes.find((f) => f.id === fieldId)?.data.name ?? 'Unknown Field';

        errors.push({
          id: `overlap_${current.id}_${next.id}`,
          type: 'field_overlap',
          message: `Game "${current.standing}" overlaps with "${next.standing}" on field "${fieldName}"`,
          messageKey: 'field_overlap',
          messageParams: {
            game1: current.standing,
            game2: next.standing,
            field: fieldName,
          },
          affectedNodes: [current.id, next.id],
        });
      }
    }
  }

  return errors;
}

/**
 * Check for time overlaps on fields (Phase 3).
 * Detects if games on the same field have overlapping time slots.
 */
export function checkTimeOverlaps(
  nodes: FlowNode[]
): FlowValidationError[] {
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);
  const fieldNodes = getFieldNodes(nodes);

  const gamesByField = groupGamesByField(gameNodes, stageNodes);
  return detectFieldOverlaps(gamesByField, fieldNodes);
}