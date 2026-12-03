/**
 * useFlowValidation Hook
 *
 * Provides real-time validation of the flowchart structure. The rules
 * themselves live in ``./validation/`` (one module per rule family) and run in
 * the order fixed by ``./validation/registry.ts``; this module keeps the public
 * API (``validateFlowchart`` and the hook) unchanged.
 *
 * Validated concerns: incomplete game inputs, circular dependencies, an
 * official playing in their own game, unassigned fields, duplicate standing
 * names, orphaned team nodes, cross-stage time overlaps, team capacity
 * conflicts, progression integrity/references, hierarchy placement, Swiss
 * placeholders and the metadata checks.
 */

import { useMemo } from 'react';
import type {
  FlowNode,
  FlowEdge,
  FlowValidationResult,
  GlobalTeam,
  GlobalTeamGroup,
  GamedayMetadata,
} from '../types/flowchart';
import { runValidation } from './validation/registry';

/**
 * Pure function to validate the flowchart structure.
 * Can be used in unit tests outside of React components.
 */
export function validateFlowchart(
  nodes: FlowNode[],
  edges: FlowEdge[],
  globalTeams: GlobalTeam[] = [],
  globalTeamGroups: GlobalTeamGroup[] = [],
  metadata?: GamedayMetadata,
  swissCompletedRounds?: number
): FlowValidationResult {
  return runValidation({
    nodes,
    edges,
    globalTeams,
    globalTeamGroups,
    metadata,
    swissCompletedRounds,
  });
}

/**
 * useFlowValidation hook.
 *
 * Validates the flowchart and returns errors and warnings.
 *
 * @param nodes - The nodes to validate
 * @param edges - The edges to validate
 * @param globalTeams - Global team pool
 * @param globalTeamGroups - Team groups
 * @param metadata - Gameday metadata
 * @param swissCompletedRounds - Number of generated Swiss rounds
 *   (`swiss.completedRounds.length`); games in later Swiss rounds are
 *   placeholders without teams by design and skip team-connection checks
 * @returns Validation result with errors and warnings
 */
export function useFlowValidation(
  nodes: FlowNode[],
  edges: FlowEdge[],
  globalTeams: GlobalTeam[] = [],
  globalTeamGroups: GlobalTeamGroup[] = [],
  metadata?: GamedayMetadata,
  swissCompletedRounds?: number
): FlowValidationResult {
  return useMemo(
    () =>
      validateFlowchart(
        nodes,
        edges,
        globalTeams,
        globalTeamGroups,
        metadata,
        swissCompletedRounds
      ),
    [nodes, edges, globalTeams, globalTeamGroups, metadata, swissCompletedRounds]
  );
}
