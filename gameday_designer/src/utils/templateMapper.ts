import { FlowState, GlobalTeam, FlowNode, GameNode, isGameNode, isStageNode, getFieldNodes, createGameNodeInStage, createGameToGameEdge, createStageToGameEdge, FlowEdge, GlobalTeamGroup, StageCategory, StageToGameEdgeData, StageNode, StageType } from '../types/flowchart';
import { isWinnerReference, isLoserReference, isGroupTeamReference, isRankReference, isGroupRankReference, TeamReference } from '../types/designer';
import { v4 as uuidv4 } from 'uuid';
import { DEFAULT_GAME_DURATION } from './tournamentConstants';

export interface GenericTemplateSlot {
  field: number;
  slot_order: number;
  stage: string;
  stage_type: 'STANDARD' | 'RANKING';
  stage_category: StageCategory;
  standing: string;
  home_group?: number | null;
  home_team?: number | null;
  home_reference?: string;
  away_group?: number | null;
  away_team?: number | null;
  away_reference?: string;
  official_group?: number | null;
  official_team?: number | null;
  official_reference?: string;
  break_after: number;
  start_time?: string;
  manual_time?: boolean;
  update_rule?: {
    pre_finished: string;
    team_rules: Array<{
      role: 'home' | 'away' | 'official';
      standing: string;
      place: number;
    }>;
  };
}

export interface GenericTemplate {
  id?: number | string;
  /** The gameday the designer is open on: its league becomes the template's. */
  gameday_id?: number;
  name: string;
  description: string;
  num_teams: number;
  num_fields: number;
  num_groups: number;
  game_duration: number;
  sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL';
  slots: GenericTemplateSlot[];
  group_config?: Array<{ name: string, team_count: number }>;
  /** Structured bracket progression rules — migration-only, bypasses parseReference() string round-trip. */
  update_rules?: Array<{
    slot_standing: string;
    slot_field: number;
    pre_finished: string;
    team_rules: Array<{
      role: 'home' | 'away' | 'official';
      standing: string;
      place: number;
      points: number | null;
    }>;
  }>;
}

/**
 * Derive the stage name/type/category for a game node from its parent stage
 * container, falling back to the game node's own data when unparented.
 */
function resolveStageFields(state: FlowState, node: GameNode): {
  stageNode: StageNode | null;
  stageName: string;
  stageType: StageType;
  stageCategory: StageCategory;
} {
  const parentNode = state.nodes.find(n => n.id === node.parentId);
  const stageNode = parentNode && isStageNode(parentNode) ? parentNode : null;
  return {
    stageNode,
    stageName: stageNode ? stageNode.data.name : node.data.stage,
    stageType: stageNode ? (stageNode.data.stageType ?? 'STANDARD') : node.data.stageType,
    stageCategory: stageNode ? (stageNode.data.category ?? 'preliminary') : 'preliminary',
  };
}

/**
 * Derive the 1-based field number for a game from its stage's parent field
 * node, falling back to 1 when the field cannot be resolved.
 */
function deriveFieldNum(state: FlowState, stageNode: StageNode | null, fieldsList: FlowNode[]): number {
  let fieldNum = 1;
  if (stageNode?.parentId) {
    const fieldNode = state.nodes.find(n => n.id === stageNode.parentId);
    if (fieldNode) {
      const fieldIdx = fieldsList.findIndex(f => f.id === fieldNode.id);
      fieldNum = fieldIdx !== -1 ? fieldIdx + 1 : 1;
    }
  }
  return fieldNum;
}

