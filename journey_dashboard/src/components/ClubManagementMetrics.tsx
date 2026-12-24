import React, { useEffect, useState } from 'react';

import { useTypedTranslation } from '../i18n/useTypedTranslation';
import type {
  ClubManagementStatsResponse,
  ClubManagementWindow,
} from '../types';
import { fetchClubManagementStats } from '../utils/api';
import './ClubManagementMetrics.css';

const DAYS_OPTIONS = ['7', '30', '90'];

const Stat: React.FC<{ label: string; value: string | number; testId: string }> = ({
  label,
  value,
  testId,
}) => (
  <div className="cm-stat" data-testid={testId}>
    <span className="cm-stat-label">{label}</span>
    <span className="cm-stat-value">{value}</span>
  </div>
);

const percent = (value: number): string => `${value.toFixed(1)}%`;

const hasActivity = (windowStats: ClubManagementWindow): boolean => {
  const activity = windowStats.activity;
  const funnel = windowStats.leave_rename;
  return (
    [
      activity.profile_updates,
      activity.team_created,
      activity.team_renamed,
      activity.team_moved,
      activity.referee_reassignments,
      activity.sg_membership_changes,
      funnel.submitted,
      funnel.decided,
    ].some((value) => value > 0) || funnel.pending > 0
  );
};

