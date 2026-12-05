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
 * Whether a game is a placeholder in an UNGENERATED Swiss round (no teams by
 * design). Only relevant when the parent stage is a Swiss stage whose round is
 * above the number of completed rounds.
 */
function isUngeneratedSwissPlaceholder(
  node: FlowNode,
  nodes: FlowNode[],
  swissCompletedRounds?: number
): boolean {
  if (swissCompletedRounds === undefined || !node.parentId) return false;
  const parent = nodes.find((n) => n.id === node.parentId);
  if (!parent || !isStageNode(parent)) return false;
  const swissRound = parent.data.swissRound;
  return swissRound != null && swissRound > swissCompletedRounds;
}

/** A slot counts as filled via an edge, a direct team ID, or a synced dynamic ref. */
function hasSlotTeam(
  edge: FlowEdge | undefined,
  teamId: string | null | undefined,
  dynamic: unknown
): boolean {
  return Boolean(edge || teamId || dynamic);
}

function buildIncompleteInputsError(
  node: FlowNode,
  data: GameNodeData,
  missingPorts: string[]
): FlowValidationError {
  const game = data.standing || node.id;
  const missing = missingPorts.join(' and ');
  return {
    id: `${node.id}_incomplete_inputs`,
    type: 'incomplete_game_inputs',
    message: `Game "${game}" is missing ${missing} team connection`,
    messageKey: 'incomplete_game_inputs',
    messageParams: {
      game,
      missing,
    },
    affectedNodes: [node.id],
  };
}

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
    if (isUngeneratedSwissPlaceholder(node, nodes, swissCompletedRounds)) continue;

    const data = node.data as GameNodeData;

    // Check if home slot is filled:
    // - Either via edge (dynamic reference from another game)
    // - Or via direct team assignment (homeTeamId)
    // - Or via synced dynamic reference (homeTeamDynamic)
    const homeEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'home'
    );
    const hasHomeTeam = hasSlotTeam(homeEdge, data.homeTeamId, data.homeTeamDynamic);

    // Check if away slot is filled:
    // - Either via edge (dynamic reference from another game)
    // - Or via direct team assignment (awayTeamId)
    // - Or via synced dynamic reference (awayTeamDynamic)
    const awayEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'away'
    );
    const hasAwayTeam = hasSlotTeam(awayEdge, data.awayTeamId, data.awayTeamDynamic);

    const missingPorts: string[] = [];
    if (!hasHomeTeam) missingPorts.push('home');
    if (!hasAwayTeam) missingPorts.push('away');

    if (missingPorts.length > 0) {
      errors.push(buildIncompleteInputsError(node, data, missingPorts));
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
