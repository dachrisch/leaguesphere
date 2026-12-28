/**
 * Ordered validation rule registry.
 *
 * The order here *is* the message order the UI shows, so it must stay exactly
 * as the pre-N4 ``validateFlowchart`` built its arrays: all error rules first
 * (in this order), then all warning rules.
 */

import type { FlowValidationResult } from '../../types/flowchart';
import type { ErrorRule, ValidationContext, WarningRule } from './types';

import { checkMandatoryMetadata } from './metadata';
import { checkIncompleteInputs } from './gameInputs';
import { checkCircularDependencies } from './dependencies';
import { checkOfficialBusy, checkOfficialPlaying } from './officials';
import { checkStagesOutsideFields } from './hierarchy';
import { checkGamesOutsideContainers } from './hierarchy';
import { checkTeamsOutsideContainers } from './hierarchy';
import { checkTimeOverlaps } from './time';
import { checkTeamCapacity } from './capacity';
import { checkProgressionIntegrity } from './progression';
import { checkProgressionReferences } from './progression';
import { checkCyclicStageReferences } from './dependencies';
import { checkSelfPlay } from './gameInputs';

import { checkMetadataWarnings } from './metadata';
import { checkDuplicateStandings } from './standings';
import { checkOrphanedTeams } from './teams';
import { checkUnassignedFields } from './fields';
import { checkSchedulePastMidnight, checkStageSequence } from './stages';
import { checkUnevenGames } from './games';
import { checkNoTeams } from './teams';
import { checkNoGames } from './games';
import { checkTeamsWithoutGames } from './teams';
import { checkUnusedFields } from './fields';

export const ERROR_RULES: readonly ErrorRule[] = [
  {
    id: 'mandatory_metadata',
    run: (context: ValidationContext) => checkMandatoryMetadata(context.metadata),
  },
  {
    id: 'incomplete_game_inputs',
    run: (context: ValidationContext) =>
      checkIncompleteInputs(
        context.nodes,
        context.edges,
        context.swissCompletedRounds
      ),
  },
  {
    id: 'circular_dependencies',
    run: (context: ValidationContext) =>
      checkCircularDependencies(context.nodes, context.edges),
  },
  {
    id: 'official_playing',
    run: (context: ValidationContext) =>
      checkOfficialPlaying(context.nodes, context.edges, context.globalTeams),
  },
  {
    id: 'stages_outside_fields',
    run: (context: ValidationContext) => checkStagesOutsideFields(context.nodes),
  },
  {
    id: 'games_outside_containers',
    run: (context: ValidationContext) =>
      checkGamesOutsideContainers(context.nodes),
  },
  {
    id: 'teams_outside_containers',
    run: (context: ValidationContext) =>
      checkTeamsOutsideContainers(context.nodes),
  },
  {
    id: 'time_overlaps',
    run: (context: ValidationContext) => checkTimeOverlaps(context.nodes),
  },
  {
    id: 'team_capacity',
    run: (context: ValidationContext) =>
      checkTeamCapacity(context.nodes, context.globalTeams),
  },
  {
    id: 'progression_integrity',
    run: (context: ValidationContext) =>
      checkProgressionIntegrity(context.nodes, context.edges),
  },
  {
    id: 'progression_references',
    run: (context: ValidationContext) =>
      checkProgressionReferences(context.nodes, context.edges),
  },
  {
    id: 'cyclic_stage_references',
    run: (context: ValidationContext) =>
      checkCyclicStageReferences(context.nodes, context.edges),
  },
  {
    id: 'self_play',
    run: (context: ValidationContext) =>
      checkSelfPlay(context.nodes, context.edges),
  },
];

export const WARNING_RULES: readonly WarningRule[] = [
  {
    id: 'metadata_warnings',
    run: (context: ValidationContext) => checkMetadataWarnings(context.metadata),
  },
  {
    id: 'duplicate_standings',
    run: (context: ValidationContext) => checkDuplicateStandings(context.nodes),
  },
  {
    id: 'orphaned_teams',
    run: (context: ValidationContext) =>
      checkOrphanedTeams(context.nodes, context.edges),
  },
  {
    id: 'unassigned_fields',
    run: (context: ValidationContext) => checkUnassignedFields(context.nodes),
  },
  {
    id: 'stage_sequence',
    run: (context: ValidationContext) => checkStageSequence(context.nodes),
  },
  {
    id: 'schedule_past_midnight',
    run: (context: ValidationContext) => checkSchedulePastMidnight(context.nodes),
  },
  {
    id: 'uneven_games',
    run: (context: ValidationContext) =>
      checkUnevenGames(
        context.nodes,
        context.globalTeams,
        context.globalTeamGroups
      ),
  },
  {
    id: 'no_teams',
    run: (context: ValidationContext) => checkNoTeams(context.globalTeams),
  },
  {
    id: 'no_games',
    run: (context: ValidationContext) => checkNoGames(context.nodes),
  },
  {
    id: 'teams_without_games',
    run: (context: ValidationContext) =>
      checkTeamsWithoutGames(context.nodes, context.globalTeams),
  },
  {
    id: 'unused_fields',
    run: (context: ValidationContext) => checkUnusedFields(context.nodes),
  },
  {
    id: 'official_busy',
    run: (context: ValidationContext) =>
      checkOfficialBusy(context.nodes, context.globalTeams),
  },
];

export function runValidation(context: ValidationContext): FlowValidationResult {
  const errors = ERROR_RULES.flatMap((rule) => rule.run(context));
  const warnings = WARNING_RULES.flatMap((rule) => rule.run(context));

  return {
    isValid: errors.length === 0,
    errors,
    warnings,
  };
}
