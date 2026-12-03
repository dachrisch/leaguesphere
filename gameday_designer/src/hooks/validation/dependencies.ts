/**
 * Validation rule family: dependencies.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowEdge,
  FlowNode,
  FlowValidationError,
  GameNodeData,
} from '../../types/flowchart';
import {
  isGameNode,
  isGameToGameEdge,
  isStageNode,
  isStageToGameEdge,
} from '../../types/flowchart';

/**
 * Check for circular dependencies in game-to-game connections.
 */
export function checkCircularDependencies(
  nodes: FlowNode[],
  edges: FlowEdge[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  // Build a directed graph of game dependencies
  const gameToGameEdges = edges.filter(isGameToGameEdge);

  // Create adjacency list
  const dependencies = new Map<string, Set<string>>();
  for (const edge of gameToGameEdges) {
    if (!dependencies.has(edge.source)) {
      dependencies.set(edge.source, new Set());
    }
    dependencies.get(edge.source)!.add(edge.target);
  }

  // DFS to detect cycles
  const visited = new Set<string>();
  const inStack = new Set<string>();

  function hasCycle(nodeId: string, path: string[]): string[] | null {
    if (inStack.has(nodeId)) {
      // Found a cycle - return the cycle path
      const cycleStart = path.indexOf(nodeId);
      return path.slice(cycleStart);
    }
    if (visited.has(nodeId)) {
      return null;
    }

    visited.add(nodeId);
    inStack.add(nodeId);

    const deps = dependencies.get(nodeId) || new Set();
    for (const dep of deps) {
      const cycle = hasCycle(dep, [...path, nodeId]);
      if (cycle) {
        return cycle;
      }
    }

    inStack.delete(nodeId);
    return null;
  }

  // Check each game node for cycles
  const gameNodes = nodes.filter(isGameNode);
  const reportedCycles = new Set<string>();

  for (const node of gameNodes) {
    visited.clear();
    inStack.clear();

    const cycle = hasCycle(node.id, []);
    if (cycle) {
      // Create a unique key for this cycle to avoid duplicates
      const cycleKey = [...cycle].sort().join('-');
      if (!reportedCycles.has(cycleKey)) {
        reportedCycles.add(cycleKey);

        // Get standing names for better error message
        const standingNames = cycle.map((id) => {
          const gameNode = nodes.find((n) => n.id === id);
          return gameNode
            ? (gameNode.data as GameNodeData).standing || id
            : id;
        });

        const pathString = `${standingNames.join(' -> ')} -> ${standingNames[0]}`;

        errors.push({
          id: `circular_dependency_${cycleKey}`,
          type: 'circular_dependency',
          message: `Circular dependency detected: ${pathString}`,
          messageKey: 'circular_dependency',
          messageParams: {
            path: pathString
          },
          affectedNodes: cycle,
        });
      }
    }
  }

  return errors;
}

/**
 * Check for cyclic stage references (Ranking Stages).
 */
export function checkCyclicStageReferences(
  nodes: FlowNode[],
  edges: FlowEdge[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const stageNodes = nodes.filter(isStageNode);

  for (const edge of edges) {
    if (!isStageToGameEdge(edge)) continue;

    const sourceStageId = edge.source;
    const targetGameId = edge.target;
    
    // Find target game's parent stage
    const targetGame = nodes.find(n => n.id === targetGameId);
    if (!targetGame || !targetGame.parentId) continue;

    if (sourceStageId === targetGame.parentId) {
      const stage = stageNodes.find(s => s.id === sourceStageId);
      errors.push({
        id: `cyclic_stage_ref_${edge.id}`,
        type: 'circular_dependency',
        message: `Stage "${stage?.data.name}" cannot reference its own ranking`,
        messageKey: 'circular_dependency',
        messageParams: {
          path: stage?.data.name || sourceStageId
        },
        affectedNodes: [sourceStageId, targetGameId],
      });
    }
  }

  return errors;
}
