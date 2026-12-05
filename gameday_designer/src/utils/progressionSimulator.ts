/**
 * Progression Simulator (Expert Mode)
 *
 * Simulates how the current bracket/schedule graph would resolve if played to
 * completion, tracing `winner` / `loser` / `rank` / `groupRank` TeamReferences
 * end-to-end — unlike `bracketResolution.ts`'s live `resolvedHomeTeam`/
 * `resolvedAwayTeam` preview, which only resolves references whose source game
 * has ALREADY completed, only understands `winner`/`loser`, and uses a
 * hardcoded 3-pass loop.
 *
 * Resolution is a topological fixpoint over two kinds of "units":
 *  - a game is resolved once both its home and away slots are resolved
 *    (from which its winner/loser can immediately be derived — from a real
 *    result if the game is completed, or a documented deterministic
 *    projection ("home wins") otherwise);
 *  - a stage is resolved once every game it directly contains is resolved,
 *    at which point its rank/groupRank standings can be computed.
 * Each pass resolves at least one previously-unresolved unit or the loop
 * stops, so it always terminates in at most `games + stages` passes — no
 * fixed pass cap, and no guessing at how deep a bracket might go.
 *
 * Every resolved slot carries a `basis`: `'actual'` when it reflects a result
 * that has already happened, `'projected'` when it's a hypothetical
 * "if this game were won by the home team" projection used purely so deeper
 * slots can still be traced.
 *
 * This module also produces expert-only, non-blocking correctness findings
 * (dangling references, unreachable placeholders, unresolved cycles,
 * undecided ties) — see `src/types/progression.ts` for why these are
 * deliberately NOT part of `FlowValidationResult`.
 *
 * IMPORTANT: the output of this module must never be written back onto
 * `node.data` (the way `resolvedHomeTeam`/`resolvedAwayTeam` are) — it must
 * stay in separate, client-only state so it can never round-trip through
 * `exportState()`/`saveData` into the shared, persisted `FlowState`. See
 * `useProgressionInspection.ts`.
 */

import type { FlowNode, FlowEdge, GameNode, StageNode, GlobalTeam, GameToGameEdge } from '../types/flowchart';
import { isGameNode, isStageNode, isGameToGameEdge } from '../types/flowchart';
import type { TeamReference } from '../types/designer';
import { getTeamReferenceDisplayName } from './teamReference';
import type {
  ProgressionSimulationResult,
  GameProgressionCellResult,
  ResolvedSlot,
  ResolutionBasis,
  ProgressionFinding,
} from '../types/progression';
import { createEmptyProgressionSimulationResult } from '../types/progression';

type Slot = 'home' | 'away' | 'official';

/**
 * How a single home/away/official slot depends on the rest of the graph,
 * classified once upfront (before any resolution happens) — this is where
 * dangling references and unsupported legacy reference types are identified.
 */
type SlotDependency =
  | { kind: 'none' }
  | { kind: 'static'; teamId: string }
  | { kind: 'literal'; name: string }
  | { kind: 'gameRef'; gameId: string; outputType: 'winner' | 'loser' }
  | { kind: 'stageRef'; stageId: string; place: number; groupName?: string }
  | { kind: 'unsupported'; refLabel: string }
  | { kind: 'dangling'; refLabel: string };

interface Stat {
  winPoints: number;
  pf: number;
  pa: number;
}

/** A team's label paired with the stat line that earned it its rank. */
type RankedEntry = [label: string, stat: Stat];

/** True when two stat lines are indistinguishable by the tiebreak order below. */
const sameStanding = (a: Stat, b: Stat): boolean => a.winPoints === b.winPoints && a.pf - a.pa === b.pf - b.pa && a.pf === b.pf;

/** The `home`/`away`/`official` slots, in the order they're always processed. */
const SLOTS = ['home', 'away', 'official'] as const;

/** The indexes built once from the node list and shared by every phase below. */
interface ProgressionIndexes {
  teamLabelById: Map<string, string>;
  gameById: Map<string, GameNode>;
  stageById: Map<string, StageNode>;
  stageByName: Map<string, StageNode>;
  standingToGames: Map<string, GameNode[]>;
  stageGames: Map<string, GameNode[]>;
}

