/**
 * Flowchart Import Utility
 *
 * Converts schedule JSON format into the flowchart graph state,
 * creating nodes, edges, and auto-layout.
 */

import { v4 as uuidv4 } from 'uuid';
import type {
  FlowState,
  FlowNode,
  FlowEdge,
  GameInputHandle,
  GlobalTeam,
  GameNodeData,
} from '../types/flowchart';
import {
  createFieldNode,
  createStageNode,
  createGameNodeInStage,
  createGameToGameEdge,
} from '../types/flowchart';
import type { ScheduleJson, TeamReference } from '../types/designer';
import { parseTeamReference } from './teamReference';
import { getTeamColor } from './tournamentConstants';
import i18n from '../i18n/config';

/**
 * Result of the import operation.
 */
export interface ImportResult {
  /** Whether the import was successful */
  success: boolean;
  /** The imported flow state (if successful) */
  state?: FlowState;
  /** Warning messages (non-fatal issues) */
  warnings: string[];
  /** Error messages (fatal issues) */
  errors: string[];
}

// Auto-layout removed - not needed for global team pool approach
// Games are positioned within their container hierarchies (fields/stages)

/** Mutable accumulators shared across the import passes. */
interface ImportContext {
  nodes: FlowNode[];
  globalTeams: GlobalTeam[];
  /** label -> team id, for deduplicating the global team pool */
  teamLabelMap: Map<string, string>;
  /** standing -> game id, for wiring references in the second pass */
  gameNodeMap: Map<string, string>;
  warnings: string[];
  /** monotonically increasing order counter for global teams */
  teamOrder: number;
}

/**
 * Import schedule JSON into a flow state.
 *
 * Builds the v2 container hierarchy (field -> stage -> game), matching
 * what the designer canvas and hand-built schedules already use, instead
 * of the older flat model (game.data.fieldId + a separate fields array).
 *
 * @param json - The schedule JSON to import
 * @returns Import result with state or errors
 */
export function importFromScheduleJson(json: unknown): ImportResult {
  // Validate input
  if (!Array.isArray(json)) {
    return {
      success: false,
      errors: [i18n.t('validation:scheduleImport.inputExpectedArray')],
      warnings: [],
    };
  }

  const ctx: ImportContext = {
    nodes: [],
    globalTeams: [],
    teamLabelMap: new Map(),
    gameNodeMap: new Map(),
    warnings: [],
    teamOrder: 0,
  };
  const edges: FlowEdge[] = [];

  // First pass: Create field/stage/game container nodes, collect unique team labels
  for (let fieldIdx = 0; fieldIdx < json.length; fieldIdx++) {
    buildFieldContainers(json[fieldIdx] as ScheduleJson, fieldIdx, ctx);
  }

  // Second pass: Assign teams to games and create GameToGameEdges
  for (const fieldSchedule of json as ScheduleJson[]) {
    assignFieldTeams(fieldSchedule, ctx, edges);
  }

  return {
    success: true,
    state: {
      nodes: ctx.nodes,
      edges,
      globalTeams: ctx.globalTeams,
      globalTeamGroups: [],
    },
    warnings: ctx.warnings,
    errors: [],
  };
}

/**
 * First pass, per field: create the field container and all of its
 * stage/game descendants, and collect static teams into the global pool.
 */
function buildFieldContainers(
  fieldSchedule: ScheduleJson,
  fieldIdx: number,
  ctx: ImportContext
): void {
  // Validate field entry
  if (!fieldSchedule || typeof fieldSchedule !== 'object') {
    ctx.warnings.push(
      i18n.t('validation:scheduleImport.fieldInvalidSkipped', {
        index: fieldIdx + 1,
      })
    );
    return;
  }

  // Create field container node
  const fieldId = `field-${uuidv4()}`;
  const fieldName = String(fieldSchedule.field ?? `Field ${fieldIdx + 1}`);
  ctx.nodes.push(createFieldNode(fieldId, { name: fieldName, order: fieldIdx }));

  if (!Array.isArray(fieldSchedule.games)) {
    ctx.warnings.push(
      i18n.t('validation:scheduleImport.fieldNoGames', { field: fieldName })
    );
    return;
  }

  // One stage container node per unique stage name within this field
  const stageIdByName = new Map<string, string>();

  for (let gameIdx = 0; gameIdx < fieldSchedule.games.length; gameIdx++) {
    buildGameContainer(fieldSchedule.games[gameIdx], gameIdx, fieldId, fieldName, stageIdByName, ctx);
  }
}

