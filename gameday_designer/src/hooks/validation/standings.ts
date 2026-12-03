/**
 * Validation rule family: standings.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationWarning,
  GameNodeData,
} from '../../types/flowchart';
import {
  isGameNode,
} from '../../types/flowchart';

/**
 * Check for duplicate standing names.
 */
export function checkDuplicateStandings(nodes: FlowNode[]): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];

  const gameNodes = nodes.filter(isGameNode);
  const standingCounts = new Map<string, string[]>();

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    if (data.standing && data.standing.trim()) {
      const existing = standingCounts.get(data.standing) || [];
      existing.push(node.id);
      standingCounts.set(data.standing, existing);
    }
  }

  for (const [standing, nodeIds] of standingCounts) {
    if (nodeIds.length > 1) {
      warnings.push({
        id: `duplicate_standing_${standing}`,
        type: 'duplicate_standing',
        message: `Standing "${standing}" is used by ${nodeIds.length} games`,
        messageKey: 'duplicate_standing',
        messageParams: {
            standing: standing,
            count: nodeIds.length
        },
        affectedNodes: nodeIds,
      });
    }
  }

  return warnings;
}