export function genericizeFlowState(state: FlowState, name: string, description: string = '', sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL' = 'ASSOCIATION'): GenericTemplate {
  const groups = [...state.globalTeamGroups].sort((a, b) => a.order - b.order);
  const teamsInGroups = groups.map(group =>
    state.globalTeams.filter(t => t.groupId === group.id).sort((a, b) => a.order - b.order)
  );

  const resolveTeam = (teamId: string | null, dynamicRef: unknown) => {
    if (dynamicRef && typeof dynamicRef === 'object') {
      const ref = dynamicRef as TeamReference;
      if (isWinnerReference(ref)) return { reference: `Winner ${ref.matchName}` };
      if (isLoserReference(ref)) return { reference: `Loser ${ref.matchName}` };
      if (isGroupTeamReference(ref)) return { group: ref.group, team: ref.team };
      if (isGroupRankReference(ref)) return { reference: `Rank ${ref.place} ${ref.groupName} from ${ref.stageName}` };
      if (isRankReference(ref)) return { reference: `Rank ${ref.place} from ${ref.stageName}` };
    }

    if (teamId) {
      const team = state.globalTeams.find(t => t.id === teamId);
      if (team && team.groupId) {
        const groupIdx = groups.findIndex(g => g.id === team.groupId);
        const teamIdx = teamsInGroups[groupIdx].findIndex(t => t.id === team.id);
        if (groupIdx !== -1 && teamIdx !== -1) {
          return { group: groupIdx, team: teamIdx };
        }
      }
    }
    return {};
  };

  // Resolve team assignment from an edge when dynamicRef/teamId are both absent
  const resolveTeamFromEdge = (gameId: string, targetHandle: 'home' | 'away'): { group?: number; team?: number; reference?: string } => {
    const edge = state.edges.find(e =>
      e.target === gameId && e.targetHandle === targetHandle
    );
    if (!edge) return {};

    const srcNode = state.nodes.find(n => n.id === edge.source);
    if (!srcNode) return {};

    if (edge.type === 'gameToGame' && isGameNode(srcNode)) {
      const prefix = edge.sourceHandle === 'loser' ? 'Loser' : 'Winner';
      return { reference: `${prefix} ${srcNode.data.standing}` };
    }

    if (edge.type === 'stageToGame' && isStageNode(srcNode)) {
      // Data is in edge.data for stageToGame
      const { sourceRank, sourceGroup } = edge.data as StageToGameEdgeData;
      if (sourceGroup) {
        return { reference: `Rank ${sourceRank} ${sourceGroup} from ${srcNode.data.name}` };
      }
      return { reference: `Rank ${sourceRank} from ${srcNode.data.name}` };
    }

    return {};
  };

  const hasValue = (resolved: { group?: number; team?: number; reference?: string }): boolean =>
    resolved.group !== undefined || (resolved.reference !== undefined && resolved.reference !== '');

  const resolveOfficial = (official: TeamReference | null | undefined) => {
    if (!official) return {};
    if (official.type === 'static') {
        const team = state.globalTeams.find(t => t.label === official.name || t.id === official.name);
        if (team && team.groupId) {
            const groupIdx = groups.findIndex(g => g.id === team.groupId);
            const teamIdx = teamsInGroups[groupIdx].findIndex(t => t.id === team.id);
            if (groupIdx !== -1 && teamIdx !== -1) {
                return { group: groupIdx, team: teamIdx };
            }
        }
        return { reference: official.name };
    }
    return resolveTeam(null, official);
  };

  const gameNodes = state.nodes.filter(isGameNode);
  const fieldsList = getFieldNodes(state.nodes);

  const slots: GenericTemplateSlot[] = gameNodes.map(node => {
    // Derive stage name, type, and category from the parent stage node.
    const { stageNode, stageName, stageType, stageCategory } = resolveStageFields(state, node);

    // Derive field number from the stage's parent field node.
    const fieldNum = deriveFieldNum(state, stageNode, fieldsList);

    let home: { group?: number; team?: number; reference?: string } = resolveTeam(node.data.homeTeamId, node.data.homeTeamDynamic);
    let away: { group?: number; team?: number; reference?: string } = resolveTeam(node.data.awayTeamId, node.data.awayTeamDynamic);

    // Fall back to edge-based resolution for TBD progression slots
    if (!hasValue(home)) home = resolveTeamFromEdge(node.id, 'home');
    if (!hasValue(away)) away = resolveTeamFromEdge(node.id, 'away');

    const official = resolveOfficial(node.data.official);

    return {
      field: fieldNum,
      slot_order: 1,
      stage: stageName,
      stage_type: stageType,
      stage_category: stageCategory,
      standing: node.data.standing,
      home_group: home.group,
      home_team: home.team,
      home_reference: home.reference || '',
      away_group: away.group,
      away_team: away.team,
      away_reference: away.reference || '',
      official_group: official.group,
      official_team: official.team,
      official_reference: official.reference || '',
      break_after: node.data.breakAfter || 0,
      start_time: node.data.startTime,
      manual_time: node.data.manualTime || false,
    };
  });

  const sortedSlots = slots.sort((a, b) => {
      if (a.field !== b.field) return a.field - b.field;
      return a.standing.localeCompare(b.standing);
  });

  let currentField = -1;
  let currentOrder = 0;
  sortedSlots.forEach(slot => {
      if (slot.field !== currentField) {
          currentField = slot.field;
          currentOrder = 1;
      } else {
          currentOrder++;
      }
      slot.slot_order = currentOrder;
  });

  const group_config = groups.map((g, idx) => ({
    name: g.name,
    team_count: teamsInGroups[idx].length
  }));

  return {
    name,
    description,
    num_teams: state.globalTeams.length,
    num_fields: fieldsList.length,
    num_groups: state.globalTeamGroups.length,
    game_duration: state.metadata?.game_duration || DEFAULT_GAME_DURATION,
    sharing,
    slots: sortedSlots,
    group_config,
  };
}

