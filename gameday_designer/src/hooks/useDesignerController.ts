/**
 * useDesignerController Hook
 *
 * Dedicated controller hook for ListDesignerApp to manage UI-specific logic,
 * event handlers, and orchestration of multiple state domains.
 */

import { useCallback, useMemo, useState, useRef, useEffect } from 'react';
import { useFlowValidation } from './useFlowValidation';
import { useProgressionInspection } from './useProgressionInspection';
import { downloadFlowchartAsJson, validateForExport } from '../utils/flowchartExport';
import { importFromScheduleJson, validateScheduleJson } from '../utils/flowchartImport';
import { scrollToElementWithExpansion } from '../utils/scrollHelpers';
import { generateTournament, TournamentStructure } from '../utils/tournamentGenerator';
import {
  generateTeamsForTournament,
  assignTeamsToTournamentGames,
} from '../utils/teamAssignment';
import { assignRefereesToGames } from '../utils/refAssignment';
import { translateTournamentNames } from '../utils/tournamentNames';
import {
  HIGHLIGHT_AUTO_CLEAR_DELAY,
  TOURNAMENT_GENERATION_STATE_DELAY,
  DEFAULT_TOURNAMENT_GROUP_NAME,
} from '../utils/tournamentConstants';
import type { GlobalTeam, GlobalTeamGroup, HighlightedElement, FlowState } from '../types/flowchart';
import type { Notification, NotificationType } from '../types/designer';
import { isFieldNode, isGameNode, isStageNode, getFieldNodes } from '../types/flowchart';
import { calculateGameTimes } from '../utils/timeCalculation';
import type { TournamentGenerationConfig } from '../types/tournament';
import type { RoundRobinConfig } from '../types/flowchart';
import type { GamedayMetadata } from '../types/flowchart';
import type { UseFlowStateReturn } from './useFlowState';
import { v4 as uuidv4 } from 'uuid';
import { gamedayApi } from '../api/gamedayApi';
import { mergeStoredGameResults } from '../utils/mergeStoredGameResults';
import { designerApi } from '../api/designerApi';
import { genericizeFlowState, applyGenericTemplate, GenericTemplate } from '../utils/templateMapper';
import { trackEvent } from '../trackEvent';
import i18n from '../i18n/config';
import { useTypedTranslation } from '../i18n/useTypedTranslation';

type GenerationConfig = TournamentGenerationConfig & {
  generateTeams: boolean;
  autoAssignTeams: boolean;
  selectedTeams?: GlobalTeam[];
  customTemplate?: GenericTemplate;
};

/** Pick the explicitly selected teams, or fall back to the current pool. */
function resolveTeamsToUse(
  config: GenerationConfig,
  globalTeams: GlobalTeam[] | undefined
): GlobalTeam[] {
  return config.selectedTeams && config.selectedTeams.length > 0
    ? config.selectedTeams
    : globalTeams || [];
}

/** Scaffold the template's groups onto the exported state when none exist. */
function scaffoldCustomGroups(
  preState: FlowState,
  fullTemplate: GenericTemplate
): void {
  if (preState.globalTeamGroups.length > 0) return;
  const groupConfig = fullTemplate.group_config ?? [];
  const numGroups = groupConfig.length || fullTemplate.num_groups || 1;
  preState.globalTeamGroups =
    groupConfig.length > 0
      ? groupConfig.map((g, i) => ({ id: `g${i + 1}`, name: g.name, order: i }))
      : Array.from({ length: numGroups }, (_, i) => ({
          id: `g${i + 1}`,
          name: `Gruppe ${String.fromCharCode(65 + i)}`,
          order: i,
        }));
}

/** Generate the missing teams a custom template needs (if requested). */
function generateCustomTeams(
  config: GenerationConfig,
  teamsToUse: GlobalTeam[],
  neededCount: number
): GlobalTeam[] {
  if (!(config.generateTeams && neededCount > 0)) return [];
  const teamData = generateTeamsForTournament(neededCount, teamsToUse.length);
  return teamData.map((data, index) => ({
    id: uuidv4(),
    label: data.label,
    color: data.color,
    groupId: null, // Assigned in redistribution below
    order: teamsToUse.length + index,
  }));
}