export const ClubManagementMetrics: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const [data, setData] = useState<ClubManagementStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [activeTab, setActiveTab] = useState('30');

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const stats = await fetchClubManagementStats();
        if (!cancelled) {
          setData(stats);
        }
      } catch (error) {
        console.error('Failed to load club management stats:', error);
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
      <section className="club-management" data-testid="club-management-loading">
        <h2 className="cm-title">{t('ui:clubManagement.title')}</h2>
        <p>{t('ui:clubManagement.loading')}</p>
      </section>
    );
  }

  if (failed || !data) {
    return (
      <section className="club-management" data-testid="club-management-error">
        <h2 className="cm-title">{t('ui:clubManagement.title')}</h2>
        <p role="alert">{t('ui:clubManagement.error')}</p>
      </section>
    );
  }

  const activeWindow = data.windows[activeTab] ?? Object.values(data.windows)[0];
  if (!activeWindow) {
    return (
      <section className="club-management" data-testid="club-management-no-windows">
        <h2 className="cm-title">{t('ui:clubManagement.title')}</h2>
        <p>{t('ui:clubManagement.noWindows')}</p>
      </section>
    );
  }

  const { clubs, teams, pending_backlog: backlog } = data;
  const { activity, leave_rename: funnel } = activeWindow;
  const notAvailable = t('ui:clubManagement.notAvailable');

  return (
    <section className="club-management" data-testid="club-management">
      <h2 className="cm-title">{t('ui:clubManagement.title')}</h2>
      <p className="cm-subtitle">{t('ui:clubManagement.subtitle')}</p>

      <div
        className="cm-tabs"
        role="tablist"
        aria-label={t('ui:clubManagement.windowTabs')}
      >
        {DAYS_OPTIONS.map((days) => (
          <button
            key={days}
            type="button"
            role="tab"
            className={`cm-tab ${activeTab === days ? 'active' : ''}`}
            aria-selected={activeTab === days}
            onClick={() => setActiveTab(days)}
          >
            {t(`ui:clubManagement.window.${days}`)}
          </button>
        ))}
      </div>

      <div className="cm-panels">
        <div className="cm-panel" data-testid="club-coverage">
          <h3 className="cm-panel-title">{t('ui:clubManagement.clubs.title')}</h3>
          <div className="cm-stats">
            <Stat label={t('ui:clubManagement.clubs.total')} value={clubs.total} testId="clubs-total" />
            <Stat label={t('ui:clubManagement.clubs.withTeams')} value={clubs.with_teams} testId="clubs-withTeams" />
            <Stat label={t('ui:clubManagement.clubs.withLogo')} value={clubs.with_logo} testId="clubs-withLogo" />
            <Stat label={t('ui:clubManagement.clubs.withContact')} value={clubs.with_contact} testId="clubs-withContact" />
            <Stat label={t('ui:clubManagement.clubs.withAddress')} value={clubs.with_address} testId="clubs-withAddress" />
            <Stat label={t('ui:clubManagement.clubs.withVenueAddress')} value={clubs.with_venue_address} testId="clubs-withVenueAddress" />
            <Stat label={t('ui:clubManagement.clubs.withCoordinates')} value={clubs.with_coordinates} testId="clubs-withCoordinates" />
            <Stat label={t('ui:clubManagement.clubs.missingVenue')} value={clubs.missing_venue} testId="clubs-missingVenue" />
            <Stat label={t('ui:clubManagement.clubs.missingCoordinates')} value={clubs.missing_coordinates} testId="clubs-missingCoordinates" />
          </div>
        </div>

        <div className="cm-panel" data-testid="club-teams">
          <h3 className="cm-panel-title">{t('ui:clubManagement.teams.title')}</h3>
          <div className="cm-stats">
            <Stat label={t('ui:clubManagement.teams.total')} value={teams.total} testId="teams-total" />
            <Stat label={t('ui:clubManagement.teams.withClub')} value={teams.with_club} testId="teams-withClub" />
            <Stat label={t('ui:clubManagement.teams.sg')} value={teams.sg} testId="teams-sg" />
            <Stat label={t('ui:clubManagement.teams.withoutSingleClub')} value={teams.without_single_club} testId="teams-withoutSingleClub" />
            <Stat label={t('ui:clubManagement.teams.withCategory')} value={teams.with_category} testId="teams-withCategory" />
            <Stat label={t('ui:clubManagement.teams.singleTeamClubs')} value={teams.single_team_clubs} testId="teams-singleTeamClubs" />
          </div>
        </div>

        <div className="cm-panel" data-testid="club-backlog">
          <h3 className="cm-panel-title">{t('ui:clubManagement.backlog.title')}</h3>
          <div className="cm-stats">
            <Stat label={t('ui:clubManagement.backlog.total')} value={backlog.total} testId="backlog-total" />
            <Stat label={t('ui:clubManagement.backlog.olderThan7Days')} value={backlog.older_than_7_days} testId="backlog-olderThan7Days" />
            <Stat label={t('ui:clubManagement.backlog.olderThan30Days')} value={backlog.older_than_30_days} testId="backlog-olderThan30Days" />
            <Stat
              label={t('ui:clubManagement.backlog.oldestDays')}
              value={backlog.oldest_days === null ? notAvailable : backlog.oldest_days}
              testId="backlog-oldestDays"
            />
          </div>
        </div>
      </div>

      {!hasActivity(activeWindow) ? (
        <p className="cm-empty" data-testid="club-management-empty">
          {t('ui:clubManagement.emptyActivity')}
        </p>
      ) : null}

      <div className="cm-panels">
        <div className="cm-panel" data-testid="club-activity">
          <h3 className="cm-panel-title">{t('ui:clubManagement.activity.title')}</h3>
          <div className="cm-stats">
            <Stat label={t('ui:clubManagement.activity.profileUpdates')} value={activity.profile_updates} testId="activity-profileUpdates" />
            <Stat label={t('ui:clubManagement.activity.teamCreated')} value={activity.team_created} testId="activity-teamCreated" />
            <Stat label={t('ui:clubManagement.activity.teamRenamed')} value={activity.team_renamed} testId="activity-teamRenamed" />
            <Stat label={t('ui:clubManagement.activity.teamMoved')} value={activity.team_moved} testId="activity-teamMoved" />
            <Stat label={t('ui:clubManagement.activity.refereeReassignments')} value={activity.referee_reassignments} testId="activity-refereeReassignments" />
            <Stat label={t('ui:clubManagement.activity.sgMembershipChanges')} value={activity.sg_membership_changes} testId="activity-sgMembershipChanges" />
          </div>
        </div>

        <div className="cm-panel" data-testid="club-leave-rename">
          <h3 className="cm-panel-title">{t('ui:clubManagement.leaveRename.title')}</h3>
          <div className="cm-stats">
            <Stat label={t('ui:clubManagement.leaveRename.submitted')} value={funnel.submitted} testId="lr-submitted" />
            <Stat label={t('ui:clubManagement.leaveRename.pending')} value={funnel.pending} testId="lr-pending" />
            <Stat label={t('ui:clubManagement.leaveRename.approved')} value={funnel.approved} testId="lr-approved" />
            <Stat label={t('ui:clubManagement.leaveRename.rejected')} value={funnel.rejected} testId="lr-rejected" />
            <Stat label={t('ui:clubManagement.leaveRename.decided')} value={funnel.decided} testId="lr-decided" />
            <Stat label={t('ui:clubManagement.leaveRename.approvalRate')} value={percent(funnel.approval_rate)} testId="lr-approvalRate" />
            <Stat
              label={t('ui:clubManagement.leaveRename.medianDecisionHours')}
              value={funnel.median_decision_hours === null ? notAvailable : funnel.median_decision_hours}
              testId="lr-median"
            />
            <Stat label={t('ui:clubManagement.leaveRename.withNewClub')} value={funnel.with_new_club} testId="lr-withNewClub" />
            <Stat label={t('ui:clubManagement.leaveRename.clubChanges')} value={funnel.club_changes} testId="lr-clubChanges" />
            <Stat label={t('ui:clubManagement.leaveRename.renames')} value={funnel.renames} testId="lr-renames" />
          </div>
        </div>
      </div>
    </section>
  );
};