/**
 * Standings of the slots a reference depends on: the game of a winner/loser
 * reference, or every game of the stage a rank reference points at (the stage
 * must exist before the reference can be parsed). Empty when nothing matches.
 */
function refStandingTargets(
  ref: string | undefined,
  byStanding: Map<string, GenericTemplateSlot>
): string[] {
  if (!ref) return [];
  const outcome = ref.match(/^(?:Winner|Loser) (.+)$/);
  if (outcome) return byStanding.has(outcome[1]) ? [outcome[1]] : [];
  const rank = ref.match(/^Rank \d+(?: .*?)? from (.*)$/);
  if (!rank) return [];
  return [...byStanding.values()].filter((s) => s.stage === rank[1]).map((s) => s.standing);
}

/** Stable slot ordering: lower field first, then alphabetical standing. */
function compareSlots(a: GenericTemplateSlot, b: GenericTemplateSlot): number {
  return a.field !== b.field ? a.field - b.field : a.standing.localeCompare(b.standing);
}

/** Insert `depSlot` into `queue` keeping the compareSlots ordering stable. */
function insertSlotInOrder(queue: GenericTemplateSlot[], depSlot: GenericTemplateSlot): void {
  let i = queue.length;
  while (i > 0) {
    const prev = queue[i - 1];
    if (prev.field < depSlot.field || (prev.field === depSlot.field && prev.standing.localeCompare(depSlot.standing) <= 0)) break;
    i--;
  }
  queue.splice(i, 0, depSlot);
}

/** Kahn's-algorithm inputs: slot lookup, in-degree, and reverse-dependency maps. */
function buildDependencyGraph(slots: GenericTemplateSlot[]): {
  byStanding: Map<string, GenericTemplateSlot>;
  inDegree: Map<string, number>;
  rdeps: Map<string, string[]>;
} {
  const byStanding = new Map(slots.map(s => [s.standing, s]));
  const inDegree = new Map<string, number>(slots.map(s => [s.standing, 0]));
  const rdeps = new Map<string, string[]>(); // standing → standings that depend on it

  for (const slot of slots) {
    for (const ref of [slot.home_reference, slot.away_reference]) {
      for (const target of refStandingTargets(ref, byStanding)) {
        inDegree.set(slot.standing, (inDegree.get(slot.standing) ?? 0) + 1);
        rdeps.set(target, [...(rdeps.get(target) ?? []), slot.standing]);
      }
    }
  }

  return { byStanding, inDegree, rdeps };
}