/** Ensure every team has a groupId, redistributing ungrouped teams evenly. */
function assignCustomTeamGroups(
  preState: FlowState,
  allTeams: GlobalTeam[],
  groupCount: number
): void {
  const teamsPerGroupCount = Math.ceil(allTeams.length / groupCount);
  preState.globalTeams = allTeams.map((team, index) => ({
    ...team,
    groupId:
      team.groupId || // pragma: no branch -- groups always exist after scaffolding, so the `|| null` fallback is unreachable
      preState.globalTeamGroups[
        Math.min(Math.floor(index / teamsPerGroupCount), groupCount - 1)
      ]?.id ||
      null,
  }));
}

/** Apply the template start time / durations to the imported nodes. */
function applyCustomTemplateTiming(
  imported: ReturnType<typeof applyGenericTemplate>,
  config: GenerationConfig
): FlowState['nodes'] {
  const importedFields = imported.nodes.filter(isFieldNode);
  const importedStages = imported.nodes.filter(isStageNode).map((stage) =>
    stage.data.order === 0
      ? { ...stage, data: { ...stage.data, startTime: config.startTime } }
      : stage
  );
  const importedGames = imported.nodes.filter(isGameNode);
  const timedGames = calculateGameTimes(
    importedFields,
    importedStages,
    importedGames,
    config.gameDuration ?? 15,
    config.breakDuration ?? 5
  );
  return imported.nodes.map((n) =>
    isGameNode(n) ? timedGames.find((g) => g.id === n.id) ?? n : n // pragma: no branch -- calculateGameTimes returns every game, so the `?? n` fallback is unreachable
  );
}

/** Full custom-template generation path: fetch, scaffold, time and import. */
async function applyCustomTemplate(
  fs: UseFlowStateReturn,
  config: GenerationConfig,
  teamsToUse: GlobalTeam[],
  addNotification: (message: string, type?: NotificationType, title?: string) => void,
  setShowTournamentModal: (show: boolean) => void
): Promise<void> {
  const fullTemplate = (await gamedayApi.getTemplateDetail(
    config.customTemplate!.id as number
  )) as GenericTemplate;

  const preState = fs.exportState();
  const requiredCount = fullTemplate.num_teams || 0;
  const neededCount = Math.max(0, requiredCount - teamsToUse.length);

  // 1. Ensure groups exist (scaffold from template if missing)
  scaffoldCustomGroups(preState, fullTemplate);
  const groupCount = preState.globalTeamGroups.length || 1;

  // 2. Generate missing teams if requested
  const generated = generateCustomTeams(config, teamsToUse, neededCount);
  const allTeamsGathered = [...teamsToUse, ...generated];

  // 3. Ensure ALL teams have a groupId (redistribute if ungrouped)
  assignCustomTeamGroups(preState, allTeamsGathered, groupCount);

  const imported = applyGenericTemplate(fullTemplate, preState);
  const timedNodes = applyCustomTemplateTiming(imported, config);

  fs.importState({
    metadata: fs.metadata || ({} as GamedayMetadata),
    nodes: timedNodes,
    edges: imported.edges,
    globalTeams: imported.globalTeams,
    globalTeamGroups: imported.globalTeamGroups,
    swiss: fs.swiss,
  });

  setShowTournamentModal(false);
  addNotification(i18n.t('ui:notification.designer.tournamentApplied'), 'success', i18n.t('ui:notification.designer.titleSuccess'));
}

/** Determine the target group count for a builtin template's first stage. */
function resolveTargetGroupCount(config: GenerationConfig, teamCount: number): number {
  const firstStage = config.template.stages?.[0];
  let targetGroupCount = 1;
  if (firstStage && firstStage.fieldAssignment === 'split') {
    targetGroupCount = firstStage.splitCount || config.fieldCount;
    if (firstStage.splitCount === undefined && firstStage.progressionMode === 'round_robin') {
      const teamsPerGroup = (firstStage.config as RoundRobinConfig).teamCount;
      if (teamsPerGroup > 0) {
        targetGroupCount = Math.floor(teamCount / teamsPerGroup);
      }
    }
  }
  return targetGroupCount;
}

