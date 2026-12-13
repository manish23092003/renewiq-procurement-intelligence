import { Lock } from 'lucide-react';
import { Link, NavLink, Outlet, useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import {
  ActionBadge,
  AuthorizationBadge,
  ReservationBadge,
} from '../../components/ui/Badge';
import { formatTimestampIST } from '../../lib/formatters';
import { useQuestionDetailQuery } from '../../lib/queries';

export function RenewalDetailLayout() {
  const { questionId } = useParams<{ questionId: string }>();
  const { dataset } = useWorkspace();
  const detailQuery = useQuestionDetailQuery(dataset, questionId);

  if (detailQuery.isLoading) {
    return <LoadingSkeleton rows={6} />;
  }

  if (detailQuery.isError) {
    return (
      <div className="space-y-4">
        <ApiErrorState
          error={detailQuery.error}
          onRetry={() => detailQuery.refetch()}
          title="Unable to Load Renewal Snapshot"
        />
        <Link
          to="/renewals"
          className="inline-flex min-h-8 items-center rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink no-underline hover:bg-slate-50"
        >
          Back to Renewals
        </Link>
      </div>
    );
  }

  const data = detailQuery.data;
  if (!data) return null;

  const { question, authorized, decision } = data;
  const subNav = [
    { to: `/renewals/${question.id}`, label: 'Decision Detail', end: true },
    { to: `/renewals/${question.id}/timeline`, label: 'Time Travel', end: false },
    { to: `/renewals/${question.id}/evidence`, label: 'Evidence Explorer', end: false },
    { to: `/renewals/${question.id}/explain`, label: 'Decision Explanation', end: false },
    { to: `/renewals/${question.id}/actions`, label: 'Safe Action Center', end: false },
  ];

  return (
    <div className="space-y-4">
      {/* Compact Entity Header */}
      <div className="rounded-md border border-border bg-surface px-4 py-3.5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono-id rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-ink">
                {question.id}
              </span>
              {question.task && (
                <span className="font-mono-id text-xs text-muted">Task {question.task}</span>
              )}
              {decision.agreement?.lot && (
                <span className="rounded bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-800 border border-blue-200">
                  Lot {decision.agreement.lot}
                </span>
              )}
              <AuthorizationBadge authorized={authorized} />
            </div>
            <h1 className="mt-1.5 text-lg font-semibold tracking-tight text-ink">
              {authorized && question.text
                ? question.text
                : 'Restricted Procurement Snapshot'}
            </h1>
            <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
              <span>Org: {question.org}</span>
              <span>
                Viewer: <span className="font-mono-id">{question.viewer}</span>
              </span>
              <span className="tabular-nums">Snapshot: {formatTimestampIST(question.at)}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {decision.followup && <ReservationBadge state={decision.followup.state} />}
            {decision.next && <ActionBadge action={decision.next.action} />}
          </div>
        </div>

        {/* Route-backed view selector (page navigation, not ARIA tabs) */}
        <nav
          aria-label="Renewal workspace views"
          className="-mb-3.5 mt-3 flex gap-1 overflow-x-auto border-t border-slate-100 pt-2"
        >
          {subNav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `relative shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-xs font-medium no-underline transition-colors ${
                  isActive
                    ? 'border-primary text-primary font-semibold'
                    : 'border-transparent text-muted hover:text-ink hover:border-slate-300'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </div>

      {!authorized && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-md border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs text-amber-950"
        >
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
          <div>
            <span className="font-semibold">Fail-Closed Authorization Active:</span> Viewer{' '}
            <code className="font-mono-id">{question.viewer}</code> does not hold an active room
            grant at <span className="tabular-nums">{formatTimestampIST(question.at)}</span> (or
            the task had not been created yet). All five official decision groups are{' '}
            <code className="font-mono-id">null</code> and sub-views enforce HTTP{' '}
            <code className="font-mono-id">403 ACCESS_DENIED</code>.
          </div>
        </div>
      )}

      <Outlet />
    </div>
  );
}
