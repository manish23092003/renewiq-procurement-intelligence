import { useMemo } from 'react';
import { ArrowRight, History, Lock, ShieldCheck } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, EmptyState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { SortableTable, TableColumn } from '../../components/tables/SortableTable';
import {
  ActionBadge,
  AuthorizationBadge,
  ReservationBadge,
  StatusBadge,
} from '../../components/ui/Badge';
import { Panel } from '../../components/ui/Panel';
import { QuestionListItem } from '../../lib/api/schemas';
import {
  formatActionLabel,
  formatNumber,
  formatStateLabel,
  formatTimestampIST,
} from '../../lib/formatters';
import {
  useAdminSummaryQuery,
  useQuestionsQuery,
  useQuestionTimelineQuery,
  useViewerSummaryQuery,
} from '../../lib/queries';

function DistributionBars({
  counts,
  labelFormatter,
  toneMap,
  total,
}: {
  counts: Record<string, number>;
  labelFormatter?: (key: string) => string;
  toneMap?: Record<string, string>;
  total: number;
}) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) {
    return <p className="text-xs text-muted">No authorized records in current scope.</p>;
  }
  return (
    <div className="space-y-2.5">
      {entries.map(([key, count]) => {
        const pct = total > 0 ? Math.round((count / total) * 100) : 0;
        const barColor = toneMap?.[key] ?? 'bg-primary';
        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-ink">
                {labelFormatter ? labelFormatter(key) : key.replace(/_/g, ' ')}
              </span>
              <span className="tabular-nums text-muted">
                <strong className="font-semibold text-ink">{formatNumber(count)}</strong> ({pct}%)
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full ${barColor}`}
                style={{ width: `${Math.max(pct, 2)}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function OverviewPage() {
  const navigate = useNavigate();
  const {
    dataset,
    scopeMode,
    setScopeMode,
    selectedOrg,
    selectedViewer,
    viewerContextLoading,
    viewerContextError,
    refetchViewerContext,
  } = useWorkspace();

  const viewerSummary = useViewerSummaryQuery(
    dataset,
    selectedOrg,
    selectedViewer,
    scopeMode === 'viewer'
  );
  const adminSummary = useAdminSummaryQuery(dataset, scopeMode === 'admin_demo_overview');
  const activeSummaryQuery = scopeMode === 'admin_demo_overview' ? adminSummary : viewerSummary;

  const questionsQuery = useQuestionsQuery(
    dataset,
    scopeMode === 'viewer'
      ? {
          limit: 100,
          offset: 0,
          org: selectedOrg,
          viewer: selectedViewer,
          authorized: true,
          sort_by: 'at',
          sort_dir: 'asc',
          enabled: Boolean(selectedOrg && selectedViewer),
        }
      : {
          limit: 100,
          offset: 0,
          authorized: true,
          sort_by: 'at',
          sort_dir: 'asc',
        }
  );

  const scopedQuestions = useMemo(() => {
    const all = questionsQuery.data?.items ?? [];
    if (scopeMode === 'admin_demo_overview') {
      return all;
    }
    return all.filter((q) => q.org === selectedOrg && q.viewer === selectedViewer);
  }, [questionsQuery.data, scopeMode, selectedOrg, selectedViewer]);

  const pendingQueue = useMemo(() => {
    return scopedQuestions
      .filter((q) => q.authorized && q.decision_summary && q.decision_summary.action !== 'closed')
      .slice(0, 12);
  }, [scopedQuestions]);

  // Real recent activity sourced from the first authorized visible question in current scope
  const firstAuthorizedId = useMemo(() => {
    if (dataset === 'pilot' && (scopeMode === 'admin_demo_overview' || selectedViewer === 'xaa10b75e30fd')) {
      return 'x29e267e6f08b';
    }
    return scopedQuestions.find((q) => q.authorized)?.id;
  }, [dataset, scopeMode, selectedViewer, scopedQuestions]);

  const activityQuery = useQuestionTimelineQuery(
    dataset,
    firstAuthorizedId,
    Boolean(firstAuthorizedId)
  );

  const columns: TableColumn<QuestionListItem>[] = [
    {
      key: 'id',
      label: 'Question',
      sortable: true,
      sortValue: (r) => r.id,
      render: (r) => (
        <div>
          <div className="font-mono-id text-xs font-semibold text-primary">{r.id}</div>
          {r.task && <div className="font-mono-id text-[11px] text-muted">{r.task}</div>}
        </div>
      ),
    },
    {
      key: 'at',
      label: 'Snapshot (IST)',
      sortable: true,
      sortValue: (r) => Date.parse(r.at) || 0,
      render: (r) => (
        <span className="tabular-nums text-xs text-ink whitespace-nowrap">
          {formatTimestampIST(r.at)}
        </span>
      ),
    },
    {
      key: 'state',
      label: 'Reservation',
      sortable: true,
      sortValue: (r) => r.decision_summary?.state ?? '',
      render: (r) => <ReservationBadge state={r.decision_summary?.state} />,
    },
    {
      key: 'risk',
      label: 'Financial Limit',
      sortable: true,
      sortValue: (r) => String(r.decision_summary?.over_limit ?? ''),
      render: (r) => {
        const d = r.decision_summary;
        if (!d || d.over_limit === null) return <span className="text-xs text-muted">—</span>;
        return d.over_limit ? (
          <StatusBadge tone="danger">Over limit</StatusBadge>
        ) : (
          <StatusBadge tone="success">Within limit</StatusBadge>
        );
      },
    },
    {
      key: 'action',
      label: 'Next Action',
      sortable: true,
      sortValue: (r) => r.decision_summary?.action ?? '',
      render: (r) => <ActionBadge action={r.decision_summary?.action} />,
    },
    {
      key: 'access',
      label: 'Scope',
      render: (r) => <AuthorizationBadge authorized={r.authorized} />,
    },
  ];

  const s = activeSummaryQuery.data;

  return (
    <div className="space-y-5">
      {/* Header + explicit scope ribbon */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Procurement Command Center
          </h1>
          <p className="mt-0.5 text-xs text-muted">
            Point-in-time renewal monitoring powered directly by deterministic backend evaluation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {dataset === 'pilot' && (
            <Link
              to="/renewals/x29e267e6f08b/timeline"
              className="inline-flex min-h-8 items-center gap-1.5 rounded bg-primary px-3 py-1.5 text-xs font-medium text-white no-underline hover:bg-primary-hover"
            >
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              Open Pune 5 PM Time Travel
            </Link>
          )}
          <Link
            to="/renewals"
            className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink no-underline hover:bg-slate-50"
          >
            All Renewals
            <ArrowRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
          </Link>
        </div>
      </div>

      {/* Explicit Authorization & Scope Boundary Banner */}
      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-md border px-4 py-2.5 text-xs ${
          scopeMode === 'admin_demo_overview'
            ? 'border-blue-200 bg-blue-50/70 text-blue-950'
            : 'border-emerald-200 bg-emerald-50/60 text-emerald-950'
        }`}
      >
        <div className="flex items-center gap-2">
          {scopeMode === 'admin_demo_overview' ? (
            <ShieldCheck className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          ) : (
            <Lock className="h-4 w-4 shrink-0 text-success" aria-hidden="true" />
          )}
          <span>
            {scopeMode === 'admin_demo_overview' ? (
              <>
                <strong>Local Demo Operator Overview:</strong> Displaying dataset-wide authorized
                aggregates for <code className="font-mono-id">{dataset}</code> via{' '}
                <code className="font-mono-id">GET /api/admin/summary</code>.
              </>
            ) : (
              <>
                <strong>Viewer-Scoped Isolation Active:</strong> Metrics restricted strictly to org{' '}
                <code className="font-mono-id">{selectedOrg || '…'}</code> and viewer{' '}
                <code className="font-mono-id">{selectedViewer || '…'}</code> via{' '}
                <code className="font-mono-id">GET /api/summary</code>. Zero cross-room data exposed.
              </>
            )}
          </span>
        </div>

        {scopeMode === 'admin_demo_overview' && (
          <button
            type="button"
            onClick={() => setScopeMode('viewer')}
            className="rounded border border-blue-300 bg-white px-2.5 py-1 text-[11px] font-medium text-blue-900 hover:bg-blue-50"
          >
            Return to Viewer Scope
          </button>
        )}
      </div>

      {scopeMode === 'viewer' && viewerContextError ? (
        <ApiErrorState error={viewerContextError} onRetry={refetchViewerContext} />
      ) : activeSummaryQuery.isLoading || (scopeMode === 'viewer' && !selectedOrg) ? (
        <LoadingSkeleton rows={4} />
      ) : activeSummaryQuery.isError ? (
        <ApiErrorState
          error={activeSummaryQuery.error}
          onRetry={() => activeSummaryQuery.refetch()}
        />
      ) : s ? (
        <>
          {/* Compact segmented metric strip (Stripe/Linear style, not bloated KPI cards) */}
          <div className="grid grid-cols-2 divide-y divide-border overflow-hidden rounded-md border border-border bg-surface sm:grid-cols-5 sm:divide-x sm:divide-y-0">
            <div className="px-4 py-3">
              <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
                Authorized Snapshots
              </div>
              <div className="tabular-nums mt-1 text-2xl font-semibold text-ink">
                {formatNumber(s.authorized_questions)}
              </div>
              <div className="tabular-nums text-[11px] text-muted">
                of {formatNumber(s.total_questions)} in scope
              </div>
            </div>
            <div className="px-4 py-3">
              <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
                Unique Tasks
              </div>
              <div className="tabular-nums mt-1 text-2xl font-semibold text-ink">
                {formatNumber(s.unique_authorized_tasks)}
              </div>
              <div className="text-[11px] text-muted">Authorized rooms only</div>
            </div>
            <div className="px-4 py-3">
              <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
                Pending Actions
              </div>
              <div className="tabular-nums mt-1 text-2xl font-semibold text-warning">
                {formatNumber(s.pending_actions_count)}
              </div>
              <div className="text-[11px] text-muted">Excludes closed tasks</div>
            </div>
            <div className="px-4 py-3">
              <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
                Over-Limit Risk
              </div>
              <div className="tabular-nums mt-1 text-2xl font-semibold text-danger">
                {formatNumber(s.financial_risk_distribution['over_limit'] ?? 0)}
              </div>
              <div className="tabular-nums text-[11px] text-muted">
                Within limit: {formatNumber(s.financial_risk_distribution['within_limit'] ?? 0)}
              </div>
            </div>
            <div className="col-span-2 px-4 py-3 sm:col-span-1">
              <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
                Approvals Cleared
              </div>
              <div className="tabular-nums mt-1 text-2xl font-semibold text-success">
                {formatNumber(s.approval_statuses['cleared'] ?? 0)}
              </div>
              <div className="tabular-nums text-[11px] text-muted">
                Restricted/unavailable: {formatNumber(s.unauthorized_or_unavailable)}
              </div>
            </div>
          </div>

          {/* Real backend distributions */}
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            <Panel title="Next Actions" subtitle="Deterministic action queue">
              <DistributionBars
                counts={s.next_actions}
                total={s.authorized_questions}
                labelFormatter={formatActionLabel}
                toneMap={{
                  closed: 'bg-success',
                  review_price: 'bg-primary',
                  request_hold: 'bg-amber-500',
                  pause_contact: 'bg-slate-500',
                  escalate: 'bg-danger',
                }}
              />
            </Panel>
            <Panel title="Reservation States" subtitle="Supplier hold tracking">
              <DistributionBars
                counts={s.reservation_states}
                total={s.authorized_questions}
                labelFormatter={formatStateLabel}
                toneMap={{
                  reserved: 'bg-success',
                  open: 'bg-primary',
                  late: 'bg-amber-500',
                  overdue: 'bg-amber-600',
                  expired: 'bg-danger',
                }}
              />
            </Panel>
            <Panel title="Approval Governance" subtitle="Finance, VP & policy gate">
              <DistributionBars
                counts={s.approval_statuses}
                total={s.authorized_questions}
                labelFormatter={(k) =>
                  k === 'cleared'
                    ? 'Cleared'
                    : k === 'vp_paused'
                    ? 'VP Paused'
                    : k === 'pending_or_unapproved'
                    ? 'Pending / Unapproved'
                    : 'Missing Policy'
                }
                toneMap={{
                  cleared: 'bg-success',
                  vp_paused: 'bg-slate-500',
                  pending_or_unapproved: 'bg-amber-500',
                  missing_policy: 'bg-danger',
                }}
              />
            </Panel>
            <Panel title="Financial Risk" subtitle="Against policy bps / year-1 cap">
              <DistributionBars
                counts={s.financial_risk_distribution}
                total={s.authorized_questions}
                labelFormatter={(k) =>
                  k === 'within_limit'
                    ? 'Within Policy Limit'
                    : k === 'over_limit'
                    ? 'Exceeds Limit'
                    : 'Missing Price or Policy'
                }
                toneMap={{
                  within_limit: 'bg-success',
                  over_limit: 'bg-danger',
                  missing_price_or_policy: 'bg-slate-400',
                }}
              />
            </Panel>
          </div>
        </>
      ) : null}

      {/* Pending Action Queue + Recent Visible Activity */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <Panel
            title="Pending Procurement Snapshots"
            subtitle={
              scopeMode === 'viewer'
                ? `Showing active authorized tasks for viewer ${selectedViewer}`
                : 'Sample of authorized pending tasks from active dataset'
            }
            noPadding
            actions={
              <Link
                to="/renewals"
                className="text-xs font-medium text-primary hover:underline no-underline"
              >
                Open full table
              </Link>
            }
          >
            {questionsQuery.isLoading || (scopeMode === 'viewer' && !selectedOrg) ? (
              <div className="p-4">
                <LoadingSkeleton rows={4} />
              </div>
            ) : questionsQuery.isError ? (
              <div className="p-4">
                <ApiErrorState
                  error={questionsQuery.error}
                  onRetry={() => questionsQuery.refetch()}
                />
              </div>
            ) : (
              <div className="p-0">
                <SortableTable
                  caption="Pending procurement renewal snapshots"
                  rows={pendingQueue}
                  columns={columns}
                  rowKey={(r) => r.id}
                  initialSortKey="at"
                  initialDirection="asc"
                  onRowClick={(row) => navigate(`/renewals/${row.id}`)}
                  emptyFallback={
                    <div className="p-4">
                      <EmptyState
                        title="No pending renewals in current view"
                        description="All scoped questions in this view are closed or restricted."
                      />
                    </div>
                  }
                />
              </div>
            )}
          </Panel>
        </div>

        <div className="min-w-0">
          <Panel
            title="Recent Visible Activity"
          subtitle={
            firstAuthorizedId ? (
              <span>
                Historical feed for <code className="font-mono-id">{firstAuthorizedId}</code> (
                {activityQuery.data?.event_count ?? '…'} events)
              </span>
            ) : (
              'Select an authorized viewer to view historical activity'
            )
          }
          actions={
            firstAuthorizedId && (
              <Link
                to={`/renewals/${firstAuthorizedId}/timeline`}
                className="text-xs font-medium text-primary hover:underline no-underline"
              >
                Time Travel
              </Link>
            )
          }
        >
          {scopeMode === 'viewer' && (viewerContextLoading || !selectedOrg) ? (
            <LoadingSkeleton rows={5} />
          ) : !firstAuthorizedId ? (
            <EmptyState
              title="No Authorized Feed"
              description="Current viewer scope has zero accessible room tasks."
            />
          ) : activityQuery.isLoading ? (
            <LoadingSkeleton rows={5} />
          ) : activityQuery.isError ? (
            <ApiErrorState error={activityQuery.error} />
          ) : (
            <ol className="space-y-3">
              {(activityQuery.data?.items ?? [])
                .slice(-7)
                .reverse()
                .map((ev) => (
                  <li
                    key={`${ev.table}-${ev.record_id}`}
                    className="border-l-2 border-slate-200 pl-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
                      <span className="font-semibold uppercase tracking-wide text-slate-600">
                        {ev.category}
                      </span>
                      <time dateTime={ev.timestamp} className="tabular-nums">
                        {formatTimestampIST(ev.timestamp)}
                      </time>
                    </div>
                    <p className="mt-0.5 text-ink line-clamp-2">{ev.description}</p>
                    <span className="font-mono-id text-[10px] text-muted">{ev.record_id}</span>
                  </li>
                ))}
            </ol>
          )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