/**
 * Simulates the full bracket/schedule graph and returns, for every game, its
 * simulated home/away/official teams plus every expert-only correctness
 * finding. Pure function — safe to call from a `useMemo`.
 *
 * The body is deliberately split into small, named phases (index building,
 * slot classification, dependency graphing, the fixpoint, cycle detection,
 * cell finalization, unreachable-placeholder detection and finding
 * attachment) so each stays well under the module's complexity budget while
 * the overall behavior is unchanged.
 */
export function simulateProgression(
  nodes: FlowNode[],
  edges: FlowEdge[],
  globalTeams: GlobalTeam[]
): ProgressionSimulationResult {
  const gameNodes = nodes.filter(isGameNode);
  const stageNodes = nodes.filter(isStageNode);
  if (gameNodes.length === 0) {
    return createEmptyProgressionSimulationResult();
  }

  /**
   * Builds every lookup map the simulation needs from the raw node list.
   *
   * Standings can legitimately be duplicated (flagged elsewhere by the main
   * validator's `duplicate_standing` warning) — when a winner/loser ref has no
   * corresponding edge, `standingToGames` lets the classifier fall back to the
   * first game with a matching standing.
   */
  const buildIndexes = (): ProgressionIndexes => {
    const teamLabelById = new Map(globalTeams.map((t) => [t.id, t.label] as const));
    const gameById = new Map(gameNodes.map((g) => [g.id, g] as const));
    const stageById = new Map(stageNodes.map((s) => [s.id, s] as const));
    const stageByName = new Map(stageNodes.map((s) => [s.data.name, s] as const));

    const standingToGames = new Map<string, GameNode[]>();
    for (const g of gameNodes) {
      if (!g.data.standing) continue;
      const list = standingToGames.get(g.data.standing) ?? [];
      list.push(g);
      standingToGames.set(g.data.standing, list);
    }

    const stageGames = new Map<string, GameNode[]>();
    for (const s of stageNodes) stageGames.set(s.id, []);
    for (const g of gameNodes) {
      if (!g.parentId) continue;
      const list = stageGames.get(g.parentId);
      if (list) list.push(g);
    }

    return { teamLabelById, gameById, stageById, stageByName, standingToGames, stageGames };
  };

  const { teamLabelById, gameById, stageById, stageByName, standingToGames, stageGames } = buildIndexes();

  // Shared, mutable simulation state. The phase helpers below read and write
  // these closures; `nextId` hands out the stable, sequential finding ids the
  // characterization tests pin.
  const findings: ProgressionFinding[] = [];
  const slotDeps = new Map<string, SlotDependency>();
  const gameDependsOnGames = new Map<string, Set<string>>();
  const gameDependsOnStages = new Map<string, Set<string>>();
  const referencedGameIds = new Set<string>();
  const referencedStageIds = new Set<string>();
  const resolvedGameIds = new Set<string>();
  const resolvedStageIds = new Set<string>();
  const gameOutcome = new Map<string, { winner: ResolvedSlot | null; loser: ResolvedSlot | null; tie: boolean }>();
  const stageStandings = new Map<string, RankedEntry[]>();
  const stageGroupStandings = new Map<string, Map<string, RankedEntry[]>>();
  const stageBasis = new Map<string, ResolutionBasis>();
  const cells = new Map<string, GameProgressionCellResult>();
  let seq = 0;
  const nextId = (prefix: string) => `${prefix}_${seq++}`;

  const resolveStageForRef = (ref: { stageId: string; stageName: string }): StageNode | undefined =>
    stageById.get(ref.stageId) ?? stageByName.get(ref.stageName);

  /**
   * Finds the maintained `GameToGameEdge` wired into `slot` of `game`, if any.
   * Only `home`/`away` slots can carry a game-to-game edge.
   */
  const findWiredEdge = (game: GameNode, slot: Slot): GameToGameEdge | undefined => {
    const bySlot = slot === 'home' || slot === 'away' ? slot : null;
    if (!bySlot) return undefined;
    const raw = edges.find((e) => e.target === game.id && e.targetHandle === bySlot);
    return raw && isGameToGameEdge(raw) ? raw : undefined;
  };

  /**
   * Classifies a `winner`/`loser` reference. Prefers the maintained
   * `GameToGameEdge` (unambiguous, immune to duplicate-standing names),
   * falling back to matching by `standing` when no edge exists (e.g. imported
   * or template-converted graphs) — and only reports `dangling` when neither
   * resolves anything.
   *
   * When a maintained edge exists, its handle (what the user actually wired
   * via winner/loser output) is authoritative — `ref.type` can go stale
   * (e.g. edited outside the live UI) without the edge being updated to
   * match, and silently trusting `ref.type` in that case would resolve the
   * WRONG team. Flag the mismatch as a finding too, since it usually means
   * the reference needs to be re-synced.
   */
  const classifyGameRef = (
    game: GameNode,
    slot: Slot,
    ref: Extract<TeamReference, { type: 'winner' | 'loser' }>
  ): SlotDependency => {
    const edge = findWiredEdge(game, slot);
    const viaEdgeGame = edge ? gameById.get(edge.source) : undefined;
    const sourceGame = viaEdgeGame ?? standingToGames.get(ref.matchName)?.[0] ?? null;
    if (!sourceGame) {
      return { kind: 'dangling', refLabel: getTeamReferenceDisplayName(ref) };
    }
    const edgeOutputType = viaEdgeGame && edge ? edge.sourceHandle : null;
    const outputType = edgeOutputType ?? ref.type;
    if (edgeOutputType && edgeOutputType !== ref.type) {
      findings.push({
        id: nextId('progression_mismatch'),
        type: 'reference_mismatch',
        message: `"${game.data.standing || game.id}" references the "${ref.type}" of "${sourceGame.data.standing}" for ${slot}, but it's actually wired to that game's "${edgeOutputType}" — the "${edgeOutputType}" is what will actually be used.`,
        messageKey: 'reference_mismatch',
        messageParams: { game: game.data.standing || game.id, refType: ref.type, actualType: edgeOutputType, slot },
        affectedNodes: [game.id],
      });
    }
    return { kind: 'gameRef', gameId: sourceGame.id, outputType };
  };

  /**
   * Classifies one slot's TeamReference into what it depends on.
   * Delegates the winner/loser case to `classifyGameRef`; flags legacy
   * reference shapes (only transient during import) as unsupported.
   */
  const classify = (game: GameNode, slot: Slot, ref: TeamReference | null, teamId: string | null): SlotDependency => {
    if (!ref) {
      return teamId ? { kind: 'static', teamId } : { kind: 'none' };
    }
    switch (ref.type) {
      case 'static':
        return { kind: 'literal', name: ref.name };
      case 'winner':
      case 'loser':
        return classifyGameRef(game, slot, ref);
      case 'rank': {
        const stage = resolveStageForRef(ref);
        if (!stage) return { kind: 'dangling', refLabel: getTeamReferenceDisplayName(ref) };
        return { kind: 'stageRef', stageId: stage.id, place: ref.place };
      }
      case 'groupRank': {
        const stage = resolveStageForRef(ref);
        if (!stage) return { kind: 'dangling', refLabel: getTeamReferenceDisplayName(ref) };
        return { kind: 'stageRef', stageId: stage.id, place: ref.place, groupName: ref.groupName };
      }
      case 'groupTeam':
      case 'standing':
        // Legacy reference shapes that only exist transiently during
        // template/JSON import in this v2 graph — never actually wired to a
        // live producer, so treat as unsupported/dangling rather than crash.
        return { kind: 'unsupported', refLabel: getTeamReferenceDisplayName(ref) };
    }
  };

  const refFor = (game: GameNode, slot: Slot): TeamReference | null =>
    slot === 'home' ? game.data.homeTeamDynamic : slot === 'away' ? game.data.awayTeamDynamic : game.data.official;
  const teamIdFor = (game: GameNode, slot: Slot): string | null =>
    slot === 'home' ? game.data.homeTeamId : slot === 'away' ? game.data.awayTeamId : null;

  /** Classifies every slot of every game once, recording dangling findings. */
  const buildSlotDependencies = () => {
    for (const g of gameNodes) {
      for (const slot of SLOTS) {
        const dep = classify(g, slot, refFor(g, slot), teamIdFor(g, slot));
        slotDeps.set(`${g.id}:${slot}`, dep);
        if (dep.kind === 'dangling' || dep.kind === 'unsupported') {
          findings.push({
            id: nextId('progression_dangling'),
            type: 'dangling_reference',
            message: `"${g.data.standing || g.id}" references "${dep.refLabel}" for ${slot}, but nothing in the schedule produces it.`,
            messageKey: 'dangling_reference',
            messageParams: { game: g.data.standing || g.id, target: dep.refLabel, slot },
            affectedNodes: [g.id],
          });
        }
      }
    }
  };

  /**
   * Builds the game->game / game->stage dependency edges for the fixpoint
   * (home/away only — official never gates anything downstream), plus the
   * "who references this producer" indexes used for cycle detection and the
   * unreachable-placeholder check.
   */
  const buildDependencyGraph = () => {
    for (const g of gameNodes) {
      for (const slot of SLOTS) {
        const dep = slotDeps.get(`${g.id}:${slot}`)!;
        if (dep.kind === 'gameRef') {
          referencedGameIds.add(dep.gameId);
          if (slot !== 'official') {
            const set = gameDependsOnGames.get(g.id) ?? new Set<string>();
            set.add(dep.gameId);
            gameDependsOnGames.set(g.id, set);
          }
        } else if (dep.kind === 'stageRef') {
          referencedStageIds.add(dep.stageId);
          if (slot !== 'official') {
            const set = gameDependsOnStages.get(g.id) ?? new Set<string>();
            set.add(dep.stageId);
            gameDependsOnStages.set(g.id, set);
          }
        }
      }
    }
  };

  /**
   * Resolves one `stageRef` slot against the already-computed stage (or
   * group) standings, flagging a genuine, complete tie for the requested
   * place as an `ambiguous_standing` finding.
   */
  const resolveStageRefSlot = (game: GameNode, dep: Extract<SlotDependency, { kind: 'stageRef' }>): ResolvedSlot => {
    const entries = dep.groupName
      ? stageGroupStandings.get(dep.stageId)?.get(dep.groupName)
      : stageStandings.get(dep.stageId);
    const entry = entries?.[dep.place - 1];
    const label = entry?.[0] ?? null;
    if (entries && entry) {
      // The comparator used to sort `entries` (see `rank()`) returns 0 —
      // "equal" — for two teams with identical win points, point diff,
      // AND points-for, so a stable sort always keeps every such team
      // contiguous; counting exact-stat matches anywhere therefore
      // correctly finds the whole tied block this place falls in, not
      // just its immediate neighbor. When more than one team shares it,
      // which one actually landed at this exact place was an arbitrary
      // (insertion-order) pick — surface that instead of resolving it silently.
      const tiedCount = entries.filter(([, stat]) => sameStanding(stat, entry[1])).length;
      if (tiedCount > 1) {
        findings.push({
          id: nextId('progression_ambiguous_standing'),
          type: 'ambiguous_standing',
          message: `"${game.data.standing || game.id}" references place ${dep.place}${dep.groupName ? ` of group "${dep.groupName}" in` : ' in'} stage standings, but ${tiedCount} teams are fully tied there (same win points, point difference, and points-for) — the team shown is an arbitrary pick.`,
          messageKey: 'ambiguous_standing',
          messageParams: { game: game.data.standing || game.id, place: dep.place, count: tiedCount },
          affectedNodes: [game.id],
        });
      }
    }
    return {
      teamLabel: label,
      basis: label ? stageBasis.get(dep.stageId) ?? null : null,
      sourceStageId: dep.stageId,
    };
  };

  const resolveSlot = (game: GameNode, slot: Slot): ResolvedSlot => {
    const dep = slotDeps.get(`${game.id}:${slot}`)!;
    switch (dep.kind) {
      case 'none':
      case 'dangling':
      case 'unsupported':
        return { teamLabel: null, basis: null };
      case 'static':
        return { teamLabel: teamLabelById.get(dep.teamId) ?? dep.teamId, basis: 'actual' };
      case 'literal':
        return { teamLabel: dep.name, basis: 'actual' };
      case 'gameRef': {
        const outcome = gameOutcome.get(dep.gameId);
        const picked = outcome ? (dep.outputType === 'winner' ? outcome.winner : outcome.loser) : null;
        return picked
          ? { ...picked, sourceGameId: dep.gameId }
          : { teamLabel: null, basis: null, sourceGameId: dep.gameId };
      }
      case 'stageRef':
        return resolveStageRefSlot(game, dep);
    }
  };

  const resolveGame = (game: GameNode) => {
    const home = resolveSlot(game, 'home');
    const away = resolveSlot(game, 'away');
    let winner: ResolvedSlot | null = null;
    let loser: ResolvedSlot | null = null;
    let tie = false;

    if (home.teamLabel && away.teamLabel) {
      const isCompleted = game.data.status === 'COMPLETED' || game.data.status === 'Beendet';
      const score = game.data.final_score;
      const bothActual = home.basis === 'actual' && away.basis === 'actual';
      if (isCompleted && score && bothActual && score.home !== score.away) {
        const homeWon = score.home > score.away;
        winner = { teamLabel: homeWon ? home.teamLabel : away.teamLabel, basis: 'actual' };
        loser = { teamLabel: homeWon ? away.teamLabel : home.teamLabel, basis: 'actual' };
      } else if (isCompleted && score && bothActual && score.home === score.away) {
        tie = true;
      } else {
        // Deterministic, documented projection so downstream slots can still
        // be traced through an unplayed game: the home team is projected to win.
        winner = { teamLabel: home.teamLabel, basis: 'projected' };
        loser = { teamLabel: away.teamLabel, basis: 'projected' };
      }
    }

    gameOutcome.set(game.id, { winner, loser, tie });
    // `official` is deliberately resolved in a separate final pass (see
    // below), not here: unlike home/away, it never gates the fixpoint, so a
    // game can (and often does) become resolvable before whatever its own
    // official reference points to has settled. Resolving it eagerly here —
    // a one-shot computation, since a game is only ever visited once — would
    // permanently freeze it as unresolved even when the reference is
    // perfectly valid and would resolve fine once the rest of the graph settles.
    cells.set(game.id, { gameId: game.id, home, away, official: { teamLabel: null, basis: null }, findings: [] });
    resolvedGameIds.add(game.id);
  };

  /**
   * Ranks teams by the tiebreak order documented on `computeStageStandings`
   * below, returning each team's label paired with its stat line (rather
   * than just the label) so callers can detect a genuine, complete tie —
   * see `sameStanding` and its use in `resolveStageRefSlot`.
   *
   * When two or more teams are fully tied (equal on every tiebreak
   * criterion), this order falls back to `Map` iteration order — i.e.
   * whichever team's game was processed first — which is arbitrary and not
   * itself meaningful; it is never surfaced to the user as if it were a
   * real tiebreak. `Array.prototype.sort` is stable (guaranteed since
   * ES2019), so this fallback is at least deterministic given the same
   * input, and — because the comparator is a valid total preorder — every
   * group of fully-tied teams ends up contiguous in the result, which is
   * what makes the simple "count exact-stat matches" tie check in
   * `resolveStageRefSlot` correct without needing to scan for adjacency.
   */
  const rank = (stats: Map<string, Stat>): RankedEntry[] =>
    Array.from(stats.entries()).sort(([, a], [, b]) => {
      if (b.winPoints !== a.winPoints) return b.winPoints - a.winPoints;
      const diffA = a.pf - a.pa;
      const diffB = b.pf - b.pa;
      if (diffB !== diffA) return diffB - diffA;
      return b.pf - a.pf;
    });

  const accumulate = (stats: Map<string, Stat>, label: string, forPts: number, againstPts: number) => {
    const s = stats.get(label) ?? { winPoints: 0, pf: 0, pa: 0 };
    s.winPoints += forPts > againstPts ? 2 : forPts === againstPts ? 1 : 0;
    s.pf += forPts;
    s.pa += againstPts;
    stats.set(label, s);
  };

  /**
   * Accumulates one game's (real or projected) score into the stage's
   * overall and per-group stat maps. Returns `null` when the game can't
   * contribute (still unresolved, or missing a home/away team), otherwise
   * `{ projected }` reporting whether a synthetic "home wins" score was used.
   */
  const accumulateGame = (
    g: GameNode,
    stats: Map<string, Stat>,
    groupStats: Map<string, Map<string, Stat>>
  ): { projected: boolean } | null => {
    const cell = cells.get(g.id);
    const outcome = gameOutcome.get(g.id);
    if (!cell || !outcome || !cell.home.teamLabel || !cell.away.teamLabel) return null;

    const isCompleted = g.data.status === 'COMPLETED' || g.data.status === 'Beendet';
    const score = g.data.final_score;
    const bothActual = cell.home.basis === 'actual' && cell.away.basis === 'actual';
    let homeTotal: number;
    let awayTotal: number;
    let projected = false;
    if (isCompleted && score && bothActual) {
      homeTotal = score.home;
      awayTotal = score.away;
    } else {
      projected = true;
      homeTotal = 1; // synthetic projected score: home "wins" by the same convention as game outcomes
      awayTotal = 0;
    }

    accumulate(stats, cell.home.teamLabel, homeTotal, awayTotal);
    accumulate(stats, cell.away.teamLabel, awayTotal, homeTotal);
    if (g.data.group) {
      const groupMap = groupStats.get(g.data.group) ?? new Map<string, Stat>();
      accumulate(groupMap, cell.home.teamLabel, homeTotal, awayTotal);
      accumulate(groupMap, cell.away.teamLabel, awayTotal, homeTotal);
      groupStats.set(g.data.group, groupMap);
    }
    return { projected };
  };

  /**
   * Ranks the teams of a stage once every game in it is resolved. Tiebreak
   * order (win points 2/1/0, then point diff, then points-for) is copied
   * verbatim from the backend's
   * `gameday_designer/service/canvas_progression_service.py::_compute_stage_standings`
   * — keep these in sync if that logic ever changes. A place that falls on a
   * genuine, complete tie (see `rank()`'s docstring) is flagged with an
   * `ambiguous_standing` finding wherever it's actually referenced, rather
   * than silently resolved.
   */
  const computeStageStandings = (stage: StageNode) => {
    const games = stageGames.get(stage.id) ?? [];
    const stats = new Map<string, Stat>();
    const groupStats = new Map<string, Map<string, Stat>>();
    let anyProjected = false;
    let anyContributed = false;

    for (const g of games) {
      const result = accumulateGame(g, stats, groupStats);
      if (!result) continue;
      anyContributed = true;
      anyProjected = anyProjected || result.projected;
    }

    stageStandings.set(stage.id, rank(stats));
    const groupRanked = new Map<string, RankedEntry[]>();
    for (const [groupName, groupMap] of groupStats) groupRanked.set(groupName, rank(groupMap));
    stageGroupStandings.set(stage.id, groupRanked);
    stageBasis.set(stage.id, anyProjected || !anyContributed ? 'projected' : 'actual');
  };

  const canResolveGame = (g: GameNode): boolean => {
    for (const id of gameDependsOnGames.get(g.id) ?? []) if (!resolvedGameIds.has(id)) return false;
    for (const id of gameDependsOnStages.get(g.id) ?? []) if (!resolvedStageIds.has(id)) return false;
    return true;
  };

  /** Runs the topological fixpoint until no new game/stage resolves. */
  const runFixpoint = () => {
    let progressed = true;
    while (progressed) {
      progressed = false;
      for (const g of gameNodes) {
        if (!resolvedGameIds.has(g.id) && canResolveGame(g)) {
          resolveGame(g);
          progressed = true;
        }
      }
      for (const s of stageNodes) {
        if (resolvedStageIds.has(s.id)) continue;
        const games = stageGames.get(s.id) ?? [];
        if (games.every((g) => resolvedGameIds.has(g.id))) {
          computeStageStandings(s);
          resolvedStageIds.add(s.id);
          progressed = true;
        }
      }
    }
  };

  /**
   * Detects circular progression over whatever the fixpoint couldn't settle.
   * A finite DAG always fully resolves via the fixpoint, so anything left
   * unresolved is entangled with (or downstream of) an actual cycle. Reuses
   * the DFS-with-inStack pattern from `useFlowValidation.ts`'s
   * `checkCircularDependencies`, generalized to games *and* stages.
   */
  const detectCycles = () => {
    type UnitKey = `game:${string}` | `stage:${string}`;
    const gameKey = (id: string): UnitKey => `game:${id}`;
    const stageKey = (id: string): UnitKey => `stage:${id}`;
    const unitDeps = new Map<UnitKey, Set<UnitKey>>();
    const addUnitDep = (from: UnitKey, to: UnitKey) => {
      const set = unitDeps.get(from) ?? new Set<UnitKey>();
      set.add(to);
      unitDeps.set(from, set);
    };
    for (const [gameId, deps] of gameDependsOnGames) for (const dep of deps) addUnitDep(gameKey(gameId), gameKey(dep));
    for (const [gameId, deps] of gameDependsOnStages) for (const dep of deps) addUnitDep(gameKey(gameId), stageKey(dep));
    for (const [stageId, games] of stageGames) for (const g of games) addUnitDep(stageKey(stageId), gameKey(g.id));

    const unitLabel = (key: UnitKey): string =>
      key.startsWith('game:')
        ? gameById.get(key.slice(5))?.data.standing || key
        : stageById.get(key.slice(6))?.data.name || key;

    const visited = new Set<UnitKey>();
    const inStack = new Set<UnitKey>();
    const findCycle = (key: UnitKey, path: UnitKey[]): UnitKey[] | null => {
      if (inStack.has(key)) return path.slice(path.indexOf(key));
      if (visited.has(key)) return null;
      visited.add(key);
      inStack.add(key);
      // `inStack` is shared across the whole scan (all root calls below), so it
      // must be unwound on every exit path, not just the "no cycle found"
      // fall-through — returning early on a found cycle without this left keys
      // permanently stuck in `inStack`, which a later, unrelated root could
      // then "find" via `inStack.has(key)` with that key nowhere in its own
      // `path`, fabricating a bogus single-node self-cycle (`path.slice(-1)`
      // on a -1 `indexOf`).
      try {
        for (const dep of unitDeps.get(key) ?? []) {
          const cycle = findCycle(dep, [...path, key]);
          if (cycle) return cycle;
        }
        return null;
      } finally {
        inStack.delete(key);
      }
    };

    for (const g of gameNodes) {
      if (resolvedGameIds.has(g.id) || visited.has(gameKey(g.id))) continue;
      const cycle = findCycle(gameKey(g.id), []);
      if (!cycle) continue;
      const affectedNodes = cycle.map((k) => k.slice(k.indexOf(':') + 1));
      const labels = cycle.map(unitLabel);
      findings.push({
        id: nextId('progression_cycle'),
        type: 'unresolved_cycle',
        message: `Circular progression: ${labels.join(' → ')} → ${labels[0]}`,
        messageKey: 'unresolved_cycle',
        messageParams: { chain: labels },
        affectedNodes,
      });
    }
  };

  /**
   * Forces a cell for any game the fixpoint never reached (stuck in/behind a
   * cycle) so the UI can still render a "blocked" state, then resolves
   * `official` refs in one final pass — safe now since nothing downstream
   * depends on an official assignment.
   */
  const finalizeCells = () => {
    for (const g of gameNodes) {
      if (!resolvedGameIds.has(g.id)) resolveGame(g);
    }
    for (const g of gameNodes) {
      const cell = cells.get(g.id);
      if (cell) cell.official = resolveSlot(g, 'official');
    }
  };

  /**
   * A stage is "terminal" when it's the highest-order stage WITHIN ITS OWN
   * FIELD (a "Finale" legitimately has no downstream consumer) — computed
   * per field, not globally, so a short field (e.g. a single group stage)
   * isn't misflagged just because some other field has more rounds.
   */
  const terminalStagePredicate = (): ((stage: StageNode | undefined) => boolean) => {
    const maxStageOrderByFieldId = new Map<string, number>();
    for (const s of stageNodes) {
      if (!s.parentId) continue;
      const current = maxStageOrderByFieldId.get(s.parentId);
      if (current === undefined || s.data.order > current) maxStageOrderByFieldId.set(s.parentId, s.data.order);
    }
    return (stage) => {
      if (!stage || !stage.parentId) return true;
      const fieldMax = maxStageOrderByFieldId.get(stage.parentId);
      return fieldMax === undefined || stage.data.order === fieldMax;
    };
  };

  /** True when a non-terminal game's result is never consumed by anything. */
  const isUnreachableGame = (g: GameNode, isTerminalStage: (stage: StageNode | undefined) => boolean): boolean => {
    if (!g.data.standing) return false;
    const stage = g.parentId ? stageById.get(g.parentId) : undefined;
    // RANKING-stage games (round-robin/group play) are consumed in aggregate
    // via the stage's `rank`/`groupRank` standings, never individually by
    // winner/loser — that's checked separately below, per stage. Flagging
    // each game here would be a false positive on every ordinary group stage.
    return !isTerminalStage(stage) && !referencedGameIds.has(g.id) && stage?.data.stageType !== 'RANKING';
  };

  /** Flags unreachable placeholders: unconsumed games and ranking stages. */
  const findUnreachablePlaceholders = () => {
    const isTerminalStage = terminalStagePredicate();
    for (const g of gameNodes) {
      if (!isUnreachableGame(g, isTerminalStage)) continue;
      findings.push({
        id: nextId('progression_unreachable'),
        type: 'unreachable_placeholder',
        message: `"${g.data.standing}" is never referenced by any later game or official assignment.`,
        messageKey: 'unreachable_placeholder',
        messageParams: { game: g.data.standing },
        affectedNodes: [g.id],
      });
    }
    for (const s of stageNodes) {
      if (isTerminalStage(s) || s.data.stageType !== 'RANKING' || referencedStageIds.has(s.id)) continue;
      findings.push({
        id: nextId('progression_unreachable_stage'),
        type: 'unreachable_placeholder',
        message: `Ranking stage "${s.data.name}" computes placements that no game ever references.`,
        messageKey: 'unreachable_placeholder_stage',
        messageParams: { stage: s.data.name },
        affectedNodes: [s.id],
      });
    }
  };

  /** Flags a completed, tied game whose winner/loser is referenced downstream. */
  const collectTieFindings = () => {
    for (const [gameId, outcome] of gameOutcome) {
      if (outcome.tie && referencedGameIds.has(gameId)) {
        findings.push({
          id: nextId('progression_tie'),
          type: 'undecided_tie',
          message: `"${gameById.get(gameId)?.data.standing || gameId}" ended in a tie, so its winner/loser cannot be determined.`,
          messageKey: 'undecided_tie',
          messageParams: { game: gameById.get(gameId)?.data.standing || gameId },
          affectedNodes: [gameId],
        });
      }
    }
  };

  /**
   * Attaches every finding to the cell(s) of any game it affects, for the
   * per-row tooltip; stage-only findings simply don't attach to a game cell.
   */
  const attachFindings = () => {
    for (const finding of findings) {
      for (const nodeId of finding.affectedNodes) {
        cells.get(nodeId)?.findings.push(finding);
      }
    }
  };

  buildSlotDependencies();
  buildDependencyGraph();
  runFixpoint();
  detectCycles();
  finalizeCells();
  findUnreachablePlaceholders();
  collectTieFindings();
  attachFindings();

  return { cellsByGameId: cells, findings };
}