/** Scaffold builtin-template groups up to the target group count. */
function scaffoldBuiltinGroups(
  config: GenerationConfig,
  allGroups: GlobalTeamGroup[],
  teamCount: number
): void {
  const targetGroupCount = resolveTargetGroupCount(config, teamCount);
  if (allGroups.length < targetGroupCount) {
    for (let i = allGroups.length; i < targetGroupCount; i++) {
      const groupName =
        targetGroupCount > 1
          ? `Gruppe ${String.fromCharCode(65 + i)}`
          : DEFAULT_TOURNAMENT_GROUP_NAME;
      allGroups.push({ id: uuidv4(), name: groupName, order: i });
    }
  }
}

/** Generate the missing teams a builtin template needs (caller guards on generateTeams). */
function generateBuiltinTeams(
  teamsToUse: GlobalTeam[],
  neededCount: number
): GlobalTeam[] {
  if (neededCount <= 0) return teamsToUse;
  const teamData = generateTeamsForTournament(neededCount, teamsToUse.length);
  const generatedTeams: GlobalTeam[] = teamData.map((data, index) => ({
    id: uuidv4(),
    label: data.label,
    color: data.color,
    groupId: null, // Assigned in redistribution below
    order: teamsToUse.length + index,
  }));
  return [...teamsToUse, ...generatedTeams];
}

/** Ensure every builtin-template team has a groupId, redistributing evenly. */
function assignBuiltinTeamGroups(
  teamsToUse: GlobalTeam[],
  allGroups: GlobalTeamGroup[]
): GlobalTeam[] {
  const currentGroupCount = allGroups.length || 1;
  const teamsPerGroupCount = Math.ceil(teamsToUse.length / currentGroupCount);
  return teamsToUse.map((team, index) => ({
    ...team,
    groupId:
      team.groupId ||
      allGroups[
        Math.min(Math.floor(index / teamsPerGroupCount), currentGroupCount - 1)
      ]?.id ||
      null,
  }));
}

/** Write auto-assigned teams directly onto the structure's games. */
function autoAssignTeamsToStructure(
  structure: TournamentStructure,
  teamsToUse: GlobalTeam[]
): void {
  const operations = assignTeamsToTournamentGames(structure, teamsToUse);
  operations.forEach((op) => {
    if (op.type === 'assign_team') {
      const game = structure.games.find((g) => g.id === op.gameId);
      if (game) {
        if (op.slot === 'home') game.data.homeTeamId = op.teamId;
        else if (op.slot === 'away') game.data.awayTeamId = op.teamId;
      }
    }
  });
}

/** Emit the template-applied / gameday-created analytics events. */
function trackGenerationEvents(
  config: GenerationConfig,
  gamedayId: string | undefined,
  teamsToUse: GlobalTeam[]
): void {
  const resolvedTemplateId = config.template?.id;
  // The custom-template path returns before this builtin analytics helper, so
  // `customTemplate` is always falsy here; the 'saved' arm is unreachable.
  const templateType = config.customTemplate ? 'saved' : 'builtin'; // pragma: no branch -- custom templates return before the builtin analytics path
  trackEvent('template_applied', {
    template_id: resolvedTemplateId,
    template_type: templateType,
    gameday_id: gamedayId,
    team_count: teamsToUse?.length,
    field_count: config.fieldCount,
  });
  trackEvent('gameday_created_with_template', {
    gameday_id: gamedayId,
    template_id: resolvedTemplateId,
    template_type: templateType,
  });
}

