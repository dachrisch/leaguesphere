import React, { useEffect, useState } from 'react';

import { useTypedTranslation } from '../i18n/useTypedTranslation';
import type {
  RosterFunnelStats,
  RosterManagementStatsResponse,
  RosterManagementWindow,
} from '../types';
import { fetchRosterManagementStats } from '../utils/api';
import './RosterManagementMetrics.css';

const DAYS_OPTIONS = ['7', '30', '90'];

const REQUEST_KINDS = [
  ['pass_number', 'passNumber'],
  ['jersey_number', 'jerseyNumber'],
  ['markers', 'markers'],
] as const;

const Stat: React.FC<{ label: string; value: string | number; testId: string }> = ({
  label,
  value,
  testId,
}) => (
  <div className="rm-stat" data-testid={testId}>
    <span className="rm-stat-label">{label}</span>
    <span className="rm-stat-value">{value}</span>
  </div>
);

const percent = (value: number): string => `${value.toFixed(1)}%`;

const median = (value: number | null, notAvailable: string): string =>
  value === null ? notAvailable : String(value);

const emptyFunnel = (): RosterFunnelStats => ({
  pending: 0,
  approved: 0,
  rejected: 0,
  decided: 0,
  approval_rate: 0,
  median_decision_hours: null,
});

const FunnelStats: React.FC<{
  stats: RosterFunnelStats;
  labels: {
    submitted?: string;
    pending: string;
    approved: string;
    rejected: string;
    decided: string;
    approvalRate: string;
    medianDecisionHours: string;
  };
  notAvailable: string;
  testPrefix: string;
}> = ({ stats, labels, notAvailable, testPrefix }) => (
  <div className="rm-funnel">
    {labels.submitted ? (
      <Stat label={labels.submitted} value={stats.submitted ?? 0} testId={`${testPrefix}-submitted`} />
    ) : null}
    <Stat label={labels.pending} value={stats.pending} testId={`${testPrefix}-pending`} />
    <Stat label={labels.approved} value={stats.approved} testId={`${testPrefix}-approved`} />
    <Stat label={labels.rejected} value={stats.rejected} testId={`${testPrefix}-rejected`} />
    <Stat label={labels.decided} value={stats.decided} testId={`${testPrefix}-decided`} />
    <Stat label={labels.approvalRate} value={percent(stats.approval_rate)} testId={`${testPrefix}-approvalRate`} />
    <Stat
      label={labels.medianDecisionHours}
      value={median(stats.median_decision_hours, notAvailable)}
      testId={`${testPrefix}-median`}
    />
  </div>
);

const hasActivity = (windowStats: RosterManagementWindow): boolean => {
  const adoption = windowStats.adoption;
  return (
    [
      adoption.active_teams,
      adoption.roster_changes,
      adoption.transfers_decided,
      adoption.requests_decided,
      adoption.bans_recorded,
      adoption.season_carryovers,
      adoption.imports,
      windowStats.transfers.pending,
      windowStats.requests.pending,
      windowStats.bans.lifted,
      windowStats.sideline.selected_presences,
    ].some((value) => value > 0)
  );
};

