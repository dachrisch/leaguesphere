/**
 * Tournament Generator
 *
 * Core logic to generate complete tournament structures from templates.
 * Creates fields, stages, and games based on predefined tournament formats.
 */

import { v4 as uuidv4 } from 'uuid';
import { TournamentTemplate, TournamentGenerationConfig } from '../types/tournament';
import {
  FieldNode,
  StageNode,
  GameNode,
  FlowEdge,
  GlobalTeam,
  RoundRobinConfig,
  PlacementConfig,
  createGameToGameEdge,
  createStageToGameEdge,
} from '../types/flowchart';
import type { ProgressionMapping, ProgressionSource } from '../types/progressionMapping';
import { createFieldNode, createStageNode } from '../types/flowchart';
import { generateRoundRobinGames, generatePlacementGames } from './gameGenerators';
import { calculateGameTimes } from './timeCalculation';
import { createPlacementEdges } from './bracketEdgeGenerator';

/**
 * Complete tournament structure
 */
export interface TournamentStructure {
  fields: FieldNode[];
  stages: StageNode[];
  games: GameNode[];
  edges: FlowEdge[];
}

/**
 * Generate complete tournament structure from template and config
 *
 * @param teams - Global team pool
 * @param config - Tournament generation configuration
 * @returns Complete tournament structure with fields, stages, games, and edges
 * @throws Error if team count doesn't match template requirements
 */
export function generateTournament(
  teams: GlobalTeam[],
  config: TournamentGenerationConfig
): TournamentStructure {
  const { template, fieldCount, startTime, gameDuration, breakDuration } = config;

  // Validate team count
  if (teams.length < template.teamCount.min || teams.length > template.teamCount.max) {
    throw new Error(
      `Template requires ${template.teamCount.min}-${template.teamCount.max} teams, but ${teams.length} teams provided`
    );
  }

  // 1. Create fields
  const fields = createFields(fieldCount);

  // 2. Create stages and assign to fields
  const finalGameDuration = gameDuration ?? template.timing.defaultGameDuration;
  const finalBreakDuration = breakDuration ?? template.timing.defaultBreakBetweenGames;
  
  const created = createStages(template, fields, startTime, finalGameDuration, finalBreakDuration, teams);
  let stages = created.stages;
  stages = stages.map(stage => resolveStageMapping(stage, stages));

  // 3. Generate games for each stage
  let games = generateGamesForStages(stages);

  // Spread stages run one dependency round at a time across the fields.
  if (created.spreadStageIds.size > 0 && fields.length > 1) {
    const spread = spreadStageGames(stages, games, fields, created.spreadStageIds);
    stages = spread.stages;
    games = spread.games;
  }

  // 4. Calculate game start times based on template timing configuration
  games = calculateGameTimes(
    fields,
    stages,
    games,
    finalGameDuration,
    finalBreakDuration
  );

  // Update stage start times to match their first game
  stages = stages.map(stage => {
    const stageGames = games.filter(g => g.parentId === stage.id);
    if (stageGames.length > 0 && stageGames[0].data.startTime) {
      return {
        ...stage,
        data: {
          ...stage.data,
          startTime: stageGames[0].data.startTime
        }
      };
    }
    return stage;
  });

  // 5. Create progression edges (winner/loser/rank flows)
  const edges: FlowEdge[] = [];
  
  stages.forEach(stage => {
    const stageData = stage.data;
    if (stageData.progressionMode === 'placement' || stageData.progressionMapping) {
      // Find source games (from all previously generated games)
      const targetGames = games.filter(g => g.parentId === stage.id);

      const edgeSpecs = createPlacementEdges(
        targetGames,
        games, 
        stageData.progressionConfig,
        stageData.progressionMapping
      );

      edgeSpecs.forEach(spec => {
        const edgeId = `edge-${uuidv4()}`;
        if (spec.outputType === 'rank') {
          edges.push(createStageToGameEdge(
            edgeId,
            spec.sourceStageId,
            spec.sourceRank,
            spec.targetGameId,
            spec.targetSlot
          ));
        } else {
          edges.push(createGameToGameEdge(
            edgeId,
            spec.sourceGameId,
            spec.outputType,
            spec.targetGameId,
            spec.targetSlot
          ));
        }
      });
    }
  });

  return { fields, stages, games, edges };
}

/** Point a template's rank sources at the generated source stages. */
function resolveRankSource<T extends ProgressionSource>(source: T, stages: StageNode[]): T {
  if (source.type !== 'rank' || source.sourceStageId) return source;
  const sourceStage = stages.filter(s => s.data.order === source.sourceStageIndex)[source.sourceGroupIndex ?? 0];
  return { ...source, sourceStageId: sourceStage?.id };
}

/** Copy a stage with its progression mapping resolved; the shared template stays untouched. */
function resolveStageMapping(stage: StageNode, stages: StageNode[]): StageNode {
  if (!stage.data.progressionMapping) return stage;
  const progressionMapping: ProgressionMapping = {};
  Object.entries(stage.data.progressionMapping).forEach(([standing, { home, away, official }]) => {
    progressionMapping[standing] = {
      home: resolveRankSource(home, stages),
      away: resolveRankSource(away, stages),
      ...(official && { official: resolveRankSource(official, stages) }),
    };
  });
  return { ...stage, data: { ...stage.data, progressionMapping } };
}