/** Full builtin-template generation path: scaffold, generate, import, assign. */
function applyBuiltinTemplate(
  fs: UseFlowStateReturn,
  config: GenerationConfig,
  teamsToUse: GlobalTeam[],
  addNotification: (message: string, type?: NotificationType, title?: string) => void,
  setShowTournamentModal: (show: boolean) => void,
  assignTeamsToTournament: (
    structure: TournamentStructure,
    teams: GlobalTeam[],
    clearExisting?: boolean
  ) => void,
  gamedayId: string | undefined
): void {
  const teamCount = config.template.teamCount.exact || config.template.teamCount.min;
  const neededCount = Math.max(0, teamCount - teamsToUse.length);
  const allGroups = [...fs.globalTeamGroups];

  if (config.generateTeams) {
    // 1-2. Determine target group count and scaffold groups if missing
    scaffoldBuiltinGroups(config, allGroups, teamCount);
    // 3. Generate missing teams if requested
    teamsToUse = generateBuiltinTeams(teamsToUse, neededCount);
  }

  // 4. Ensure ALL teams have a groupId (redistribute if currently ungrouped)
  teamsToUse = assignBuiltinTeamGroups(teamsToUse, allGroups);

  // Prepare structure
  const structure = generateTournament(teamsToUse, config);

  if (config.autoAssignTeams && teamsToUse.length > 0) {
    autoAssignTeamsToStructure(structure, teamsToUse);
  }

  const gamesWithRefs = assignRefereesToGames(
    structure.games,
    structure.stages,
    teamsToUse,
    structure.edges
  );
  const structureWithRefs = {
    ...structure,
    games: gamesWithRefs,
  };

  // Atomic update of the entire structure using importState. Only the imported
  // nodes carry translated names: the edges below still look games up by the
  // template's own names.
  const named = translateTournamentNames(structureWithRefs);
  fs.importState({
    metadata: fs.metadata || ({} as GamedayMetadata),
    nodes: [...named.fields, ...named.stages, ...named.games],
    edges: [], // Edges will be added by assignTeamsToTournament if needed
    globalTeams: teamsToUse,
    globalTeamGroups: allGroups,
    swiss: fs.swiss,
  });

  fs.setSelection({ nodeIds: [], edgeIds: [] });

  if (config.autoAssignTeams && teamsToUse.length > 0) {
    setTimeout(() => {
      assignTeamsToTournament(structureWithRefs, teamsToUse, true);
    }, TOURNAMENT_GENERATION_STATE_DELAY);
  }

  setShowTournamentModal(false);
  addNotification(i18n.t('ui:notification.designer.tournamentGenerated'), 'success', i18n.t('ui:notification.designer.titleGenerationSuccess'));

  trackGenerationEvents(config, gamedayId, teamsToUse);
}