/**
 * First pass, per game: create the (lazily-created) stage container and the
 * game node, then register any static home/away teams in the global pool.
 */
function buildGameContainer(
  game: ScheduleJson['games'][number],
  gameIdx: number,
  fieldId: string,
  fieldName: string,
  stageIdByName: Map<string, string>,
  ctx: ImportContext
): void {
  if (!game || typeof game !== 'object') {
    ctx.warnings.push(
      i18n.t('validation:scheduleImport.fieldGameInvalidSkipped', {
        field: fieldName,
        index: gameIdx + 1,
      })
    );
    return;
  }

  const stageName = game.stage || 'Preliminary';
  let stageId = stageIdByName.get(stageName);
  if (!stageId) {
    stageId = `stage-${uuidv4()}`;
    ctx.nodes.push(createStageNode(stageId, fieldId, { name: stageName, order: stageIdByName.size }));
    stageIdByName.set(stageName, stageId);
  }

  const gameId = `game-${uuidv4()}`;
  const standing = game.standing || `Game ${gameIdx + 1}`;

  // Track for assignments
  ctx.gameNodeMap.set(standing, gameId);

  // Create game node inside its stage (teams will be assigned in second pass)
  const gameNode = createGameNodeInStage(gameId, stageId, {
    stage: stageName,
    standing,
    official: game.official ? parseTeamReference(game.official) : null,
    breakAfter: game.break_after ?? 0,
    homeTeamId: null,
    awayTeamId: null,
    homeTeamDynamic: null,
    awayTeamDynamic: null,
  });

  ctx.nodes.push(gameNode);

  // Collect unique team labels for global team pool (static teams only)
  for (const refStr of [game.home, game.away]) {
    collectGlobalTeam(refStr, ctx);
  }
}

/**
 * Register a static team reference in the global team pool if it is new.
 * Non-static references (winner/loser/group/standing) are ignored here.
 */
function collectGlobalTeam(refStr: string, ctx: ImportContext): void {
  if (!refStr) return;

  const parsed = parseTeamReference(refStr);

  // Only create global teams for static references (not winner/loser)
  if (parsed.type !== 'static') return;

  const label = parsed.name;
  if (ctx.teamLabelMap.has(label)) return;

  const teamId = `team-${uuidv4()}`;
  ctx.teamLabelMap.set(label, teamId);

  const currentOrder = ctx.teamOrder++;
  const newTeam: GlobalTeam = {
    id: teamId,
    label,
    groupId: null,
    order: currentOrder,
    color: getTeamColor(currentOrder),
  };
  ctx.globalTeams.push(newTeam);
}

/**
 * Second pass, per field: assign teams and wire game-to-game edges for
 * every game on the field.
 */
function assignFieldTeams(
  fieldSchedule: ScheduleJson,
  ctx: ImportContext,
  edges: FlowEdge[]
): void {
  if (!Array.isArray(fieldSchedule.games)) return;

  for (const game of fieldSchedule.games) {
    if (!game || typeof game !== 'object') continue;

    const gameId = ctx.gameNodeMap.get(game.standing);
    if (!gameId) continue;

    // Find the game node
    const gameNode = ctx.nodes.find((n) => n.id === gameId);
    if (!gameNode) continue;
    const gameData = gameNode.data as GameNodeData;

    // Process home and away teams
    for (const [refStr, slot] of [
      [game.home, 'home'],
      [game.away, 'away'],
    ] as const) {
      assignSlot(game, refStr, slot, gameId, gameData, ctx, edges);
    }
  }
}

/**
 * Second pass, per slot: resolve a single home/away reference to either a
 * dynamic game-to-game edge or a static team assignment.
 */
function assignSlot(
  game: ScheduleJson['games'][number],
  refStr: string,
  slot: 'home' | 'away',
  gameId: string,
  gameData: GameNodeData,
  ctx: ImportContext,
  edges: FlowEdge[]
): void {
  if (!refStr) return;

  const parsed = parseTeamReference(refStr);

  if (parsed.type === 'winner' || parsed.type === 'loser') {
    assignDynamicSlot(game, parsed, slot, gameId, gameData, ctx, edges);
  } else if (parsed.type === 'static') {
    assignStaticSlot(parsed.name, slot, gameData, ctx);
  }
  // Note: Other reference types (groupTeam, standing) are not supported in import
  // They would need additional context (group/standing mappings)
}

