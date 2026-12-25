/** Types describing how a tournament template feeds teams into its games. */

/** The winner/loser of the game with this standing. */
export interface GameOutcomeSource {
  type: 'winner' | 'loser';
  sourceStanding: string;
}

/**
 * A rank of a group stage; `sourceIndex` is 0-based. Templates name the stage by
 * its order and, for split stages, its group; the generator adds the stage ID.
 */
export interface StageRankSource {
  type: 'rank';
  sourceIndex: number;
  sourceStageId?: string;
  sourceStageIndex?: number;
  sourceGroupIndex?: number;
}

/** Where a generated game slot gets its team from; winner/loser also by source-game index. */
export type ProgressionSource =
  | GameOutcomeSource
  | StageRankSource
  | { type: 'winner' | 'loser'; sourceIndex: number };

/** Sources of a stage's games, keyed by the target game's standing (e.g. 'SF1'). */
export type ProgressionMapping = Record<string, {
  home: ProgressionSource;
  away: ProgressionSource;
  official?: GameOutcomeSource | StageRankSource;
}>;
