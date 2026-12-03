/**
 * Shared shapes for the flowchart validation rules.
 *
 * A ``ValidationRule`` is an id plus a pure ``run(ctx)``; the registry
 * (``registry.ts``) runs them in order, so the displayed message order is a
 * property of the registry, not of the hook.
 */

import type {
  FlowNode,
  FlowEdge,
  FlowValidationError,
  FlowValidationWarning,
  GlobalTeam,
  GlobalTeamGroup,
  GamedayMetadata,
} from '../../types/flowchart';

export interface ValidationContext {
  nodes: FlowNode[];
  edges: FlowEdge[];
  globalTeams: GlobalTeam[];
  globalTeamGroups: GlobalTeamGroup[];
  metadata?: GamedayMetadata;
  swissCompletedRounds?: number;
}

export interface ValidationRule<TResult> {
  readonly id: string;
  run(context: ValidationContext): TResult[];
}

export type ErrorRule = ValidationRule<FlowValidationError>;
export type WarningRule = ValidationRule<FlowValidationWarning>;
