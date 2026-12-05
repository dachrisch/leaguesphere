/**
 * Validation rule family: progression.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowEdge,
  FlowNode,
  FlowValidationError,
  GameNodeData,
  StageNode,
} from '../../types/flowchart';
import {
  isGameNode,
  isGameToGameEdge,
  isStageNode,
  isStageToGameEdge,
} from '../../types/flowchart';

/**
 * Check for progression integrity (Phase 3).
 * Verifies that winner/loser paths and rank paths are valid and complete.
 */
export function checkProgressionIntegrity(
  nodes: FlowNode[],
  edges: FlowEdge[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);

  // Map to find stage for each node
  const nodeToStage = new Map<string, StageNode>();
  for (const node of gameNodes) {
    if (node.parentId) {
      const stage = stageNodes.find(s => s.id === node.parentId);
      if (stage) {
        nodeToStage.set(node.id, stage);
      }
    }
  }

  // Check each edge for logical progression
  for (const edge of edges) {
    let sourceStage: StageNode | undefined;
    let targetStage: StageNode | undefined;
    let sourceName: string = '';
    let targetName: string = '';

    if (isGameToGameEdge(edge)) {
      sourceStage = nodeToStage.get(edge.source);
      targetStage = nodeToStage.get(edge.target);
      const sourceGame = gameNodes.find(n => n.id === edge.source);
      const targetGame = gameNodes.find(n => n.id === edge.target);
      sourceName = sourceGame?.data.standing || edge.source;
      targetName = targetGame?.data.standing || edge.target;
    } else if (isStageToGameEdge(edge)) {
      sourceStage = stageNodes.find(s => s.id === edge.source);
      targetStage = stageNodes.find(s => s.id === (nodes.find(n => n.id === edge.target)?.parentId));
      const targetGame = gameNodes.find(n => n.id === edge.target);
      sourceName = sourceStage?.data.name || edge.source;
      targetName = targetGame?.data.standing || edge.target;
    }

    if (sourceStage && targetStage) {
      // Progression should go to a stage with same or higher order
      if (targetStage.data.order < sourceStage.data.order) {
        errors.push({
          id: `progression_order_${edge.id}`,
          type: 'progression_order',
          message: `Progression from "${sourceName}" (${sourceStage.data.name}) to earlier stage "${targetStage.data.name}"`,
          messageKey: 'progression_order',
          messageParams: {
            sourceGame: sourceName,
            sourceStage: sourceStage.data.name,
            targetGame: targetName,
            targetStage: targetStage.data.name
          },
          affectedNodes: [edge.source, edge.target],
        });
      }
    }
  }

  return errors;
}

/**
 * Check that every progression reference can actually resolve (#2038).
 *
 * A home/away `winner`/`loser` ref is authoritative via its maintained
 * `gameToGame` edge (source game -> target game + slot) — that stays correct
 * even when several games share a `standing`. Only refs without an edge fall
 * back to `matchName` matching, and then the name must resolve to exactly one
 * game. Rank/groupRank refs must point at an existing stage.
 *
 * These are BLOCKING errors (unlike the old non-blocking warning): publishing a
 * gameday whose progression cannot resolve would otherwise silently break on
 * game day. Mirrors the backend `CanvasProgressionValidator`.
 */
export function checkProgressionReferences(
  nodes: FlowNode[],
  edges: FlowEdge[]
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);
  const gameById = new Map(gameNodes.map((g) => [g.id, g]));

  const standingToGames = new Map<string, FlowNode[]>();
  for (const node of gameNodes) {
    const standing = (node.data as GameNodeData).standing;
    if (!standing) continue;
    const list = standingToGames.get(standing) ?? [];
    list.push(node);
    standingToGames.set(standing, list);
  }
  const stageById = new Map(stageNodes.map((s) => [s.id, s]));
  const stageByName = new Map(stageNodes.map((s) => [s.data.name, s]));

  const addError = (
    node: FlowNode,
    slot: string,
    type: FlowValidationError['type'],
    messageKey: string,
    messageParams: Record<string, unknown>
  ) => {
    errors.push({
      id: `${node.id}_${type}_${slot}`,
      type,
      message: `Progression reference for ${slot} cannot be resolved`,
      messageKey,
      messageParams,
      affectedNodes: [node.id],
    });
  };

  const checkWinnerLoser = (
    ref: { type: string; matchName?: string },
    node: FlowNode,
    slot: 'home' | 'away' | 'official',
    gameLabel: string
  ): void => {
    // Home/away refs are wired by edge; officials have no edge port.
    if (slot !== 'official') {
      const edge = edges.find(
        (e) => isGameToGameEdge(e) && e.target === node.id && e.targetHandle === slot
      );
      if (edge) {
        const source = gameById.get(edge.source);
        if (!source) {
          addError(node, slot, 'broken_progression', 'broken_progression', {
            game: gameLabel,
            target: ref.matchName || '',
            slot,
          });
        } else if (source.id === node.id) {
          addError(node, slot, 'self_reference', 'self_progression', {
            game: gameLabel,
            slot,
          });
        }
        return;
      }
    }
    const candidates = ref.matchName
      ? standingToGames.get(ref.matchName) ?? []
      : [];
    if (candidates.length === 0) {
      addError(node, slot, 'broken_progression', 'broken_progression', {
        game: gameLabel,
        target: ref.matchName || '',
        slot,
      });
    } else if (candidates.length > 1) {
      addError(node, slot, 'broken_progression', 'ambiguous_progression', {
        game: gameLabel,
        target: ref.matchName || '',
        count: candidates.length,
        slot,
      });
    } else if (candidates[0].id === node.id) {
      addError(node, slot, 'self_reference', 'self_progression', {
        game: gameLabel,
        slot,
      });
    }
  };

  const checkRank = (
    ref: { type: string; stageId?: string; stageName?: string },
    node: FlowNode,
    slot: 'home' | 'away' | 'official',
    gameLabel: string
  ): void => {
    const stage =
      (ref.stageId ? stageById.get(ref.stageId) : undefined) ??
      (ref.stageName ? stageByName.get(ref.stageName) : undefined);
    if (!stage) {
      addError(node, slot, 'broken_progression', 'broken_progression', {
        game: gameLabel,
        target: ref.stageName || '',
        slot,
      });
    }
  };

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;
    const gameLabel = data.standing || node.id;

    const check = (
      ref: { type: string; matchName?: string; stageId?: string; stageName?: string } | null,
      slot: 'home' | 'away' | 'official'
    ) => {
      if (!ref) return;
      if (ref.type === 'winner' || ref.type === 'loser') {
        checkWinnerLoser(ref, node, slot, gameLabel);
        return;
      }
      if (ref.type === 'rank' || ref.type === 'groupRank') {
        checkRank(ref, node, slot, gameLabel);
      }
    };

    check(data.homeTeamDynamic ?? null, 'home');
    check(data.awayTeamDynamic ?? null, 'away');
    check(data.official ?? null, 'official');
  }

  return errors;
}
