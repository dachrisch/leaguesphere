/**
 * Validation rule family: fields.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowNode,
  FlowValidationWarning,
  GameNodeData,
} from '../../types/flowchart';
import {
  getFieldNodes,
  isGameNode,
  isStageNode,
} from '../../types/flowchart';
import { isGameInValidHierarchy } from './hierarchy';

/**
 * Check for games with no field assigned.
 * In v2 container model, games inside a stage hierarchy derive their field
 * from the parent stage's parent field.
 */
export function checkUnassignedFields(nodes: FlowNode[]): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];

  const gameNodes = nodes.filter(isGameNode);

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;

    // In v2 model, check if game has parent stage with parent field
    const hasContainerField = Boolean(node.parentId) && isGameInValidHierarchy(node, nodes);

    // In v1 model, check fieldId property
    const hasLegacyField = data.fieldId !== null;

    if (!hasContainerField && !hasLegacyField) {
      warnings.push({
        id: `${node.id}_unassigned_field`,
        type: 'unassigned_field',
        message: `Game "${data.standing || node.id}" has no field assigned`,
        messageKey: 'unassigned_field',
        messageParams: {
            game: data.standing || node.id
        },
        affectedNodes: [node.id],
      });
    }
  }

  return warnings;
}

/**
 * Check for fields with no games assigned, only if other fields have games.
 */
export function checkUnusedFields(nodes: FlowNode[]): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];
  const fieldNodes = getFieldNodes(nodes);
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);

  if (gameNodes.length === 0) return [];

  // Helper to find field ID for a game
  const getFieldId = (node: FlowNode): string | null => {
    const data = node.data as GameNodeData;
    if (data.fieldId) return data.fieldId;
    if (node.parentId) {
      const parentStage = stageNodes.find((s) => s.id === node.parentId);
      if (parentStage && parentStage.parentId) return parentStage.parentId;
    }
    return null;
  };

  const activeFieldIds = new Set<string>();
  for (const node of gameNodes) {
    const fieldId = getFieldId(node);
    if (fieldId) activeFieldIds.add(fieldId);
  }

  for (const fieldNode of fieldNodes) {
    if (!activeFieldIds.has(fieldNode.id)) {
      warnings.push({
        id: `unused_field_${fieldNode.id}`,
        type: 'unused_field',
        message: `Field "${fieldNode.data.name}" has no games assigned`,
        messageKey: 'unused_field',
        messageParams: {
          field: fieldNode.data.name,
        },
        affectedNodes: [fieldNode.id],
      });
    }
  }

  return warnings;
}