/**
 * Topologically sort template slots so source games precede their dependents.
 * Alphabetical sort (used by genericizeFlowState) puts "Final" and "3rd Place"
 * before "SF1"/"SF2", which would create the Playoffs stage first (order=0) and
 * push SF nodes AFTER Final in allNodes. GameTable.getEligibleSourceGames relies
 * on allNodes index within the same stage, so SF1 would appear ineligible as a
 * source for Final. This guarantees group-stage games first, then SF1/SF2, then
 * Final/3rd-Place.
 */
function topologicallySortSlots(slots: GenericTemplateSlot[]): GenericTemplateSlot[] {
  const { byStanding, inDegree, rdeps } = buildDependencyGraph(slots);

  const queue: GenericTemplateSlot[] = slots.filter(s => inDegree.get(s.standing) === 0);
  queue.sort(compareSlots);

  const out: GenericTemplateSlot[] = [];
  while (queue.length) {
    const slot = queue.shift()!;
    out.push(slot);
    for (const dep of (rdeps.get(slot.standing) ?? [])) {
      const newDeg = (inDegree.get(dep) ?? 0) - 1;
      inDegree.set(dep, newDeg);
      if (newDeg === 0) {
        insertSlotInOrder(queue, byStanding.get(dep)!);
      }
    }
  }

  // Append any remaining slots (e.g. cycles or rank-only references)
  for (const slot of slots) {
    if (!out.includes(slot)) out.push(slot);
  }
  return out;
}

/** Scaffold global team groups from the template when none/f too few exist. */
function scaffoldGroups(template: GenericTemplate, newGroups: GlobalTeamGroup[]): void {
  if (newGroups.length === 0 && template.group_config) {
    template.group_config.forEach((config, idx) => {
      newGroups.push({
        id: `g${idx + 1}`,
        name: config.name,
        order: idx
      });
    });
  } else if (newGroups.length < template.num_groups) {
    for (let i = newGroups.length; i < template.num_groups; i++) {
      newGroups.push({
        id: `g${i + 1}`,
        name: `Gruppe ${String.fromCharCode(65 + i)}`,
        order: i
      });
    }
  }
}

/** Resolve a group/team index pair to an actual global team id. */
function resolveTeamId(
  newGroups: GlobalTeamGroup[],
  newTeams: GlobalTeam[],
  groupIdx: number | null | undefined,
  teamIdx: number | null | undefined
): string | null {
  if (groupIdx == null || teamIdx == null) return null;
  const group = newGroups[groupIdx];
  if (!group) return null;
  const teamsInGroup = newTeams.filter(t => t.groupId === group.id).sort((a, b) => a.order - b.order);
  return teamsInGroup[teamIdx]?.id || null;
}

/** Create the field container nodes at 400px horizontal intervals. */
function createFieldNodes(numFields: number): FlowNode[] {
  const fieldsNodes: FlowNode[] = [];
  for (let i = 1; i <= numFields; i++) {
    fieldsNodes.push({
      id: `field-${i}`,
      type: 'field',
      position: { x: (i - 1) * 400, y: 0 },
      data: { name: `Feld ${i}`, order: i - 1, color: '#007bff' }
    } as FlowNode);
  }
  return fieldsNodes;
}

/** Find (or lazily create) the stage container for a slot, returning its id. */
function ensureStageNode(
  slot: GenericTemplateSlot,
  fieldNode: FlowNode,
  stagesMap: Map<string, string>,
  newNodes: FlowNode[]
): string {
  const stageKey = `${slot.field}-${slot.stage}`;
  let stageId = stagesMap.get(stageKey);
  if (!stageId) {
    stageId = `stage-${uuidv4().slice(0, 8)}`;
    stagesMap.set(stageKey, stageId);
    newNodes.push({
      id: stageId,
      type: 'stage',
      parentId: fieldNode.id,
      position: { x: 20, y: 60 },
      data: {
        type: 'stage',
        name: slot.stage,
        order: stagesMap.size - 1,
        stageType: slot.stage_type,
        category: slot.stage_category || 'preliminary',
      }
    } as FlowNode);
  }
  return stageId;
}

