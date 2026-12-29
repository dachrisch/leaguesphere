/**
 * Read-only rendering of a home/away cell that holds a dynamic reference.
 * Extracted from GameTable so the component file stays within the source-size
 * budget. Behavior is identical to the previous inline branch.
 */

import React from 'react';
import type { TFunction } from 'i18next';
import type { GameNode, FlowNode, FlowEdge, GameNodeData, HighlightedElement } from '../../../types/flowchart';
import { isRankReference } from '../../../types/designer';
import { findSourceGameForReference, findSourceStageForReference } from '../../../utils/edgeAnalysis';
import { getTeamReferenceDisplayName } from '../../../utils/teamReference';

/** The slot's reference above the team: winner/loser, group place or fallback. */
export function dynamicReferenceLabel(
  dynamicRef: NonNullable<GameNodeData['homeTeamDynamic']>,
  t: TFunction,
): string {
  switch (dynamicRef.type) {
    case 'winner':
      return `${t('ui:label.winner')} ${dynamicRef.matchName}`;
    case 'loser':
      return `${t('ui:label.loser')} ${dynamicRef.matchName}`;
    case 'rank':
      return t('ui:message.placeFrom', {
        place: dynamicRef.place,
        stage: dynamicRef.stageName,
      });
    case 'groupRank':
      return t('ui:message.placeInGroup', {
        place: dynamicRef.place,
        group: dynamicRef.groupName,
        stage: dynamicRef.stageName,
      });
    default:
      return getTeamReferenceDisplayName(dynamicRef);
  }
}

export interface ReadOnlyTeamCellProps {
  game: GameNode;
  slot: 'home' | 'away';
  dynamicRef: NonNullable<GameNodeData['homeTeamDynamic']>;
  resolvedName?: string;
  isWinner: boolean;
  isReferencingUpstream: boolean;
  edges: FlowEdge[];
  allNodes: FlowNode[];
  onSelectNode: (nodeId: string | null) => void;
  onHighlightElement: (id: string, type: HighlightedElement['type']) => void;
  onDynamicReferenceClick?: (sourceGameId: string) => void;
  t: TFunction;
}

const ReadOnlyTeamCell: React.FC<ReadOnlyTeamCellProps> = ({
  game,
  slot,
  dynamicRef,
  resolvedName,
  isWinner,
  isReferencingUpstream,
  edges,
  allNodes,
  onSelectNode,
  onHighlightElement,
  onDynamicReferenceClick,
  t,
}) => (
  <div
    onClick={(e) => {
      e.stopPropagation();
      onSelectNode(game.id);
      onHighlightElement(game.id, 'game');
      if (onDynamicReferenceClick) {
        if (isRankReference(dynamicRef)) {
          const source = findSourceStageForReference(game.id, slot, edges, allNodes);
          if (source) onDynamicReferenceClick(source.stage.id);
        } else {
          const sourceGame = findSourceGameForReference(game.id, slot, edges, allNodes);
          if (sourceGame) onDynamicReferenceClick(sourceGame.id);
        }
      }
    }}
    style={{ cursor: 'pointer' }}
    className={`d-flex flex-column ${isReferencingUpstream ? 'referencing-highlight' : ''}`}
  >
    <span className="small text-muted mb-1">
      {dynamicReferenceLabel(dynamicRef, t)}
    </span>
    {resolvedName ? (
      <div className={isWinner ? 'text-success d-flex align-items-center' : 'text-primary'}>
        <strong className={isWinner ? 'fw-bold' : ''}>{resolvedName}</strong>
        {isWinner && <i className="bi bi-trophy-fill text-warning ms-2" title={t('ui:label.winner')} />}
      </div>
    ) : (
      <span className="text-muted italic">{t('ui:label.tbd')}</span>
    )}
  </div>
);

export default ReadOnlyTeamCell;