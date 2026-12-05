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

interface OfficialRef {
  officialId: string | null;
  officialStr: string;
}

/**
 * Resolve an official reference into an ID (when it is a string team ID) and a
 * display string (team label for an ID, formatted reference for an object).
 */
function resolveOfficial(
  official: GameNodeData['official'],
  globalTeams: GlobalTeam[]
): OfficialRef {
  if (typeof official === 'string') {
    // Resolve team label for display if it's an ID
    const team = globalTeams.find((t) => t.id === official);
    return { officialId: official, officialStr: team?.label || official };
  }
  if (official && typeof official === 'object') {
    return { officialId: null, officialStr: formatTeamReference(official) };
  }
  return { officialId: null, officialStr: '' };
}

function officialPlayingError(
  node: FlowNode,
  data: GameNodeData,
  officialStr: string,
  suffix: string,
  affectedNodes: string[]
): FlowValidationError {
  return {
    id: `${node.id}_official_playing_${suffix}`,
    type: 'official_playing',
    message: `Game "${data.standing}": Team "${officialStr}" cannot officiate a game they are playing in`,
    messageKey: 'official_playing',
    messageParams: {
      game: data.standing,
      team: officialStr,
    },
    affectedNodes,
  };
}

/** Check the v2 direct-ID home/away assignments against the official. */
function checkOfficialVsTeamIds(
  node: FlowNode,
  data: GameNodeData,
  officialId: string | null,
  officialStr: string,
  errors: FlowValidationError[]
): void {
  if (data.homeTeamId && (data.homeTeamId === officialId || data.homeTeamId === officialStr)) {
    errors.push(officialPlayingError(node, data, officialStr, 'home_v2', [node.id]));
  }
  if (data.awayTeamId && (data.awayTeamId === officialId || data.awayTeamId === officialStr)) {
    errors.push(officialPlayingError(node, data, officialStr, 'away_v2', [node.id]));
  }
}

/** Check a v1 teamToGame edge for the given slot against the official. */
function checkOfficialVsEdge(
  node: FlowNode,
  data: GameNodeData,
  edge: FlowEdge | undefined,
  nodes: FlowNode[],
  officialStr: string,
  slot: 'home' | 'away',
  errors: FlowValidationError[]
): void {
  if (!edge || !isTeamToGameEdge(edge)) return;
  const teamNode = nodes.find((n) => n.id === edge.source);
  if (!teamNode || !isTeamNode(teamNode)) return;
  const teamStr = formatTeamReference(teamNode.data.reference);
  if (teamStr === officialStr) {
    errors.push(officialPlayingError(node, data, officialStr, slot, [node.id, teamNode.id]));
  }
}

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

    const { officialId, officialStr } = resolveOfficial(data.official, globalTeams);

    // Check if official matches home/away team (v2 direct ID)
    checkOfficialVsTeamIds(node, data, officialId, officialStr, errors);

    // Check if official matches home/away team (v1 edges)
    checkOfficialVsEdge(node, data, homeEdge, nodes, officialStr, 'home', errors);
    checkOfficialVsEdge(node, data, awayEdge, nodes, officialStr, 'away', errors);
  }

  return errors;
}