/**
 * Wire a game-to-game edge for a winner/loser reference and mirror the
 * dynamic reference onto the target game node's own data.
 */
function assignDynamicSlot(
  game: ScheduleJson['games'][number],
  parsed: Extract<TeamReference, { type: 'winner' | 'loser' }>,
  slot: 'home' | 'away',
  gameId: string,
  gameData: GameNodeData,
  ctx: ImportContext,
  edges: FlowEdge[]
): void {
  const sourceGameId = ctx.gameNodeMap.get(parsed.matchName);
  if (!sourceGameId) {
    ctx.warnings.push(
      i18n.t('validation:scheduleImport.matchNotFound', {
        game: game.standing,
        match: parsed.matchName,
      })
    );
    return;
  }

  edges.push(
    createGameToGameEdge(
      `edge-${uuidv4()}`,
      sourceGameId,
      parsed.type,
      gameId,
      slot as GameInputHandle
    )
  );

  // Mirror the edge onto the game node's own data. GameTable and
  // exportToScheduleJson read data.homeTeamDynamic/awayTeamDynamic
  // directly and never re-derive it from edges (that only happens
  // via the useEdgesState mutators the interactive canvas uses).
  if (slot === 'home') {
    gameData.homeTeamDynamic = parsed;
  } else {
    gameData.awayTeamDynamic = parsed;
  }
}

/**
 * Assign a static team to the target game node's home/away slot via the
 * global team pool.
 */
function assignStaticSlot(
  name: string,
  slot: 'home' | 'away',
  gameData: GameNodeData,
  ctx: ImportContext
): void {
  const teamId = ctx.teamLabelMap.get(name);
  if (!teamId) return; // pragma: no branch -- static home/away refs are always registered in teamLabelMap during the first pass

  // Update game node with team assignment
  if (slot === 'home') {
    gameData.homeTeamId = teamId;
  } else {
    gameData.awayTeamId = teamId;
  }
}

/**
 * Validate that JSON is in the expected schedule format.
 *
 * @param json - The JSON to validate
 * @returns Array of validation error messages
 */
export function validateScheduleJson(json: unknown): string[] {
  const errors: string[] = [];

  if (!Array.isArray(json)) {
    return [i18n.t('validation:scheduleImport.inputMustBeArray')];
  }

  for (let i = 0; i < json.length; i++) {
    const entry = json[i];
    const prefix = i18n.t('validation:scheduleImport.fieldPrefix', {
      index: i + 1,
    });

    if (entry === null || typeof entry !== 'object') {
      errors.push(
        i18n.t('validation:scheduleImport.entryMustBeObject', { prefix })
      );
      continue;
    }

    const fieldEntry = entry as Record<string, unknown>;

    if (!('field' in fieldEntry)) {
      errors.push(i18n.t('validation:scheduleImport.missingField', { prefix }));
    }

    if (!('games' in fieldEntry)) {
      errors.push(i18n.t('validation:scheduleImport.missingGames', { prefix }));
      continue;
    }

    if (!Array.isArray(fieldEntry.games)) {
      errors.push(
        i18n.t('validation:scheduleImport.gamesMustBeArray', { prefix })
      );
      continue;
    }

    for (let j = 0; j < fieldEntry.games.length; j++) {
      const game = fieldEntry.games[j];
      const gamePrefix = i18n.t('validation:scheduleImport.gamePrefix', {
        field: prefix,
        index: j + 1,
      });

      if (game === null || typeof game !== 'object') {
        errors.push(
          i18n.t('validation:scheduleImport.gameMustBeObject', { game: gamePrefix })
        );
        continue;
      }

      const gameObj = game as Record<string, unknown>;
      const required = ['stage', 'standing', 'home', 'away'];

      for (const prop of required) {
        if (!(prop in gameObj)) {
          errors.push(
            i18n.t('validation:scheduleImport.missingProperty', {
              game: gamePrefix,
              prop,
            })
          );
        } else if (typeof gameObj[prop] !== 'string') {
          errors.push(
            i18n.t('validation:scheduleImport.mustBeString', {
              game: gamePrefix,
              prop,
            })
          );
        }
      }
    }
  }

  return errors;
}
