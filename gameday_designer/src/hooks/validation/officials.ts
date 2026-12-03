/**
 * Validation rule family: officials.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowEdge,
  FlowNode,
  FlowValidationError,
  GameNodeData,
  GlobalTeam,
} from '../../types/flowchart';
import {
  isGameNode,
  isTeamNode,
  isTeamToGameEdge,
} from '../../types/flowchart';
import { formatTeamReference } from '../../utils/teamReference';

/**
 * Check if official is one of the playing teams.
 */
export function checkOfficialPlaying(
  nodes: FlowNode[],
  edges: FlowEdge[],
  globalTeams: GlobalTeam[] = []
): FlowValidationError[] {
  const errors: FlowValidationError[] = [];

  const gameNodes = nodes.filter(isGameNode);

  for (const node of gameNodes) {
    const data = node.data as GameNodeData;

    if (!data.official) continue;

    // Get the team references connected to home and away
    const homeEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'home'
    );
    const awayEdge = edges.find(
      (e) => e.target === node.id && e.targetHandle === 'away'
    );

    const official = data.official;
    let officialId: string | null = null;
    let officialStr = '';

    if (typeof official === 'string') {
      officialId = official;
      // Resolve team label for display if it's an ID
      const team = globalTeams.find(t => t.id === official);
      officialStr = team?.label || official;
    } else if (official && typeof official === 'object') {
      officialStr = formatTeamReference(official);
    }

    // Check if official matches home team (v2 direct ID)
    if (data.homeTeamId && (data.homeTeamId === officialId || data.homeTeamId === officialStr)) {
      errors.push({
        id: `${node.id}_official_playing_home_v2`,
        type: 'official_playing',
        message: `Game "${data.standing}": Team "${officialStr}" cannot officiate a game they are playing in`,
        messageKey: 'official_playing',
        messageParams: {
            game: data.standing,
            team: officialStr
        },
        affectedNodes: [node.id],
      });
    }

    // Check if official matches away team (v2 direct ID)
    if (data.awayTeamId && (data.awayTeamId === officialId || data.awayTeamId === officialStr)) {
      errors.push({
        id: `${node.id}_official_playing_away_v2`,
        type: 'official_playing',
        message: `Game "${data.standing}": Team "${officialStr}" cannot officiate a game they are playing in`,
        messageKey: 'official_playing',
        messageParams: {
            game: data.standing,
            team: officialStr
        },
        affectedNodes: [node.id],
      });
    }

    // Check if official matches home team (v1 edges)
    if (homeEdge && isTeamToGameEdge(homeEdge)) {
      const homeNode = nodes.find((n) => n.id === homeEdge.source);
      if (homeNode && isTeamNode(homeNode)) {
        const homeData = homeNode.data;
        const homeStr = formatTeamReference(homeData.reference);
        if (homeStr === officialStr) {
          errors.push({
            id: `${node.id}_official_playing_home`,
            type: 'official_playing',
            message: `Game "${data.standing}": Team "${officialStr}" cannot officiate a game they are playing in`,
            messageKey: 'official_playing',
            messageParams: {
                game: data.standing,
                team: officialStr
            },
            affectedNodes: [node.id, homeNode.id],
          });
        }
      }
    }

    // Check if official matches away team
    if (awayEdge && isTeamToGameEdge(awayEdge)) {
      const awayNode = nodes.find((n) => n.id === awayEdge.source);
      if (awayNode && isTeamNode(awayNode)) {
        const awayData = awayNode.data;
        const awayStr = formatTeamReference(awayData.reference);
        if (awayStr === officialStr) {
          errors.push({
            id: `${node.id}_official_playing_away`,
            type: 'official_playing',
            message: `Game "${data.standing}": Team "${officialStr}" cannot officiate a game they are playing in`,
            messageKey: 'official_playing',
            messageParams: {
                game: data.standing,
                team: officialStr
            },
            affectedNodes: [node.id, awayNode.id],
          });
        }
      }
    }
  }

  return errors;
}
