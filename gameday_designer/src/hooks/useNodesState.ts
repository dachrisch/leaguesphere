/**
 * useNodesState Hook
 *
 * Specialized hook for managing node-related state and operations:
 * - Node CRUD (add, update, delete)
 * - Container hierarchy (fields, stages, games)
 * - Hierarchy queries
 */

import { useCallback, useMemo } from 'react';
import { v4 as uuidv4 } from 'uuid';
import i18n from '../i18n/config';
import type {
  FlowNode,
  FieldNode,
  StageNode,
  GameNode,
  GameNodeData,
  TeamNodeData,
  FieldNodeData,
  StageNodeData,
  StageType,
  StageCategory,
} from '../types/flowchart';
import type { TournamentStructure } from '../utils/tournamentGenerator';
import {
  createFieldNode,
  createStageNode,
  createGameNodeInStage,
  isGameNode,
  isFieldNode,
  isStageNode,
} from '../types/flowchart';
import { recalculateStageGameTimes } from '../utils/timeCalculation';
import { DEFAULT_GAME_DURATION, DEFAULT_BREAK_BETWEEN_GAMES } from '../utils/tournamentConstants';

/**
 * Recalculate start times for all (non-manual) games of a stage after a
 * structural change. Returns the nodes array unchanged when the stage has
 * no configured start time (same policy as updateNode).
 */
function recalcStageTimes(nodes: FlowNode[], stageId: string): FlowNode[] {
  const stage = nodes.find((n): n is StageNode => n.id === stageId && isStageNode(n));
  if (!stage || !stage.data.startTime) return nodes;

  const games = nodes
    .filter((n): n is GameNode => isGameNode(n) && n.parentId === stageId)
    .sort((a, b) => (parseInt(a.data.standing) || 0) - (parseInt(b.data.standing) || 0));
  if (games.length === 0) return nodes;

  const timeUpdates = recalculateStageGameTimes(stage, games);
  return nodes.map((node): FlowNode => {
    const update = timeUpdates.find((u) => u.gameId === node.id);
    if (update && isGameNode(node) && !node.data.manualTime) {
      return { ...node, data: { ...node.data, startTime: update.startTime } } as FlowNode;
    }
    return node;
  });
}

/**
 * Options for adding a field node.
 */
export interface AddFieldOptions {
  name?: string;
  color?: string;
}

/**
 * Options for adding a stage node.
 */
export interface AddStageOptions {
  name?: string;
  category?: StageCategory;
  stageType?: StageType;
}

/**
 * Global scheduling defaults (from GamedayMetadata) used to seed newly
 * created stages' own defaults, and as a last-resort fallback for games
 * created in a stage that has none set.
 */
export interface GlobalScheduleDefaults {
  defaultGameDuration?: number;
  defaultBreakBetweenGames?: number;
}

