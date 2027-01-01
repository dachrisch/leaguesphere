import React, { useEffect, useState } from 'react';
import { useTypedTranslation } from '../i18n/useTypedTranslation';
import {
  FlagFunRegistrationStatsResponse,
  FlagFunRegistrationWindow,
} from '../types';
import { fetchFlagFunRegistrationStats } from '../utils/api';
import './FlagFunMetrics.css';

const DAYS_OPTIONS = ['7', '30', '90'];

function hasActivity(stats: FlagFunRegistrationWindow): boolean {
  const events = stats.events;
  return (
    events.created + events.edited + events.withdrawn + events.blocked > 0 ||
    events.distinct_teams > 0 ||
    events.distinct_submitters > 0
  );
}

const StatRow: React.FC<{ label: string; value: string | number }> = ({
  label,
  value,
}) => (
  <div className="ffun-split-row">
    <span className="ffun-split-label">{label}</span>
    <span className="ffun-split-value">{value}</span>
  </div>
);

export const FlagFunMetrics: React.FC = () => {
  const { t } = useTypedTranslation(['ui']);
  const [data, setData] = useState<FlagFunRegistrationStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [activeTab, setActiveTab] = useState('30');

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const stats = await fetchFlagFunRegistrationStats();
        if (!cancelled) {
          setData(stats);
        }
      } catch (err) {
        console.error('Failed to load Flag & Fun registration stats:', err);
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
      <section className="flagfun-metrics">
        <h2 className="ffun-title">{t('ui:flagFun.title')}</h2>
        <p>{t('ui:flagFun.loading')}</p>
      </section>
    );
  }

  if (failed || !data) {
    return (
      <section className="flagfun-metrics">
        <h2 className="ffun-title">{t('ui:flagFun.title')}</h2>
        <p role="alert">{t('ui:flagFun.error')}</p>
      </section>
    );
  }

  const stats = data.windows[activeTab] ?? data.windows['30'] ?? data.windows['7'];
  if (!stats) {
    return (
      <section className="flagfun-metrics">
        <h2 className="ffun-title">{t('ui:flagFun.title')}</h2>
        <p>{t('ui:flagFun.noWindows')}</p>
      </section>
    );
  }

  const adoption = stats.adoption;
  const freeText = stats.free_text;
  const leadTime = stats.lead_time;

  return (
    <section className="flagfun-metrics" data-testid="flagfun-metrics">
      <h2 className="ffun-title">{t('ui:flagFun.title')}</h2>
      <p className="ffun-subtitle">{t('ui:flagFun.subtitle')}</p>

      <div
        className="ffun-tabs"
        role="tablist"
        aria-label={t('ui:flagFun.windowTabs')}
      >
        {DAYS_OPTIONS.map((days) => (
          <button
            key={days}
            type="button"
            role="tab"
            className={`ffun-tab ${activeTab === days ? 'active' : ''}`}
            aria-selected={activeTab === days}
            onClick={() => setActiveTab(days)}
          >
            {t(`ui:flagFun.window.${days}`)}
          </button>
        ))}
      </div>

      <div className="ffun-gauges">
        <div className="ffun-gauge" data-testid="flagfun-gauge-eligible">
          <div className="ffun-gauge-value">{data.eligible_teams}</div>
          <div className="ffun-gauge-label">{t('ui:flagFun.gauges.eligibleTeams')}</div>
        </div>
        <div className="ffun-gauge" data-testid="flagfun-gauge-adoption">
          <div className="ffun-gauge-value">{adoption.adoption_rate.toFixed(1)}%</div>
          <div className="ffun-gauge-label">{t('ui:flagFun.gauges.adoptionRate')}</div>
        </div>
        <div className="ffun-gauge" data-testid="flagfun-gauge-withdrawal">
          <div className="ffun-gauge-value">{stats.withdrawal_rate.toFixed(1)}%</div>
          <div className="ffun-gauge-label">
            {t('ui:flagFun.gauges.withdrawalRate')}
          </div>
        </div>
      </div>

      {!hasActivity(stats) ? (
        <p className="ffun-empty" data-testid="flagfun-empty-state">
          {t('ui:flagFun.empty')}
        </p>
      ) : (
        <>
          <div className="ffun-grid">
            <div className="ffun-card" data-testid="flagfun-metric-created">
              <div className="ffun-card-title">{t('ui:flagFun.cards.created.title')}</div>
              <div className="ffun-card-value">{stats.events.created}</div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.created.edited', { count: stats.events.edited })}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-withdrawn">
              <div className="ffun-card-title">{t('ui:flagFun.cards.withdrawn.title')}</div>
              <div className="ffun-card-value">{stats.events.withdrawn}</div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.withdrawn.note', { count: stats.events.created })}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-withdrawal-rate">
              <div className="ffun-card-title">
                {t('ui:flagFun.cards.withdrawalRate.title')}
              </div>
              <div className="ffun-card-value">
                {stats.withdrawal_rate.toFixed(1)}%
              </div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.withdrawalRate.note')}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-adoption">
              <div className="ffun-card-title">{t('ui:flagFun.cards.adoption.title')}</div>
              <div className="ffun-card-value">{adoption.teams_adopted}</div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.adoption.note', {
                  eligible: adoption.eligible_teams,
                  rate: `${adoption.adoption_rate.toFixed(1)}%`,
                })}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-name-quality">
              <div className="ffun-card-title">
                {t('ui:flagFun.cards.nameQuality.title')}
              </div>
              <StatRow
                label={t('ui:flagFun.cards.nameQuality.exactExisting')}
                value={stats.name_kinds.exact_existing}
              />
              <StatRow
                label={t('ui:flagFun.cards.nameQuality.variantExisting')}
                value={stats.name_kinds.variant_existing}
              />
              <StatRow
                label={t('ui:flagFun.cards.nameQuality.new')}
                value={stats.name_kinds.new}
              />
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.nameQuality.note', {
                  variantRate: `${stats.variant_rate.toFixed(1)}%`,
                  newRate: `${stats.new_rate.toFixed(1)}%`,
                })}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-free-text">
              <div className="ffun-card-title">
                {t('ui:flagFun.cards.freeText.title')}
              </div>
              <div className="ffun-card-value">
                {freeText.free_text_share.toFixed(1)}%
              </div>
              <StatRow
                label={t('ui:flagFun.cards.freeText.additionalTeams')}
                value={t('ui:flagFun.cards.freeText.knownFreeText', {
                  known: freeText.additional_teams_known,
                  freeText: freeText.additional_teams_free_text,
                })}
              />
              <StatRow
                label={t('ui:flagFun.cards.freeText.additionalReferees')}
                value={t('ui:flagFun.cards.freeText.knownFreeText', {
                  known: freeText.additional_referees_known,
                  freeText: freeText.additional_referees_free_text,
                })}
              />
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-lead-time">
              <div className="ffun-card-title">{t('ui:flagFun.cards.leadTime.title')}</div>
              <div className="ffun-card-value">
                {t('ui:flagFun.cards.leadTime.averageDays', {
                  days: leadTime.average_lead_days.toFixed(1),
                })}
              </div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.leadTime.median', {
                  median:
                    leadTime.median_lead_days === null
                      ? t('ui:flagFun.cards.leadTime.medianNa')
                      : t('ui:flagFun.cards.leadTime.daysValue', {
                          days: leadTime.median_lead_days.toFixed(1),
                        }),
                })}
              </div>
            </div>
            <div className="ffun-card" data-testid="flagfun-metric-blocked">
              <div className="ffun-card-title">{t('ui:flagFun.cards.blocked.title')}</div>
              <div className="ffun-card-value">{stats.events.blocked}</div>
              <div className="ffun-card-note">
                {t('ui:flagFun.cards.blocked.note', {
                  teams: stats.events.distinct_teams,
                  submitters: stats.events.distinct_submitters,
                })}
              </div>
            </div>
          </div>

          <div className="ffun-panel">
            <h3 className="ffun-panel-title">
              {t('ui:flagFun.associationTable.title')}
            </h3>
            <table className="ffun-table" data-testid="flagfun-association-table">
              <thead>
                <tr>
                  <th>{t('ui:flagFun.associationTable.association')}</th>
                  <th>{t('ui:flagFun.associationTable.created')}</th>
                  <th>{t('ui:flagFun.associationTable.edited')}</th>
                  <th>{t('ui:flagFun.associationTable.withdrawn')}</th>
                  <th>{t('ui:flagFun.associationTable.teams')}</th>
                  <th>{t('ui:flagFun.associationTable.withdrawalRate')}</th>
                </tr>
              </thead>
              <tbody>
                {stats.by_association.map((entry) => (
                  <tr key={entry.association_id}>
                    <td>
                      {entry.name}
                      {entry.abbr ? ` (${entry.abbr})` : ''}
                    </td>
                    <td>{entry.created}</td>
                    <td>{entry.edited}</td>
                    <td>{entry.withdrawn}</td>
                    <td>{entry.teams}</td>
                    <td>{entry.withdrawal_rate.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
};