/** Restore a slot's official from group/team indices, falling back to a reference string. */
function resolveSlotOfficial(
  slot: GenericTemplateSlot,
  newNodes: FlowNode[],
  newTeams: GlobalTeam[],
  newGroups: GlobalTeamGroup[]
): TeamReference | null {
  const officialTeamId = resolveTeamId(newGroups, newTeams, slot.official_group, slot.official_team);
  if (officialTeamId) {
    return { type: 'static', name: officialTeamId };
  }
  if (slot.official_reference) {
    const parsed = parseReference(slot.official_reference, newNodes);
    return parsed ? (parsed as TeamReference) : { type: 'static', name: slot.official_reference };
  }
  return null;
}

/** Create a single game node (and its stage container) for one template slot. */
function createGameNodeForSlot(
  slot: GenericTemplateSlot,
  fieldsNodes: FlowNode[],
  stagesMap: Map<string, string>,
  newNodes: FlowNode[],
  newTeams: GlobalTeam[],
  newGroups: GlobalTeamGroup[]
): void {
  const fieldNode = fieldsNodes[slot.field - 1] || fieldsNodes[0];
  const stageId = ensureStageNode(slot, fieldNode, stagesMap, newNodes);

  const homeTeamId = resolveTeamId(newGroups, newTeams, slot.home_group, slot.home_team);
  const awayTeamId = resolveTeamId(newGroups, newTeams, slot.away_group, slot.away_team);
  const official = resolveSlotOfficial(slot, newNodes, newTeams, newGroups);

  const gameNode = createGameNodeInStage(
    `game-${uuidv4().slice(0, 8)}`,
    stageId,
    {
      stage: slot.stage,
      stageType: slot.stage_type,
      standing: slot.standing,
      homeTeamId: homeTeamId || undefined,
      awayTeamId: awayTeamId || undefined,
      homeTeamDynamic: slot.home_reference ? parseReference(slot.home_reference, newNodes) : undefined,
      awayTeamDynamic: slot.away_reference ? parseReference(slot.away_reference, newNodes) : undefined,
      official: official,
      breakAfter: slot.break_after,
      startTime: slot.start_time,
      manualTime: slot.manual_time,
    }
  );
  newNodes.push(gameNode);
}

/** Try to build the edge for one dynamic reference; return whether one was created. */
function tryCreateEdgeForRef(
  dynamicRef: TeamReference,
  targetGame: GameNode,
  slot: 'home' | 'away',
  allGameNodes: GameNode[],
  newNodes: FlowNode[],
  newEdges: FlowEdge[]
): boolean {
  if (isWinnerReference(dynamicRef) || isLoserReference(dynamicRef)) {
    const sourceGame = allGameNodes.find(g => g.data.standing === dynamicRef.matchName);
    if (!sourceGame) return false;
    newEdges.push(createGameToGameEdge(
      uuidv4(),
      sourceGame.id,
      dynamicRef.type,
      targetGame.id,
      slot
    ));
    return true;
  }
  if (isRankReference(dynamicRef) || isGroupRankReference(dynamicRef)) { // pragma: no branch -- parseReference only yields winner/loser/rank/groupRank, and winner/loser returned above, so the false arm is unreachable
    const sourceStage = newNodes.find(n => isStageNode(n) && n.id === dynamicRef.stageId);
    if (!sourceStage) return false; // pragma: no branch -- parseReference only yields rank refs whose stage node already exists in newNodes
    newEdges.push(createStageToGameEdge(
      uuidv4(),
      sourceStage.id,
      dynamicRef.place,
      targetGame.id,
      slot,
      isGroupRankReference(dynamicRef) ? dynamicRef.groupName : undefined
    ));
    return true;
  }
  return false;
}