/**
 * Create field nodes
 *
 * @param count - Number of fields to create
 * @returns Array of field nodes
 */
function createFields(count: number): FieldNode[] {
  const fieldColors = [
    '#d1ecf1', // Light Blue (default)
    '#fff3cd', // Light Yellow
    '#d4edda', // Light Green
    '#f8d7da', // Light Red/Pink
    '#e2e3e5', // Light Gray
    '#d1d3e2', // Light Purple
  ];

  const fields: FieldNode[] = [];
  for (let i = 0; i < count; i++) {
    const fieldId = `field-${uuidv4()}`;
    const field = createFieldNode(
      fieldId,
      {
        name: `Feld ${i + 1}`,
        order: i,
        color: fieldColors[i % fieldColors.length],
      },
      { x: 50 + i * 400, y: 50 }
    );
    fields.push(field);
  }
  return fields;
}

/**
 * Create stage nodes from template and assign to fields
 *
 * @param template - Tournament template
 * @param fields - Available fields
 * @param startTime - Start time for first game
 * @param gameDuration - Default game duration
 * @returns Array of stage nodes
 */
function createStages(
  template: TournamentTemplate,
  fields: FieldNode[],
  startTime: string,
  gameDuration: number,
  breakDuration: number,
  teams: GlobalTeam[]
): { stages: StageNode[]; spreadStageIds: Set<string> } {
  const stages: StageNode[] = [];
  const spreadStageIds = new Set<string>();
  let stageOrderCounter = 0;

  for (const stageTemplate of template.stages) {
    if (stageTemplate.fieldAssignment === 'all') {
      // Create one stage per field (parallel execution)
      for (let i = 0; i < fields.length; i++) {
        const stageId = `stage-${uuidv4()}`;
        const stage = createStageNode(stageId, fields[i].id, {
          name: `${stageTemplate.name}${fields.length > 1 ? ` (Feld ${i + 1})` : ''}`,
          category: stageTemplate.category,
          stageType: stageTemplate.stageType,
          order: stageOrderCounter,
          progressionMode: stageTemplate.progressionMode,
          progressionConfig: stageTemplate.config,
          startTime: startTime,
          defaultGameDuration: gameDuration,
          defaultBreakBetweenGames: breakDuration,
          progressionMapping: stageTemplate.progressionMapping,
        });
        stages.push(stage);
      }
      stageOrderCounter++;
    } else if (stageTemplate.fieldAssignment === 'split') {
      // Split teams into multiple groups (Group A, Group B, etc.)
      // Distribute groups across available fields
      
      let groupCount = stageTemplate.splitCount;
      
      // Calculate groupCount if not explicitly provided
      if (groupCount === undefined && stageTemplate.progressionMode === 'round_robin') {
        const actualTeamCount = teams.length;
        const teamsPerGroup = (stageTemplate.config as RoundRobinConfig).teamCount;
        if (teamsPerGroup > 0) {
          groupCount = Math.floor(actualTeamCount / teamsPerGroup);
        }
      }
      
      // Fallback to field count if calculation failed or not RR
      const finalGroupCount = groupCount || fields.length;

      for (let i = 0; i < finalGroupCount; i++) {
        const stageId = `stage-${uuidv4()}`;
        const groupLabel = String.fromCharCode(65 + i); // A, B, C...
        const fieldIndex = i % fields.length;
        
        const stage = createStageNode(stageId, fields[fieldIndex].id, {
          name: `${stageTemplate.name} ${groupLabel}`,
          category: stageTemplate.category,
          stageType: stageTemplate.stageType,
          order: stageOrderCounter,
          progressionMode: stageTemplate.progressionMode,
          progressionConfig: stageTemplate.config,
          startTime: startTime,
          defaultGameDuration: gameDuration,
          defaultBreakBetweenGames: breakDuration,
          progressionMapping: stageTemplate.progressionMapping,
        });
        stages.push(stage);
      }
      stageOrderCounter++;
    } else {
      // The remaining field assignment is 'spread' or a numeric field index.
      // A spread stage starts on the first field and is split per field, by
      // dependency round, after its games have been generated.
      const fieldIndex =
        typeof stageTemplate.fieldAssignment === 'number'
          ? stageTemplate.fieldAssignment % fields.length
          : 0;
      const stageId = `stage-${uuidv4()}`;
      const stage = createStageNode(stageId, fields[fieldIndex].id, {
        name: stageTemplate.name,
        category: stageTemplate.category,
        stageType: stageTemplate.stageType,
        order: stageOrderCounter,
        progressionMode: stageTemplate.progressionMode,
        progressionConfig: stageTemplate.config,
        startTime: startTime,
        defaultGameDuration: gameDuration,
        defaultBreakBetweenGames: breakDuration,
        progressionMapping: stageTemplate.progressionMapping,
      });
      stages.push(stage);
      if (stageTemplate.fieldAssignment === 'spread') {
        spreadStageIds.add(stageId);
      }
      stageOrderCounter++;
    }
  }

  return { stages, spreadStageIds };
}