export const RosterManagementMetrics: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const [data, setData] = useState<RosterManagementStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [activeTab, setActiveTab] = useState('30');

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const stats = await fetchRosterManagementStats();
        if (!cancelled) {
          setData(stats);
        }
      } catch (error) {
        console.error('Failed to load roster management stats:', error);
        if (!cancelled) {
          setFailed(true);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <section className="roster-management" data-testid="roster-loading">
        <h2 className="rm-title">{t('ui:rosterManagement.title')}</h2>
        <p>{t('ui:rosterManagement.loading')}</p>
      </section>
    );
  }

  if (failed || !data) {
    return (
      <section className="roster-management" data-testid="roster-error">
        <h2 className="rm-title">{t('ui:rosterManagement.title')}</h2>
        <p role="alert">{t('ui:rosterManagement.error')}</p>
      </section>
    );
  }

  const activeWindow = data.windows[activeTab] ?? Object.values(data.windows)[0];
  if (!activeWindow) {
    return (
      <section className="roster-management" data-testid="roster-no-windows">
        <h2 className="rm-title">{t('ui:rosterManagement.title')}</h2>
        <p>{t('ui:rosterManagement.noWindows')}</p>
      </section>
    );
  }

  const notAvailable = t('ui:rosterManagement.notAvailable');
  const transferLabels = {
    pending: t('ui:rosterManagement.transfers.pending'),
    approved: t('ui:rosterManagement.transfers.approved'),
    rejected: t('ui:rosterManagement.transfers.rejected'),
    decided: t('ui:rosterManagement.transfers.decided'),
    approvalRate: t('ui:rosterManagement.transfers.approvalRate'),
    medianDecisionHours: t('ui:rosterManagement.transfers.medianDecisionHours'),
  };
  const requestLabels = {
    submitted: t('ui:rosterManagement.requests.submitted'),
    pending: t('ui:rosterManagement.requests.pending'),
    approved: t('ui:rosterManagement.requests.approved'),
    rejected: t('ui:rosterManagement.requests.rejected'),
    decided: t('ui:rosterManagement.requests.decided'),
    approvalRate: t('ui:rosterManagement.requests.approvalRate'),
    medianDecisionHours: t('ui:rosterManagement.requests.medianDecisionHours'),
  };
  const readiness = data.readiness;
  const adoption = activeWindow.adoption;
  const bans = activeWindow.bans;
  const sideline = activeWindow.sideline;

  return (
    <section className="roster-management" data-testid="roster-management">
      <h2 className="rm-title">{t('ui:rosterManagement.title')}</h2>
      <p className="rm-subtitle">
        {data.season
          ? t('ui:rosterManagement.subtitle', { season: data.season })
          : t('ui:rosterManagement.subtitleNoSeason')}
      </p>

      <div
        className="rm-tabs"
        role="tablist"
        aria-label={t('ui:rosterManagement.windowTabs')}
      >
        {DAYS_OPTIONS.map((days) => (
          <button
            key={days}
            type="button"
            role="tab"
            className={`rm-tab ${activeTab === days ? 'active' : ''}`}
            aria-selected={activeTab === days}
            onClick={() => setActiveTab(days)}
          >
            {t(`ui:rosterManagement.window.${days}`)}
          </button>
        ))}
      </div>

      <div className="rm-panel" data-testid="roster-readiness">
        <h3 className="rm-panel-title">{t('ui:rosterManagement.readiness.title')}</h3>
        <div className="rm-stats">
          <Stat label={t('ui:rosterManagement.readiness.registeredTeams')} value={readiness.registered_teams} testId="readiness-registeredTeams" />
          <Stat label={t('ui:rosterManagement.readiness.teamsWithActivePlayers')} value={readiness.teams_with_active_players} testId="readiness-teamsWithActivePlayers" />
          <Stat label={t('ui:rosterManagement.readiness.playerCoverageRate')} value={percent(readiness.player_coverage_rate)} testId="readiness-playerCoverageRate" />
          <Stat label={t('ui:rosterManagement.readiness.activePlayerRows')} value={readiness.active_player_rows} testId="readiness-activePlayerRows" />
          <Stat label={t('ui:rosterManagement.readiness.sidelineEntries')} value={readiness.sideline_entries} testId="readiness-sidelineEntries" />
          <Stat label={t('ui:rosterManagement.readiness.teamsWithSidelineEntries')} value={readiness.teams_with_sideline_entries} testId="readiness-teamsWithSidelineEntries" />
          <Stat label={t('ui:rosterManagement.readiness.participatingTeams')} value={readiness.participating_teams} testId="readiness-participatingTeams" />
          <Stat label={t('ui:rosterManagement.readiness.teamsWithGamedaySelection')} value={readiness.teams_with_gameday_selection} testId="readiness-teamsWithGamedaySelection" />
          <Stat label={t('ui:rosterManagement.readiness.gamedaySelectionRate')} value={percent(readiness.gameday_selection_rate)} testId="readiness-gamedaySelectionRate" />
        </div>
      </div>

      {!hasActivity(activeWindow) ? (
        <p className="rm-empty" data-testid="roster-empty">
          {t('ui:rosterManagement.emptyActivity')}
        </p>
      ) : null}

      <div className="rm-panels">
        <div className="rm-panel" data-testid="roster-adoption">
          <h3 className="rm-panel-title">{t('ui:rosterManagement.adoption.title')}</h3>
          <div className="rm-stats">
            <Stat label={t('ui:rosterManagement.adoption.activeTeams')} value={adoption.active_teams} testId="adoption-activeTeams" />
            <Stat label={t('ui:rosterManagement.adoption.rosterChanges')} value={adoption.roster_changes} testId="adoption-rosterChanges" />
            <Stat label={t('ui:rosterManagement.adoption.transfersDecided')} value={adoption.transfers_decided} testId="adoption-transfersDecided" />
            <Stat label={t('ui:rosterManagement.adoption.transferApprovalRate')} value={percent(adoption.transfer_approval_rate)} testId="adoption-transferApprovalRate" />
            <Stat label={t('ui:rosterManagement.adoption.requestsDecided')} value={adoption.requests_decided} testId="adoption-requestsDecided" />
            <Stat label={t('ui:rosterManagement.adoption.requestApprovalRate')} value={percent(adoption.request_approval_rate)} testId="adoption-requestApprovalRate" />
            <Stat label={t('ui:rosterManagement.adoption.bansRecorded')} value={adoption.bans_recorded} testId="adoption-bansRecorded" />
            <Stat label={t('ui:rosterManagement.adoption.seasonCarryovers')} value={adoption.season_carryovers} testId="adoption-seasonCarryovers" />
            <Stat label={t('ui:rosterManagement.adoption.imports')} value={adoption.imports} testId="adoption-imports" />
          </div>
        </div>

        <div className="rm-panel" data-testid="roster-transfers">
          <h3 className="rm-panel-title">{t('ui:rosterManagement.transfers.title')}</h3>
          <FunnelStats stats={activeWindow.transfers} labels={transferLabels} notAvailable={notAvailable} testPrefix="transfers" />
        </div>

        <div className="rm-panel" data-testid="roster-requests">
          <h3 className="rm-panel-title">{t('ui:rosterManagement.requests.title')}</h3>
          <FunnelStats stats={activeWindow.requests} labels={requestLabels} notAvailable={notAvailable} testPrefix="requests" />
          <div className="rm-kinds">
            {REQUEST_KINDS.map(([kind, labelKey]) => {
              const kindStats = activeWindow.requests.by_kind?.[kind] ?? emptyFunnel();
              return (
                <div className="rm-kind" key={kind} data-testid={`request-kind-${kind}`}>
                  <h4 className="rm-kind-title">
                    {t(`ui:rosterManagement.requests.kinds.${labelKey}`)}
                  </h4>
                  <FunnelStats
                    stats={kindStats}
                    labels={requestLabels}
                    notAvailable={notAvailable}
                    testPrefix={`requests-${kind}`}
                  />
                </div>
              );
            })}
          </div>
        </div>

        <div className="rm-panel" data-testid="roster-bans">
          <h3 className="rm-panel-title">{t('ui:rosterManagement.bans.title')}</h3>
          <div className="rm-stats">
            <Stat label={t('ui:rosterManagement.bans.created')} value={bans.created} testId="bans-created" />
            <Stat label={t('ui:rosterManagement.bans.active')} value={bans.active} testId="bans-active" />
            <Stat label={t('ui:rosterManagement.bans.lifted')} value={bans.lifted} testId="bans-lifted" />
            <Stat label={t('ui:rosterManagement.bans.transferBans')} value={bans.transfer_bans} testId="bans-transferBans" />
          </div>
        </div>

        <div className="rm-panel" data-testid="roster-sideline">
          <h3 className="rm-panel-title">{t('ui:rosterManagement.sideline.title')}</h3>
          <div className="rm-stats">
            <Stat label={t('ui:rosterManagement.sideline.selectedPresences')} value={sideline.selected_presences} testId="sideline-selectedPresences" />
            <Stat label={t('ui:rosterManagement.sideline.gamedaysWithSideline')} value={sideline.gamedays_with_sideline} testId="sideline-gamedaysWithSideline" />
            <Stat label={t('ui:rosterManagement.sideline.gamedaysWithPasscheck')} value={sideline.gamedays_with_passcheck} testId="sideline-gamedaysWithPasscheck" />
            <Stat label={t('ui:rosterManagement.sideline.gamedayRate')} value={percent(sideline.gameday_rate)} testId="sideline-gamedayRate" />
          </div>
        </div>
      </div>

      <div className="rm-panel" data-testid="roster-leagues">
        <h3 className="rm-panel-title">{t('ui:rosterManagement.byLeague.title')}</h3>
        {activeWindow.by_league.length === 0 ? (
          <p>{t('ui:rosterManagement.byLeague.empty')}</p>
        ) : (
          <table className="rm-table">
            <thead>
              <tr>
                <th scope="col">{t('ui:rosterManagement.byLeague.league')}</th>
                <th scope="col">{t('ui:rosterManagement.byLeague.activeTeams')}</th>
                <th scope="col">{t('ui:rosterManagement.byLeague.rosterChanges')}</th>
                <th scope="col">{t('ui:rosterManagement.byLeague.transferApprovalRate')}</th>
                <th scope="col">{t('ui:rosterManagement.byLeague.requestApprovalRate')}</th>
              </tr>
            </thead>
            <tbody>
              {activeWindow.by_league.map((league) => (
                <tr key={league.league_id} data-testid={`roster-league-${league.league_id}`}>
                  <th scope="row">{league.league_name}</th>
                  <td>{league.adoption.active_teams}</td>
                  <td>{league.adoption.roster_changes}</td>
                  <td>{percent(league.adoption.transfer_approval_rate)}</td>
                  <td>{percent(league.adoption.request_approval_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
};