export function useNodesState(
  nodes: FlowNode[],
  setNodes: React.Dispatch<React.SetStateAction<FlowNode[]>>,
  onNodesDeleted?: (nodeIds: string[]) => void,
  globalDefaults?: GlobalScheduleDefaults
) {
  const resolvedDefaultGameDuration = globalDefaults?.defaultGameDuration ?? DEFAULT_GAME_DURATION;
  const resolvedDefaultBreakBetweenGames = globalDefaults?.defaultBreakBetweenGames ?? DEFAULT_BREAK_BETWEEN_GAMES;

  /**
   * Add a new field container node.
   */
  const addFieldNode = useCallback(
    (options?: AddFieldOptions, includeStage: boolean = false): FieldNode => {
      const id = `field-${uuidv4()}`;
      const fieldCount = nodes.filter(isFieldNode).length;
      const name = options?.name ?? `Feld ${fieldCount + 1}`;
      const position = { x: 50 + fieldCount * 400, y: 50 };

      const newField = createFieldNode(id, { name, order: fieldCount, color: options?.color }, position);

      if (includeStage) {
        const stageId = `stage-${uuidv4()}`;
        const newStage = createStageNode(stageId, id, {
          name: i18n.t('domain:generatedName.preliminary'), category: 'preliminary', stageType: 'STANDARD', order: 0,
          defaultGameDuration: resolvedDefaultGameDuration,
          defaultBreakBetweenGames: resolvedDefaultBreakBetweenGames,
        });
        setNodes((nds) => [...nds, newField, newStage]);
      } else {
        setNodes((nds) => [...nds, newField]);
      }

      return newField;
    },
    [nodes, setNodes, resolvedDefaultGameDuration, resolvedDefaultBreakBetweenGames]
  );

  /**
   * Add a new stage container inside a field.
   */
  const addStageNode = useCallback(
    (fieldId: string, options?: AddStageOptions): StageNode | null => {
      const field = nodes.find((n) => n.id === fieldId && isFieldNode(n));
      if (!field) return null;

      const id = `stage-${uuidv4()}`;
      const existingStages = nodes.filter((n) => isStageNode(n) && n.parentId === fieldId);
      const stageCount = existingStages.length;

      let defaultName = i18n.t('domain:generatedName.preliminary');
      let defaultCategory: StageCategory = 'preliminary';
      if (stageCount === 1) {
        defaultName = i18n.t('domain:generatedName.finalStage');
        defaultCategory = 'final';
      } else if (stageCount > 1) {
        defaultName = `${i18n.t('domain:stage')} ${stageCount + 1}`;
        defaultCategory = 'custom';
      }

      const name = options?.name ?? defaultName;
      const category = options?.category ?? defaultCategory;
      const stageType = options?.stageType ?? 'STANDARD';
      const position = { x: 20, y: 60 + stageCount * 180 };

      const newStage = createStageNode(id, fieldId, {
        name, category, stageType, order: stageCount,
        defaultGameDuration: resolvedDefaultGameDuration,
        defaultBreakBetweenGames: resolvedDefaultBreakBetweenGames,
      }, position);
      setNodes((nds) => [...nds, newStage]);

      return newStage;
    },
    [nodes, setNodes, resolvedDefaultGameDuration, resolvedDefaultBreakBetweenGames]
  );

  /**
   * Helper to get target stage based on current selection.
   */
  const getTargetStage = useCallback(
    (selectedNodeId: string | null): StageNode | null => {
      if (!selectedNodeId) {
        const firstField = nodes.find(isFieldNode);
        if (firstField) return (nodes.find((n) => isStageNode(n) && n.parentId === firstField.id) as StageNode) || null;
        return null;
      }

      const selected = nodes.find((n) => n.id === selectedNodeId);
      if (!selected) return null;

      if (isStageNode(selected)) return selected;
      if (isGameNode(selected) && selected.parentId) {
        return (nodes.find((n) => n.id === selected.parentId && isStageNode(n)) as StageNode) || null;
      }

      if (isFieldNode(selected)) {
        const stages = nodes.filter((n) => isStageNode(n) && n.parentId === selected.id) as StageNode[];
        if (stages.length > 0) return stages[0];
      }

      return null;
    },
    [nodes]
  );

  /**
   * Ensure container hierarchy exists, creating if needed.
   * Returns the field and stage IDs (either existing or newly created).
   */
  const ensureContainerHierarchy = useCallback(
    (selectedNodeId: string | null): { fieldId: string; stageId: string } => {
      const target = getTargetStage(selectedNodeId);
      if (target && target.parentId) {
        return {
          fieldId: target.parentId,
          stageId: target.id,
        };
      }

      // Check for selected field that needs a stage
      const selected = selectedNodeId ? nodes.find((n) => n.id === selectedNodeId) : null;
      if (selected && isFieldNode(selected)) {
        const fieldId = selected.id;
        const stageId = `stage-${uuidv4()}`;
        const newStage = createStageNode(stageId, fieldId, {
          name: i18n.t('domain:generatedName.preliminary'), category: 'preliminary', stageType: 'STANDARD', order: 0,
          defaultGameDuration: resolvedDefaultGameDuration,
          defaultBreakBetweenGames: resolvedDefaultBreakBetweenGames,
        });
        setNodes((nds) => [...nds, newStage]);
        return { fieldId, stageId };
      }

      // Check if there's a field without stages
      const allFields = nodes.filter(isFieldNode) as FieldNode[];
      if (allFields.length > 0) {
        const firstField = allFields[0];
        const existingStages = nodes.filter((n) => isStageNode(n) && n.parentId === firstField.id);
        if (existingStages.length > 0) {
          return { fieldId: firstField.id, stageId: existingStages[0].id };
        }
        // Create stage in existing field
        const stageId = `stage-${uuidv4()}`;
        const newStage = createStageNode(stageId, firstField.id, {
          name: i18n.t('domain:generatedName.preliminary'), category: 'preliminary', stageType: 'STANDARD', order: 0,
          defaultGameDuration: resolvedDefaultGameDuration,
          defaultBreakBetweenGames: resolvedDefaultBreakBetweenGames,
        });
        setNodes((nds) => [...nds, newStage]);
        return { fieldId: firstField.id, stageId };
      }

      // Need to create both field and stage
      const fieldId = `field-${uuidv4()}`;
      const stageId = `stage-${uuidv4()}`;
      const fieldCount = nodes.filter(isFieldNode).length;

      const newField = createFieldNode(fieldId, { name: `Feld ${fieldCount + 1}`, order: fieldCount });
      const newStage = createStageNode(stageId, fieldId, {
        name: i18n.t('domain:generatedName.preliminary'), category: 'preliminary', stageType: 'STANDARD', order: 0,
        defaultGameDuration: resolvedDefaultGameDuration,
        defaultBreakBetweenGames: resolvedDefaultBreakBetweenGames,
      });

      setNodes((nds) => [...nds, newField, newStage]);

      return { fieldId, stageId };
    },
    [nodes, setNodes, getTargetStage, resolvedDefaultGameDuration, resolvedDefaultBreakBetweenGames]
  );

  /**
   * Add a new game node inside a stage.
   * If stageId is not provided, find or create default stage.
   */
  const addGameNodeInStage = useCallback(
    (stageId?: string, options?: Partial<Omit<GameNodeData, 'type'>>): GameNode => {
      let targetStageId = stageId;
      let hierarchyCreated: { fieldId: string; stageId: string } | null = null;

      if (!targetStageId) {
        hierarchyCreated = ensureContainerHierarchy(null);
        targetStageId = hierarchyCreated.stageId;
      }

      const id = `game-${uuidv4()}`;
      // Note: We use nodes from closure here, which might be stale if hierarchy was just created.
      // However, we rely on setNodes being batched or sequential in tests.
      const gamesInStage = nodes.filter((n) => isGameNode(n) && n.parentId === targetStageId);
      const standing = options?.standing ?? `${i18n.t('domain:game')} ${nodes.filter(isGameNode).length + 1}`;
      const position = { x: 30, y: 50 + gamesInStage.length * 120 };

      const targetStage = nodes.find((n): n is StageNode => n.id === targetStageId && isStageNode(n));
      const duration = options?.duration
        ?? targetStage?.data.defaultGameDuration
        ?? resolvedDefaultGameDuration;
      const breakAfter = options?.breakAfter
        ?? targetStage?.data.defaultBreakBetweenGames
        ?? resolvedDefaultBreakBetweenGames;

      const newGame = createGameNodeInStage(id, targetStageId!, { ...options, standing, duration, breakAfter }, position);

      if (hierarchyCreated) {
        // We already called setNodes in ensureContainerHierarchy, but we need to add the game too.
        // To avoid multiple state updates and race conditions, we should ideally do this in one go.
        // But for now, we'll just add the game.
        setNodes((nds) => [...nds, newGame]);
      } else {
        setNodes((nds) => [...nds, newGame]);
      }

      return newGame;
    },
    [nodes, setNodes, ensureContainerHierarchy, resolvedDefaultGameDuration, resolvedDefaultBreakBetweenGames]
  );

  /**
   * Move a game node to another stage (Issue #1921).
   *
   * Handles moves within the same field and across fields. The game is
   * re-parented, re-positioned below the target stage's existing games,
   * and its stage metadata is synced from the target stage. Start times
   * of both affected stages are recalculated (manually set times are kept).
   *
   * Returns true when the move was applied, false when it was rejected
   * (unknown game/stage, or the game already belongs to the target stage).
   */
  const moveNodeToStage = useCallback(
    (gameId: string, targetStageId: string): boolean => {
      const game = nodes.find((n): n is GameNode => n.id === gameId && isGameNode(n));
      const targetStage = nodes.find((n): n is StageNode => n.id === targetStageId && isStageNode(n));
      if (!game || !targetStage || !targetStage.parentId) return false;
      if (game.parentId === targetStageId) return false;
      const sourceStageId = game.parentId;

      setNodes((prevNodes) => {
        const gamesInTarget = prevNodes.filter(
          (n) => isGameNode(n) && n.parentId === targetStageId
        );
        const position = { x: 30, y: 50 + gamesInTarget.length * 120 };

        // Remove the game, then re-insert it after the last game of the
        // target stage so the list order stays stable.
        const withoutGame = prevNodes.filter((n) => n.id !== gameId);
        const movedGame: GameNode = {
          ...game,
          parentId: targetStageId,
          position,
          data: {
            ...game.data,
            stage: targetStage.data.name,
            stageType: targetStage.data.stageType,
          },
        };

        let insertIndex = withoutGame.length;
        for (let i = withoutGame.length - 1; i >= 0; i--) {
          if (isGameNode(withoutGame[i]) && withoutGame[i].parentId === targetStageId) {
            insertIndex = i + 1;
            break;
          }
        }

        const updated = [
          ...withoutGame.slice(0, insertIndex),
          movedGame,
          ...withoutGame.slice(insertIndex),
        ];

        // Recalculate start times of both affected stages to resolve
        // timing collisions (conflict handling for the move).
        const withTargetTimes = recalcStageTimes(updated, targetStageId);
        return sourceStageId
          ? recalcStageTimes(withTargetTimes, sourceStageId)
          : withTargetTimes;
      });

      return true;
    },
    [nodes, setNodes]
  );

  /**
   * Update a node's data.
   */
  const updateNode = useCallback(
    (nodeId: string, data: Partial<TeamNodeData | GameNodeData | FieldNodeData | StageNodeData>) => {
      setNodes((prevNodes) => {
        const updatedNodes = prevNodes.map((node): FlowNode => {
          if (node.id === nodeId) {
            return { ...node, data: { ...node.data, ...data } } as FlowNode;
          }
          return node;
        });

        const updatedNode = updatedNodes.find((n) => n.id === nodeId);

        if (updatedNode && isStageNode(updatedNode) && 'startTime' in data) {
          const stage = updatedNode;
          const games = updatedNodes
            .filter((n): n is GameNode => isGameNode(n) && n.parentId === stage.id)
            .sort((a, b) => (parseInt(a.data.standing) || 0) - (parseInt(b.data.standing) || 0));

          if (games.length > 0) {
            const timeUpdates = recalculateStageGameTimes(stage, games);
            return updatedNodes.map((node): FlowNode => {
              const update = timeUpdates.find((u) => u.gameId === node.id);
              if (update && isGameNode(node) && !node.data.manualTime) {
                return { ...node, data: { ...node.data, startTime: update.startTime } } as FlowNode;
              }
              return node;
            });
          }
        }

        if (updatedNode && isGameNode(updatedNode) && ('breakAfter' in data || 'duration' in data || 'startTime' in data)) {
          const stageId = updatedNode.parentId;
          if (stageId) {
            const stage = updatedNodes.find((n): n is StageNode => n.id === stageId && isStageNode(n));
            if (stage && stage.data.startTime) {
              const games = updatedNodes
                .filter((n): n is GameNode => isGameNode(n) && n.parentId === stageId)
                .sort((a, b) => (parseInt(a.data.standing) || 0) - (parseInt(b.data.standing) || 0));

              if (games.length > 0) {
                const timeUpdates = recalculateStageGameTimes(stage, games);
                return updatedNodes.map((node): FlowNode => {
                  const update = timeUpdates.find((u) => u.gameId === node.id);
                  if (update && isGameNode(node) && !node.data.manualTime) {
                    return { ...node, data: { ...node.data, startTime: update.startTime } } as FlowNode;
                  }
                  return node;
                });
              }
            }
          }
        }

        return updatedNodes;
      });
    },
    [setNodes]
  );

  /**
   * Delete a node and its children (cascade).
   */
  const deleteNode = useCallback(
    (nodeId: string, onEdgesDeleted?: (nodeIds: string[]) => void) => {
      // Find nodes to delete using current state to ensure accuracy
      const nodeToDelete = nodes.find((n) => n.id === nodeId);
      const nodeIdsToDelete = new Set<string>([nodeId]);

      if (nodeToDelete) {
        if (isFieldNode(nodeToDelete)) {
          const stages = nodes.filter((n) => isStageNode(n) && n.parentId === nodeId);
          stages.forEach((stage) => {
            nodeIdsToDelete.add(stage.id);
            nodes.filter((n) => n.parentId === stage.id).forEach((child) => nodeIdsToDelete.add(child.id));
          });
        } else if (isStageNode(nodeToDelete)) {
          nodes.filter((n) => n.parentId === nodeId).forEach((child) => nodeIdsToDelete.add(child.id));
        }
      }

      const deletedIds = Array.from(nodeIdsToDelete);
      setNodes((nds) => nds.filter((n) => !nodeIdsToDelete.has(n.id)));
      
      if (onNodesDeleted) {
        onNodesDeleted(deletedIds);
      }
      if (onEdgesDeleted) {
        onEdgesDeleted(deletedIds);
      }
    },
    [nodes, setNodes, onNodesDeleted]
  );

  /**
   * Add a complete tournament structure.
   */
  const addBulkTournament = useCallback(
    (structure: TournamentStructure, clearExisting: boolean = false): void => {
      setNodes((prevNodes) => {
        const base = clearExisting ? [] : prevNodes;
        return [...base, ...structure.fields, ...structure.stages, ...structure.games];
      });
    },
    [setNodes]
  );

  const getGameField = useCallback(
    (gameId: string): FieldNode | null => {
      const game = nodes.find((n) => n.id === gameId && isGameNode(n));
      if (!game?.parentId) return null;
      const stage = nodes.find((n) => n.id === game.parentId && isStageNode(n));
      if (!stage?.parentId) return null;
      const field = nodes.find((n) => n.id === stage.parentId && isFieldNode(n));
      return (field as FieldNode) || null;
    },
    [nodes]
  );

  const getGameStage = useCallback(
    (gameId: string): StageNode | null => {
      const game = nodes.find((n) => n.id === gameId && isGameNode(n));
      if (!game?.parentId) return null;
      const stage = nodes.find((n) => n.id === game.parentId && isStageNode(n));
      return (stage as StageNode) || null;
    },
    [nodes]
  );

    return useMemo(() => ({

      addFieldNode,

      addStageNode,

      addGameNodeInStage,

      moveNodeToStage,

      updateNode,

      deleteNode,

      addBulkTournament,

      ensureContainerHierarchy,

      getTargetStage,

      getGameField,

      getGameStage,

    }), [addFieldNode, addStageNode, addGameNodeInStage, moveNodeToStage, updateNode, deleteNode, addBulkTournament, ensureContainerHierarchy, getTargetStage, getGameField, getGameStage]);

  }

  