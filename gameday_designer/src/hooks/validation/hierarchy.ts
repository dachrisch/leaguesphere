/**
 * Validation rule family: hierarchy.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationError,
  GameNodeData,
} from '../../types/flowchart';
import {
  isFieldNode,
  isGameNode,
  isStageNode,
  isTeamNode,
} from '../../types/flowchart';

/**
 * Helper: Check if a game node is in a valid container hierarchy (stage -> field).
 */
export function isGameInValidHierarchy(gameNode: FlowNode, nodes: FlowNode[]): boolean {
  if (!gameNode.parentId) return false;

  // Parent should be a stage
  const parent = nodes.find((n) => n.id === gameNode.parentId);
  if (!parent || !isStageNode(parent)) return false;

  // Stage's parent should be a field
  if (!parent.parentId) return false;
  const grandparent = nodes.find((n) => n.id === parent.parentId);
  if (!grandparent || !isFieldNode(grandparent)) return false;

  return true;
}

/**
 * Check for games outside containers (v2 model).
 * ERRORS if a game exists without being inside a stage (strict hierarchy enforcement).
 */
export function checkGamesOutsideContainers(nodes: FlowNode[]): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  const gameNodes = nodes.filter(isGameNode);

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;

    // Game MUST have a parent stage
    if (!node.parentId) {
      errors.push({
        id: `${node.id}_outside_container`,
        type: 'game_outside_container',
        message: `Game "${data.standing || node.id}" must be inside a stage container`,
        messageKey: 'game_outside_container',
        messageParams: {
            game: data.standing || node.id
        },
        affectedNodes: [node.id],
      });
      continue;
    }

    // Verify parent is actually a stage
    const parent = nodes.find((n) => n.id === node.parentId);
    if (!parent || !isStageNode(parent)) {
      errors.push({
        id: `${node.id}_outside_container`,
        type: 'game_outside_container',
        message: `Game "${data.standing || node.id}" parent is not a valid stage`,
        messageKey: 'game_invalid_parent',
        messageParams: {
            game: data.standing || node.id
        },
        affectedNodes: [node.id],
      });
    }
  }

  return errors;
}

/**
 * Check for teams outside containers (v2 model).
 * ERRORS if a team exists without being inside a stage (strict hierarchy enforcement).
 */
export function checkTeamsOutsideContainers(nodes: FlowNode[]): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  const teamNodes = nodes.filter(isTeamNode);

  for (const node of teamNodes) {
    const data = node.data;

    // Team MUST have a parent stage
    if (!node.parentId) {
      errors.push({
        id: `${node.id}_outside_container`,
        type: 'team_outside_container',
        message: `Team "${data.label || node.id}" must be inside a stage container`,
        messageKey: 'team_outside_container',
        messageParams: {
            team: data.label || node.id
        },
        affectedNodes: [node.id],
      });
      continue;
    }

    // Verify parent is actually a stage
    const parent = nodes.find((n) => n.id === node.parentId);
    if (!parent || !isStageNode(parent)) {
      errors.push({
        id: `${node.id}_outside_container`,
        type: 'team_outside_container',
        message: `Team "${data.label || node.id}" parent is not a valid stage`,
        messageKey: 'team_invalid_parent',
        messageParams: {
            team: data.label || node.id
        },
        affectedNodes: [node.id],
      });
    }
  }

  return errors;
}

/**
 * Check for stages outside fields (v2 model).
 * Errors if a stage exists without being inside a field.
 */
export function checkStagesOutsideFields(nodes: FlowNode[]): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  const stageNodes = nodes.filter(isStageNode);

  for (const node of stageNodes) {
    const data = node.data;

    // Stage must have a parent field
    if (!node.parentId) {
      errors.push({
        id: `${node.id}_outside_field`,
        type: 'stage_outside_field',
        message: `Stage "${data.name}" is not inside a field container`,
        messageKey: 'stage_outside_field',
        messageParams: {
            stage: data.name
        },
        affectedNodes: [node.id],
      });
      continue;
    }

    // Verify parent exists and is a field
    const parent = nodes.find((n) => n.id === node.parentId);
    if (!parent || !isFieldNode(parent)) {
      errors.push({
        id: `${node.id}_outside_field`,
        type: 'stage_outside_field',
        message: `Stage "${data.name}" parent is not a valid field`,
        messageKey: 'stage_invalid_parent',
        messageParams: {
            stage: data.name
        },
        affectedNodes: [node.id],
      });
    }
  }

  return errors;
}
