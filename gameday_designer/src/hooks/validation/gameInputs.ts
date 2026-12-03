/**
 * Validation rule family: gameInputs.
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
  isStageNode,
} from '../../types/flowchart';

/**
 * Check if a game node has incomplete inputs.
 *
 * Swiss-aware: games in UNGENERATED Swiss rounds (parent stage's
 * `data.swissRound` above `swissCompletedRounds`) have no teams by design
 * (pairings are computed when the round is generated), so they are skipped.
 * Games in generated rounds (round <= completed) validate exactly as before.
 */
export function checkIncompleteInputs(
  nodes: FlowNode[],
  edges: FlowEdge[],
  swissCompletedRounds?: number
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  const gameNodes = nodes.filter(isGameNode);

  for (const node of gameNodes) {
    // Skip placeholders in ungenerated Swiss rounds — no teams by design.
    if (swissCompletedRounds !== undefined && node.parentId) {
      const parent = nodes.find((n) => n.id === node.parentId);
      if (parent && isStageNode(parent)) {
        const swissRound = parent.data.swissRound;
        if (swissRound != null && swissRound > swissCompletedRounds) {
          continue;
        }
      }
    }

    const data = node.data as GameNodeData;

    // Check if home slot is filled:
    // - Either via edge (dynamic reference from another game)
    // - Or via direct team assignment (homeTeamId)
    // - Or via synced dynamic reference (homeTeamDynamic)
    const homeEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'home'
    );
    const hasHomeTeam = Boolean(homeEdge || data.homeTeamId || data.homeTeamDynamic);

    // Check if away slot is filled:
    // - Either via edge (dynamic reference from another game)
    // - Or via direct team assignment (awayTeamId)
    // - Or via synced dynamic reference (awayTeamDynamic)
    const awayEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'away'
    );
    const hasAwayTeam = Boolean(awayEdge || data.awayTeamId || data.awayTeamDynamic);

    const missingPorts: string[] = [];
    if (!hasHomeTeam) missingPorts.push('home');
    if (!hasAwayTeam) missingPorts.push('away');

    if (missingPorts.length > 0) {
      errors.push({
        id: `${node.id}_incomplete_inputs`,
        type: 'incomplete_game_inputs',
        message: `Game "${data.standing || node.id}" is missing ${missingPorts.join(' and ')} team connection`,
        messageKey: 'incomplete_game_inputs',
        messageParams: {
            game: data.standing || node.id,
            missing: missingPorts.join(' and ')
        },
        affectedNodes: [node.id],
      });
    }
  }

  return errors;
}

/**
 * Check if a game has the same team assigned to both slots (Self-Play).
 */
export function checkSelfPlay(
  nodes: FlowNode[],
  edges: FlowEdge[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const gameNodes = nodes.filter(isGameNode);

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    
    // 1. Check static IDs
    if (data.homeTeamId && data.awayTeamId && data.homeTeamId === data.awayTeamId) {
      errors.push({
        id: `${node.id}_self_play_static`,
        type: 'self_reference',
        message: `Game "${data.standing || node.id}": A team cannot play against itself`,
        messageKey: 'self_play',
        messageParams: {
          game: data.standing || node.id
        },
        affectedNodes: [node.id],
      });
      continue;
    }

    // 2. Check dynamic references
    const homeEdge = edges.find(e => e.target === node.id && e.targetHandle === 'home');
    const awayEdge = edges.find(e => e.target === node.id && e.targetHandle === 'away');

    if (homeEdge && awayEdge) {
      // If both are from same source game and same handle (e.g. winner vs winner)
      if (homeEdge.source === awayEdge.source && homeEdge.sourceHandle === awayEdge.sourceHandle) {
        errors.push({
          id: `${node.id}_self_play_dynamic`,
          type: 'self_reference',
          message: `Game "${data.standing || node.id}": A team cannot play against itself (same dynamic source)`,
          messageKey: 'self_play',
          messageParams: {
            game: data.standing || node.id
          },
          affectedNodes: [node.id],
        });
      }
    }
  }

  return errors;
}