/** Progression round of each standing in a spread stage (sources in this stage add a round). */
export function spreadRoundByStanding(
  mapping: ProgressionMapping | undefined,
  standings: string[]
): Map<string, number> {
  const levels = new Map<string, number>(standings.map((standing) => [standing, 0]));
  const present = new Set(standings);
  if (mapping === undefined) {
    return levels;
  }
  // The template mapping is a DAG; a bounded relaxation tolerates any order of keys.
  for (let pass = 0; pass < standings.length; pass++) {
    let changed = false;
    for (const [standing, sources] of Object.entries(mapping)) {
      if (!present.has(standing)) continue;
      let level = 0;
      for (const source of [sources.home, sources.away, sources.official]) {
        if (
          source !== undefined &&
          source.type !== 'rank' &&
          'sourceStanding' in source &&
          present.has(source.sourceStanding)
        ) {
          level = Math.max(level, levels.get(source.sourceStanding)! + 1);
        }
      }
      if (level !== levels.get(standing)) {
        levels.set(standing, level);
        changed = true;
      }
    }
    if (!changed) break;
  }
  return levels;
}

/**
 * Split each spread stage into one stage per field, round by round.
 *
 * Games of one dependency round are distributed round-robin over the fields;
 * the scheduler runs fields in parallel, so a round waits for the previous
 * round's games on the same field. Fields that receive no games get no empty
 * stage.
 */
function spreadStageGames(
  stages: StageNode[],
  games: GameNode[],
  fields: FieldNode[],
  spreadStageIds: Set<string>
): { stages: StageNode[]; games: GameNode[] } {
  const keptStages: StageNode[] = [];
  const splitStages: StageNode[] = [];

  for (const stage of stages) {
    if (!spreadStageIds.has(stage.id)) {
      keptStages.push(stage);
      continue;
    }
    const stageGames = games.filter((game) => game.parentId === stage.id);
    if (stageGames.length === 0) {
      keptStages.push(stage);
      continue;
    }
    const rounds = spreadRoundByStanding(
      stage.data.progressionMapping,
      stageGames.map((game) => game.data.standing)
    );
    const copies = fields.map((field) => ({
      ...stage,
      id: `stage-${uuidv4()}`,
      parentId: field.id,
    }));
    const used = new Set<StageNode>();
    const byRound = new Map<number, GameNode[]>();
    for (const game of stageGames) {
      const round = rounds.get(game.data.standing) as number;
      const list = byRound.get(round);
      if (list === undefined) {
        byRound.set(round, [game]);
      } else {
        list.push(game);
      }
    }
    for (const round of [...byRound.keys()].sort((a, b) => a - b)) {
      const roundGames = byRound.get(round) as GameNode[];
      roundGames.forEach((game, index) => {
        const copy = copies[index % copies.length];
        used.add(copy);
        game.parentId = copy.id;
        game.data.fieldId = copy.parentId as string;
      });
    }
    splitStages.push(...copies.filter((copy) => used.has(copy)));
  }

  return { stages: [...keptStages, ...splitStages], games };
}

/**
 * Generate games for all stages based on their progression modes
 *
 * @param stages - Stage nodes
 * @returns Array of game nodes
 */
function generateGamesForStages(
  stages: StageNode[]
): GameNode[] {
  const allGames: GameNode[] = [];

  for (const stage of stages) {
    const stageData = stage.data;
    let games: GameNode[] = [];

    if (stageData.progressionMode === 'round_robin') {
      // Extract group letter from stage name if present (e.g. "Group Stage A" -> "A")
      // to prefix games (e.g. "A Game 1") and avoid duplicate standing names
      let namePrefix: string | undefined;
      const groupMatch = stageData.name.match(/\s([A-Z])$/);
      if (groupMatch) {
        namePrefix = groupMatch[1];
      }

      games = generateRoundRobinGames(
        stage.id,
        stageData.progressionConfig as RoundRobinConfig,
        stageData.defaultGameDuration,
        stageData.defaultBreakBetweenGames,
        namePrefix,
        stage.parentId // Pass fieldId
      );
    } else if (stageData.progressionMode === 'placement') {
      let namePrefix: string | undefined;
      // Extract prefix from stage name (e.g. "3rd/5th Place" -> "3rd/5th")
      const prefixMatch = stageData.name.match(/^(.*?)\sPlace$/);
      if (prefixMatch) {
        namePrefix = prefixMatch[1];
      }

      games = generatePlacementGames(
        stage.id,
        stageData.progressionConfig as PlacementConfig,
        stageData.defaultGameDuration,
        stageData.defaultBreakBetweenGames,
        namePrefix,
        stage.parentId // Pass fieldId
      );
    }
    // 'manual' mode generates no games automatically

    allGames.push(...games);
  }

  return allGames;
}

