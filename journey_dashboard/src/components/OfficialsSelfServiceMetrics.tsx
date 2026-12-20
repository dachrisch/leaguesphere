import React, { useEffect, useState } from 'react';
import {
  OfficialsSelfServiceStatsResponse,
  OfficialsSelfServiceWindow,
  RoleSplit,
} from '../types';
import { fetchOfficialsSelfServiceStats } from '../utils/api';
import './OfficialsSelfServiceMetrics.css';

const DAYS_OPTIONS = ['7', '30', '90'];
const DAYS_LABELS: Record<string, string> = {
  '7': 'Last 7 Days',
  '30': 'Last 30 Days',
  '90': 'Last 90 Days',
};

const ACTION_LABELS: Record<string, string> = {
  login: 'Sign-in',
  claim: 'Claim',
  add_assignment: 'Add assignment',
  unassign: 'Staff unassign',
  dffl_clear: 'DFFL clear',
  external_add: 'External add',
  external_edit: 'External edit',
  external_delete: 'External delete',
};

const splitText = (split: RoleSplit) => `Self ${split.self} · On behalf ${split.on_behalf}`;

function hasActivity(stats: OfficialsSelfServiceWindow): boolean {
  const claims =
    stats.claims.unassigned.self +
    stats.claims.unassigned.on_behalf +
    stats.claims.mapped.self +
    stats.claims.mapped.on_behalf;
  const external =
    stats.external_games.added_rows.self +
    stats.external_games.added_rows.on_behalf +
    stats.external_games.edited.self +
    stats.external_games.edited.on_behalf +
    stats.external_games.deleted.self +
    stats.external_games.deleted.on_behalf;
  const blocked = Object.values(stats.blocked).some(
    (entry) => entry.blocked > 0 || entry.success > 0
  );
  return (
    stats.sign_ins.count > 0 ||
    stats.reach > 0 ||
    stats.active_self_service_officials > 0 ||
    claims > 0 ||
    stats.assignments_added.self + stats.assignments_added.on_behalf > 0 ||
    external > 0 ||
    stats.dffl_cleared.self + stats.dffl_cleared.on_behalf > 0 ||
    blocked
  );
}

const SplitRow: React.FC<{ label: string; split: RoleSplit }> = ({ label, split }) => (
  <div className="oss-split-row">
    <span className="oss-split-label">{label}</span>
    <span className="oss-split-value">{splitText(split)}</span>
  </div>
);