/** Human-readable description of a dynamic reference, for warnings. */
function describeDynamicRef(dynamicRef: TeamReference): string {
  if (dynamicRef.type === 'winner' || dynamicRef.type === 'loser') { // pragma: no branch -- rank refs always resolve, so the 'rank reference' arm is unreachable
    return `${dynamicRef.type === 'winner' ? 'Winner' : 'Loser'} ${dynamicRef.matchName}`;
  }
  return 'rank reference';
}

/**
 * Rebuild all edges from the game nodes' dynamic references, warning about and
 * clearing any reference that cannot be resolved to a real source game/stage.
 */
function rebuildDynamicEdges(
  allGameNodes: GameNode[],
  newNodes: FlowNode[],
  newEdges: FlowEdge[],
  newWarnings: string[]
): void {
  for (const targetGame of allGameNodes) {
    for (const slot of ['home', 'away'] as const) {
      const dynamicRef = slot === 'home'
        ? targetGame.data.homeTeamDynamic
        : targetGame.data.awayTeamDynamic;
      if (!dynamicRef) continue;

      const resolved = tryCreateEdgeForRef(dynamicRef, targetGame, slot, allGameNodes, newNodes, newEdges);

      // A dynamic reference that can't be resolved to a real source game/stage
      // (e.g. a template slot's home_reference/away_reference pointing at a
      // standing that doesn't match any slot in the same template) must not be
      // left as data with no backing edge - GameTable and exportToScheduleJson
      // read this field directly and would otherwise show/export a phantom
      // "Winner of X" for a match that doesn't exist.
      if (!resolved) {
        newWarnings.push(
          `Reference '${describeDynamicRef(dynamicRef)}' on game '${targetGame.data.standing}' could not be resolved.`
        );
        if (slot === 'home') {
          targetGame.data.homeTeamDynamic = null;
        } else {
          targetGame.data.awayTeamDynamic = null;
        }
      }
    }
  }
}

/** A single structured update rule from a template. */
type UpdateRule = NonNullable<GenericTemplate['update_rules']>[number];
/** A single team rule within a structured update rule. */
type TeamRule = UpdateRule['team_rules'][number];

/** Find the target game node a structured update rule applies to. */
function findRuleTargetGame(
  rule: UpdateRule,
  allGameNodes: GameNode[],
  newNodes: FlowNode[],
  fieldsList: FlowNode[]
): GameNode | undefined {
  return allGameNodes.find(g => {
    if (g.data.standing !== rule.slot_standing) return false;
    const stage = newNodes.find(n => n.id === g.parentId);
    const field = stage ? newNodes.find(n => n.id === stage.parentId) : null;
    if (!field) return false;
    const fieldIdx = fieldsList.findIndex(f => f.id === field.id);
    return fieldIdx + 1 === rule.slot_field;
  });
}

/** Create the edge for a single structured team rule, if applicable. */
function createEdgeForTeamRule(
  teamRule: TeamRule,
  targetGame: GameNode,
  allGameNodes: GameNode[],
  newNodes: FlowNode[],
  newEdges: FlowEdge[]
): void {
  // Skip points-filtered rules — no clean edge equivalent
  if (teamRule.points !== null) return;

  const handle = teamRule.role as 'home' | 'away';
  // Skip if an edge already exists for this handle (from parseReference pass)
  const existingEdge = newEdges.find(e => e.target === targetGame.id && e.targetHandle === handle);
  if (existingEdge) return;

  if (teamRule.place === 1 || teamRule.place === 2) {
    // Winner (place=1) or loser (place=2) of a game identified by standing
    const sourceGame = allGameNodes.find(g => g.data.standing === teamRule.standing);
    if (!sourceGame) return;

    const edgeType = teamRule.place === 1 ? 'winner' : 'loser';
    newEdges.push(createGameToGameEdge(
      uuidv4(),
      sourceGame.id,
      edgeType,
      targetGame.id,
      handle
    ));
  } else {
    // Rank-based: Nth place from a stage
    const sourceStage = newNodes.find(n => isStageNode(n) && n.data.name === teamRule.standing);
    if (!sourceStage) return;

    newEdges.push(createStageToGameEdge(
      uuidv4(),
      sourceStage.id,
      teamRule.place,
      targetGame.id,
      handle
    ));
  }
}