export function useDesignerController(
  gamedayId: string | undefined,
  flowState: UseFlowStateReturn,
  onMetadataHighlight?: () => void,
  expertMode: boolean = false
) {
  const { t } = useTypedTranslation(['ui']);
  const [isLoading, setIsLoading] = useState(false);
  const [showTournamentModal, setShowTournamentModal] = useState(false);
  const [highlightedElement, setHighlightedElement] = useState<HighlightedElement | null>(null);
  const [expandedFieldIds, setExpandedFieldIds] = useState<Set<string>>(new Set());
  const [expandedStageIds, setExpandedStageIds] = useState<Set<string>>(new Set());
  const [notifications, setNotifications] = useState<Notification[]>([]);

  // Stable references to flowState methods to avoid stale closures without triggering re-renders of handlers
  const flowStateRef = useRef(flowState);
  useEffect(() => {
    flowStateRef.current = flowState;
  }, [flowState]);

  const loadData = useCallback(async () => {
    if (!gamedayId) return;
    setIsLoading(true);
    try {
      const state = await gamedayApi.getDesignerState(parseInt(gamedayId));
      if (state && state.state_data) {
        let stateData = state.state_data;
        const status = stateData.metadata?.status;
        if (status && status !== 'DRAFT') {
          try {
            const games = await gamedayApi.getGamedayGames(parseInt(gamedayId));
            stateData = mergeStoredGameResults(stateData, games);
          } catch {
            // Keep the canvas usable when the results read fails.
          }
        }
        flowStateRef.current?.importState(stateData);
      }
    } finally {
      setIsLoading(false);
    }
  }, [gamedayId]);

  const saveData = useCallback(async (state: FlowState) => {
    if (!gamedayId) return;
    try {
      await gamedayApi.updateDesignerState(parseInt(gamedayId), state);
    } catch (error) {
      console.error('Failed to save designer state', error);
      // Rethrow (not boolean): audited all 3 production callers in
      // ListDesignerApp — autosave try/catch + queued .catch, beforeunload
      // .catch(()=>{}), handleGenerateSwiss try/catch — all handle rejection,
      // so no unhandled-rejection risk and the abort-on-save-failure path
      // stays reachable.
      throw error;
    }
  }, [gamedayId]);

  // Validate the current flowchart.
  // Swiss-aware: games in ungenerated Swiss rounds (round >
  // swiss.completedRounds.length) are placeholders without teams by design
  // and skip team-connection blocking errors.
  const validation = useFlowValidation(
    flowState?.nodes || [],
    flowState?.edges || [],
    flowState?.globalTeams || [],
    flowState?.globalTeamGroups || [],
    flowState?.metadata || {} as GamedayMetadata,
    flowState?.swiss?.completedRounds?.length
  );

  // Expert-mode-only progression simulation — a deliberately SEPARATE value
  // from `validation` above (never merged into it), so its findings are
  // structurally unable to affect save/export gating. Only computes when
  // `expertMode` is true (see `useProgressionInspection.ts`).
  const progression = useProgressionInspection(
    expertMode,
    flowState?.nodes || [],
    flowState?.edges || [],
    flowState?.globalTeams || []
  );

  const addNotification = useCallback((message: string, type: NotificationType = 'info', title?: string, undoAction?: () => void, duration?: number) => {
    const id = uuidv4();
    setNotifications((prev) => [
      ...prev,
      { id, message, type, title, show: true, undoAction, duration }
    ]);
  }, []);

  const dismissNotification = useCallback((id: string) => {
    setNotifications((prev) => prev.map(n => n.id === id ? { ...n, show: false } : n));
    setTimeout(() => {
      setNotifications((prev) => prev.filter(n => n.id !== id));
    }, 300);
  }, []);

  const expandField = useCallback((fieldId: string) => {
    setExpandedFieldIds((prev) => new Set([...prev, fieldId]));
  }, []);

  const expandStage = useCallback((stageId: string) => {
    setExpandedStageIds((prev) => new Set([...prev, stageId]));
  }, []);

  const handleHighlightElement = useCallback(
    async (id: string, type: HighlightedElement['type']) => {
      if (type === 'metadata' && onMetadataHighlight) {
        onMetadataHighlight();
      }
      setHighlightedElement({ id, type });
      await scrollToElementWithExpansion(id, type, flowStateRef.current?.nodes || [], expandField, expandStage, true);
      setTimeout(() => {
        setHighlightedElement(null);
      }, HIGHLIGHT_AUTO_CLEAR_DELAY);
    },
    [expandField, expandStage, onMetadataHighlight]
  );

  const handleDynamicReferenceClick = useCallback(
    (sourceGameId: string) => {
      handleHighlightElement(sourceGameId, 'game');
    },
    [handleHighlightElement]
  );

  const handleImport = useCallback(
    (json: unknown, importSource: 'file' | 'clipboard' = 'file') => {
      const errors = validateScheduleJson(json);
      if (errors.length > 0) {
        addNotification(t('ui:notification.designer.invalidJson', { errors: errors.join(', ') }), 'danger', t('ui:notification.designer.titleImportError'));
        return;
      }

      const result = importFromScheduleJson(json);
      if (!result.success || !result.state) {
        addNotification(t('ui:notification.designer.importFailed', { errors: result.errors.join(', ') }), 'danger', t('ui:notification.designer.titleImportError'));
        return;
      }

      flowStateRef.current?.importState(result.state);
      addNotification(t('ui:notification.designer.importSuccess'), 'success', t('ui:notification.designer.titleImportSuccess'));

      // Track import event
      trackEvent('import_executed', {
        gameday_id: gamedayId,
        import_source: importSource,
      });
    },
    [addNotification, gamedayId, t]
  );

  const handleExport = useCallback(() => {
    const state = flowStateRef.current?.exportState();
    const errors = validateForExport(state);
    if (errors.length > 0) {
      addNotification(
        t('ui:notification.designer.exportIncomplete', { count: errors.length }),
        'warning',
        t('ui:notification.designer.titleExport')
      );
    }
    downloadFlowchartAsJson(state);
    addNotification(t('ui:notification.designer.exportSuccess'), 'success', t('ui:notification.designer.titleExportSuccess'));

    // Track export event
    trackEvent('export_executed', {
      gameday_id: gamedayId,
      export_format: 'json',
    });
  }, [addNotification, gamedayId, t]);

  const handleSaveTemplate = useCallback(async (name: string, description: string, sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL') => {
    const currentState = flowStateRef.current?.exportState();
    if (!currentState) return;

    const genericTemplate = genericizeFlowState(currentState, name, description, sharing);

    try {
      await gamedayApi.saveTemplate({
        ...genericTemplate,
        // R3-8: the template belongs to the gameday's league, so the league
        // admin's template.share applies to it.
        gameday_id: gamedayId ? Number(gamedayId) : undefined,
      });
      addNotification(t('ui:notification.designer.templateSaved'), 'success', t('ui:notification.designer.titleTemplateSaved'));

      // Track template save event
      trackEvent('template_saved', {
        template_name: name,
        sharing_scope: sharing,
        gameday_id: gamedayId,
      });
    } catch (error: unknown) {
      console.error('Failed to save template', error);
      throw error;
    }
  }, [addNotification, gamedayId, t]);

  const assignTeamsToTournament = useCallback(
    (structure: TournamentStructure, teams: GlobalTeam[], clearExisting: boolean = false) => {
      const operations = assignTeamsToTournamentGames(structure, teams);
      // One 'add_edges' operation per placement stage: only the first may clear,
      // or a later stage would remove the edges of the one before.
      let clearEdges = clearExisting;
      operations.forEach((op) => {
        if (op.type === 'assign_team') {
          flowStateRef.current?.assignTeamToGame(op.gameId, op.teamId, op.slot);
        } else if (op.type === 'add_edges') {
          flowStateRef.current?.addBulkGameToGameEdges(op.edges, clearEdges);
          clearEdges = false;
        }
      });
    },
    []
  );

  const handleGenerateTournament = useCallback(
    async (config: GenerationConfig) => {
      try {
        const fs = flowStateRef.current;
        if (!fs) return;

        const teamsToUse = resolveTeamsToUse(config, fs.globalTeams);

        if (config.customTemplate) {
          await applyCustomTemplate(fs, config, teamsToUse, addNotification, setShowTournamentModal);
          return;
        }

        applyBuiltinTemplate(
          fs,
          config,
          teamsToUse,
          addNotification,
          setShowTournamentModal,
          assignTeamsToTournament,
          gamedayId
        );
      } catch (error) {
        console.error('Failed to generate tournament:', error);
        addNotification(t('ui:notification.designer.generateFailed'), 'danger', t('ui:notification.designer.titleGenerationError'));
      }
    },
    [addNotification, assignTeamsToTournament, gamedayId, t]
  );

  const handleSwapTeams = useCallback(
    (gameId: string) => {
      const fs = flowStateRef.current;
      const game = (fs?.nodes || []).find((n) => n.id === gameId);
      if (!game || game.type !== 'game') return;

      const { homeTeamId, awayTeamId, homeTeamDynamic, awayTeamDynamic } = game.data;
      fs?.updateNode(gameId, {
        homeTeamId: awayTeamId,
        awayTeamId: homeTeamId,
        homeTeamDynamic: awayTeamDynamic,
        awayTeamDynamic: homeTeamDynamic,
      });
    },
    []
  );

  const handleMoveGame = useCallback(
    (gameId: string, targetStageId: string) => {
      const fs = flowStateRef.current;
      if (!fs) return;

      const success = fs.moveNodeToStage(gameId, targetStageId);
      if (success) {
        const targetStage = fs.nodes.find(
          (n) => n.id === targetStageId && n.type === 'stage'
        );
        const stageName = targetStage && targetStage.type === 'stage' ? targetStage.data.name : '';
        addNotification(t('ui:notification.designer.gameMoved', { stage: stageName }), 'success', t('ui:notification.designer.titleMoveGame'));

        trackEvent('game_moved', {
          gameday_id: gamedayId,
          game_id: gameId,
          target_stage_id: targetStageId,
        });
      } else {
        addNotification(t('ui:notification.designer.gameMoveFailed'), 'warning', t('ui:notification.designer.titleMoveGame'));
      }
    },
    [addNotification, gamedayId, t]
  );

  const canExport = useMemo(() => {
    return (flowState?.nodes || []).some((n) => n.type === 'game') && getFieldNodes(flowState?.nodes || []).length > 0;
  }, [flowState?.nodes]);

  const uiInternal = useMemo(() => ({
    highlightedElement,
    expandedFieldIds,
    expandedStageIds,
    showTournamentModal,
    canExport,
    hasData: (flowState?.nodes?.length ?? 0) > 0 || (flowState?.globalTeams?.length ?? 0) > 0,
    saveTrigger: flowState?.saveTrigger,
    isLoading,
    notifications,
    selectedNodeId: flowState?.selection?.nodeIds?.[0] ?? null,
    highlightedSourceGameId: highlightedElement?.type === 'game' ? highlightedElement.id : null,
  }), [highlightedElement, expandedFieldIds, expandedStageIds, showTournamentModal, canExport, flowState?.nodes?.length, flowState?.globalTeams?.length, flowState?.saveTrigger, isLoading, notifications, flowState?.selection]);

  const handleUpdateNode = useCallback((id: string, data: Record<string, unknown>) => {
    if (!gamedayId) return;

    const currentNode = flowStateRef.current?.nodes.find(n => n.id === id);

    // Update the node
    flowStateRef.current?.updateNode(id, data);

    // Determine edit type based on node type
    let editType = 'node_updated';
    if (currentNode?.type === 'game') {
      editType = 'game_modified';
    } else if (currentNode?.type === 'stage') {
      editType = 'stage_modified';
    } else if (currentNode?.type === 'field') {
      editType = 'field_modified';
    }

    // Track the edit event
    trackEvent('gameday_edited', {
      gameday_id: gamedayId,
      edit_type: editType,
      element_id: id,
    });
  }, [gamedayId]);

  const handleClearAll = useCallback(async () => {
    const fs = flowStateRef.current;
    if (!fs) return;
    // Swiss gameday: reset the tournament on the backend FIRST so a fresh
    // setup can run afterwards. A failed reset aborts — nothing is cleared.
    const hadSwiss = fs.exportState().swiss !== undefined;
    if (hadSwiss && gamedayId) {
      try {
        await designerApi.resetSwissTournament(parseInt(gamedayId));
      } catch {
        addNotification(t('ui:notification.designer.swissResetFailed'), 'danger', t('ui:notification.designer.titleError'));
        return;
      }
    }
    fs.clearAll();
    if (hadSwiss) {
      // Persist the cleared state explicitly (metadata preserved): the
      // debounced autosave would otherwise risk writing a stale pre-clear
      // snapshot back over the empty canvas.
      try {
        await saveData({
          ...fs.exportState(),
          nodes: [],
          edges: [],
          globalTeams: [],
          globalTeamGroups: [],
          swiss: undefined,
        });
      } catch {
        addNotification(t('ui:notification.designer.clearFailed'), 'danger', t('ui:notification.designer.titleError'));
      }
    }
  }, [gamedayId, saveData, addNotification, t]);

  const handlersInternal = useMemo(() => ({
    loadData,
    saveData,
    expandField,
    expandStage,
    handleHighlightElement,
    handleDynamicReferenceClick,
    handleImport,
    handleExport,
    handleSaveTemplate,
    handleClearAll,
    handleUpdateMetadata: (data: Partial<GamedayMetadata>) => flowStateRef.current?.updateMetadata(data),
    handleUpdateNode,
    handleUpdateGlobalTeam: (id: string, data: Record<string, unknown>) => flowStateRef.current?.updateGlobalTeam(id, data),
    handleDeleteGlobalTeam: (id: string) => flowStateRef.current?.deleteGlobalTeam(id),
    handleReplaceGlobalTeam: (oldId: string, newTeamData: { id: number; text: string }) => flowStateRef.current?.replaceGlobalTeam(oldId, newTeamData),
    handleReorderGlobalTeam: (id: string, direction: 'up' | 'down') => flowStateRef.current?.reorderGlobalTeam(id, direction),
    handleUpdateGlobalTeamGroup: (id: string, data: Partial<Omit<GlobalTeamGroup, 'id'>>) => flowStateRef.current?.updateGlobalTeamGroup(id, data),
    handleDeleteGlobalTeamGroup: (id: string) => flowStateRef.current?.deleteGlobalTeamGroup(id),
    handleReorderGlobalTeamGroup: (id: string, direction: 'up' | 'down') => flowStateRef.current?.reorderGlobalTeamGroup(id, direction),
    handleAssignTeam: (gameId: string, teamId: string, slot: 'home' | 'away') => flowStateRef.current?.assignTeamToGame(gameId, teamId, slot),
    handleConnectTeam: (team: { id: number; text: string }, groupId: string) => {
      flowStateRef.current?.addGlobalTeam(team.text, groupId, team.id);
    },
    handleSwapTeams,
    handleMoveGame,
    handleDeleteNode: (id: string) => flowStateRef.current?.deleteNode(id),
    handleSelectNode: (id: string | null) => flowStateRef.current?.selectNode(id),
    handleGenerateTournament,
    showTournamentModal,
    setShowTournamentModal: (show: boolean) => setShowTournamentModal(show),
    handleAddGlobalTeam: (groupId: string) => {
      flowStateRef.current?.addGlobalTeam(undefined, groupId);
      // Track global team added event
      const teamName = flowStateRef.current?.globalTeams?.[flowStateRef.current.globalTeams.length - 1]?.label || 'New Team';
      trackEvent('global_team_added', {
        gameday_id: gamedayId,
        team_name: teamName,
      });
    },
    handleAddOfficialsGroup: () => {
      flowStateRef.current?.addOfficialsGroup();
      // Track officials group added event
      const officialGroups = flowStateRef.current?.globalTeamGroups?.filter(g => g.id === 'group-officials') || [];
      const groupName = officialGroups.length > 0
        ? `Officials Group ${officialGroups.length}`
        : 'Officials Group 1';
      trackEvent('officials_group_added', {
        gameday_id: gamedayId,
        group_name: groupName,
      });
    },
    handleAddGlobalTeamGroup: () => flowStateRef.current?.addGlobalTeamGroup(),
    handleAddFieldContainer: () => flowStateRef.current?.addFieldNode({}, true),
    handleAddStage: (fieldId: string) => flowStateRef.current?.addStageNode(fieldId),
    dismissNotification,
    addNotification,
    onMetadataHighlight,
    handleRemoveEdgeFromSlot: (gameId: string, slot: 'home' | 'away') => flowStateRef.current?.removeEdgeFromSlot(gameId, slot),
    handleUpdateGameSlot: (stageId: string) => flowStateRef.current?.addGameNodeInStage(stageId),
    handleAddGameToGameEdge: (sourceGameId: string, outputType: 'winner' | 'loser', targetGameId: string, targetSlot: 'home' | 'away') =>
      flowStateRef.current?.addGameToGameEdge(sourceGameId, outputType, targetGameId, targetSlot),
    handleAddStageToGameEdge: (sourceStageId: string, sourceRank: number, targetGameId: string, targetSlot: 'home' | 'away', sourceGroup?: string) =>
      flowStateRef.current?.addStageToGameEdge(sourceStageId, sourceRank, targetGameId, targetSlot, sourceGroup),
  }), [
    loadData, saveData, expandField, expandStage, handleHighlightElement,
    handleDynamicReferenceClick, handleImport, handleExport, handleSaveTemplate,
    handleClearAll, handleSwapTeams, handleMoveGame, handleGenerateTournament, showTournamentModal,
    dismissNotification, addNotification, onMetadataHighlight, handleUpdateNode, gamedayId
  ]);

  const memoizedState = useMemo(() => ({
    metadata: flowState?.metadata,
    nodes: flowState?.nodes || [],
    edges: flowState?.edges || [],
    globalTeams: flowState?.globalTeams || [],
    globalTeamGroups: flowState?.globalTeamGroups || [],
    validation,
    progression,
    notifications,
    updateMetadata: flowState?.updateMetadata,
    ui: uiInternal,
    canUndo: flowState?.canUndo,
    canRedo: flowState?.canRedo,
    undo: flowState?.undo,
    redo: flowState?.redo,
    stats: flowState?.stats,
    onMetadataHighlight,
  }), [
    flowState?.metadata, flowState?.nodes, flowState?.edges,
    flowState?.globalTeams, flowState?.globalTeamGroups, flowState?.canUndo,
    flowState?.canRedo, flowState?.undo, flowState?.redo, flowState?.stats,
    flowState?.updateMetadata,
    validation, progression, notifications, uiInternal, onMetadataHighlight
  ]);

  return useMemo(() => ({
    ...memoizedState,
    handlers: handlersInternal,
  }), [memoizedState, handlersInternal]);
}