export const OfficialsSelfServiceMetrics: React.FC = () => {
  const [data, setData] = useState<OfficialsSelfServiceStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [activeTab, setActiveTab] = useState('30');

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const stats = await fetchOfficialsSelfServiceStats();
        if (!cancelled) {
          setData(stats);
        }
      } catch (err) {
        console.error('Failed to load officials self-service stats:', err);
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
      <section className="officials-selfservice">
        <h2 className="oss-title">Officials Self-Service</h2>
        <p>Loading officials self-service metrics...</p>
      </section>
    );
  }

  if (failed || !data) {
    return (
      <section className="officials-selfservice">
        <h2 className="oss-title">Officials Self-Service</h2>
        <p role="alert">Unable to load officials self-service metrics.</p>
      </section>
    );
  }

  const stats = data.windows[activeTab] ?? data.windows['30'] ?? data.windows['7'];
  if (!stats) {
    return (
      <section className="officials-selfservice">
        <h2 className="oss-title">Officials Self-Service</h2>
        <p>No officials self-service windows available.</p>
      </section>
    );
  }

  return (
    <section className="officials-selfservice">
      <h2 className="oss-title">Officials Self-Service</h2>
      <p className="oss-subtitle">
        Sign-ins, claims, assignments, external games and DFFL self-service for Season{' '}
        {data.season}.
      </p>

      <div className="oss-tabs" role="tablist" aria-label="Officials self-service window">
        {DAYS_OPTIONS.map((days) => (
          <button
            key={days}
            type="button"
            role="tab"
            className={`oss-tab ${activeTab === days ? 'active' : ''}`}
            aria-selected={activeTab === days}
            onClick={() => setActiveTab(days)}
          >
            {DAYS_LABELS[days]}
          </button>
        ))}
      </div>

      <div className="oss-gauges">
        <div className="oss-gauge" data-testid="gauge-eligible">
          <div className="oss-gauge-value">{data.eligible_officials}</div>
          <div className="oss-gauge-label">Eligible officials</div>
        </div>
        <div className="oss-gauge" data-testid="gauge-backlog">
          <div className="oss-gauge-value">{data.open_unassigned_rows}</div>
          <div className="oss-gauge-label">Open ? backlog</div>
        </div>
        <div className="oss-gauge" data-testid="gauge-activation">
          <div className="oss-gauge-value">{stats.activation_rate.toFixed(1)}%</div>
          <div className="oss-gauge-label">Activation rate</div>
        </div>
      </div>

      {!hasActivity(stats) ? (
        <p className="oss-empty" data-testid="officials-empty-state">
          No officials self-service activity recorded in this window yet. The backlog and
          eligible-official count above are available immediately; event metrics begin with
          the new instrumentation.
        </p>
      ) : (
        <>
          <div className="oss-grid">
            <div className="oss-card" data-testid="metric-sign-ins">
              <div className="oss-card-title">Sign-ins</div>
              <div className="oss-card-value">{stats.sign_ins.count}</div>
              <div className="oss-card-note">{stats.sign_ins.officials} officials</div>
            </div>
            <div className="oss-card" data-testid="metric-reach">
              <div className="oss-card-title">Reach</div>
              <div className="oss-card-value">{stats.reach}</div>
              <div className="oss-card-note">Successful sign-in or owner write</div>
            </div>
            <div className="oss-card" data-testid="metric-active">
              <div className="oss-card-title">Active self-service officials</div>
              <div className="oss-card-value">{stats.active_self_service_officials}</div>
              <div className="oss-card-note">At least one successful owner write</div>
            </div>
            <div className="oss-card" data-testid="metric-claims">
              <div className="oss-card-title">Claims</div>
              <SplitRow label="Unassigned" split={stats.claims.unassigned} />
              <SplitRow label="Mapped" split={stats.claims.mapped} />
            </div>
            <div className="oss-card" data-testid="metric-assignments-added">
              <div className="oss-card-title">Assignments added</div>
              <SplitRow label="Einsatz nachtragen" split={stats.assignments_added} />
            </div>
            <div className="oss-card" data-testid="metric-external-games">
              <div className="oss-card-title">External games</div>
              <SplitRow label="Added rows" split={stats.external_games.added_rows} />
              <SplitRow
                label="Multi-add submissions"
                split={stats.external_games.multi_add_submissions}
              />
              <SplitRow label="Edited" split={stats.external_games.edited} />
              <SplitRow label="Deleted" split={stats.external_games.deleted} />
            </div>
            <div className="oss-card" data-testid="metric-dffl-cleared">
              <div className="oss-card-title">DFFL assignments cleared</div>
              <SplitRow label="Entfernen" split={stats.dffl_cleared} />
            </div>
            <div className="oss-card" data-testid="metric-owner-share">
              <div className="oss-card-title">Owner-handled share</div>
              <div className="oss-card-value">
                {stats.owner_handled_share.toFixed(1)}%
              </div>
              <div className="oss-card-note">
                Reach → write conversion: {stats.reach_to_write_conversion.toFixed(1)}%
              </div>
            </div>
          </div>

          <div className="oss-panels">
            <div className="oss-panel" data-testid="metric-on-behalf-actions">
              <h3 className="oss-panel-title">On-behalf actions</h3>
              <ul className="oss-list">
                {Object.entries(stats.on_behalf_actions).map(([action, count]) => (
                  <li key={action}>
                    <span>{ACTION_LABELS[action] ?? action}</span>
                    <span>{count}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="oss-panel" data-testid="metric-blocked">
              <h3 className="oss-panel-title">Blocked attempts</h3>
              <ul className="oss-list">
                {Object.entries(stats.blocked).map(([action, entry]) => (
                  <li key={action} className="oss-blocked-row">
                    <div>
                      <strong>{ACTION_LABELS[action] ?? action}</strong>: {entry.success}{' '}
                      ok · {entry.blocked} blocked · {entry.rate.toFixed(1)}%
                    </div>
                    {Object.entries(entry.reasons).map(([reason, count]) => (
                      <div key={reason} className="oss-reason">
                        {reason}: {count}
                      </div>
                    ))}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </>
      )}
    </section>
  );
};