/**
 * Apply structured update rules (migration-specific bypass). For slots where
 * parseReference() failed (German legacy strings like "Gewinner HF1"), the
 * structured rules let us build edges directly by node ID — no string
 * vocabulary round-trip needed.
 */
function applyStructuredUpdateRules(
  template: GenericTemplate,
  allGameNodes: GameNode[],
  newNodes: FlowNode[],
  newEdges: FlowEdge[]
): void {
  if (!template.update_rules || template.update_rules.length === 0) return;

  const fieldsList = getFieldNodes(newNodes);
  for (const rule of template.update_rules) {
    const targetGame = findRuleTargetGame(rule, allGameNodes, newNodes, fieldsList);
    if (!targetGame) continue;

    for (const teamRule of rule.team_rules) {
      createEdgeForTeamRule(teamRule, targetGame, allGameNodes, newNodes, newEdges);
    }
  }
}

/**
 * Apply a generic template to a gameday designer state.
 * Scaffolds teams and groups if missing.
 */
export function applyGenericTemplate(template: GenericTemplate, currentState: FlowState): {
  nodes: FlowNode[],
  edges: FlowEdge[],
  globalTeams: GlobalTeam[],
  globalTeamGroups: GlobalTeamGroup[],
  warnings: string[]
} {
  const newNodes: FlowNode[] = [];
  const newEdges: FlowEdge[] = [];
  const newGroups = [...currentState.globalTeamGroups];
  const newTeams = [...currentState.globalTeams];
  const newWarnings: string[] = [];

  // 1. Scaffold groups if missing
  scaffoldGroups(template, newGroups);

  // 2. Create Field container nodes
  const fieldsNodes = createFieldNodes(template.num_fields);
  newNodes.push(...fieldsNodes);

  // 3. Create Game nodes — topologically sorted so source games precede their
  //    dependents (see topologicallySortSlots for the rationale).
  const stagesMap = new Map<string, string>();
  const topoSortedSlots = topologicallySortSlots(template.slots);
  topoSortedSlots.forEach(slot =>
    createGameNodeForSlot(slot, fieldsNodes, stagesMap, newNodes, newTeams, newGroups)
  );

  // 4. Rebuild all edges from dynamic references
  const allGameNodes = newNodes.filter(isGameNode);
  rebuildDynamicEdges(allGameNodes, newNodes, newEdges, newWarnings);

  // 5. Apply structured update rules (migration-specific bypass)
  applyStructuredUpdateRules(template, allGameNodes, newNodes, newEdges);

  return {
    nodes: newNodes,
    edges: newEdges,
    globalTeams: newTeams,
    globalTeamGroups: newGroups,
    warnings: newWarnings,
  };
}

/**
 * Parse a reference string back into a TeamReference object.
 * Needs all nodes to resolve stage names to stage IDs.
 */
function parseReference(ref: string, nodes: FlowNode[]) {
    if (ref.startsWith('Winner ')) {
        return { type: 'winner' as const, matchName: ref.replace('Winner ', '') };
    }
    if (ref.startsWith('Loser ')) {
        return { type: 'loser' as const, matchName: ref.replace('Loser ', '') };
    }
    
    const rankMatch = ref.match(/^Rank (\d+)(?: (.*?))? from (.*)$/);
    if (rankMatch) {
        const place = parseInt(rankMatch[1], 10);
        const groupName = rankMatch[2];
        const stageName = rankMatch[3];
        
        const stageNode = nodes.find(n => isStageNode(n) && n.data.name === stageName);
        if (stageNode && isStageNode(stageNode)) {
            if (groupName) {
                return {
                    type: 'groupRank' as const,
                    place,
                    groupName,
                    stageId: stageNode.id,
                    stageName: stageNode.data.name
                };
            }
            return {
                type: 'rank' as const,
                place,
                stageId: stageNode.id,
                stageName: stageNode.data.name
            };
        }
    }
    
    return undefined;
}
