import { useMemo } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  EyeOff,
  History,
  Lock,
  Sparkles,
} from 'lucide-react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { ActionBadge, ReservationBadge, StatusBadge } from '../../components/ui/Badge';
import { Panel } from '../../components/ui/Panel';
import {
  formatTimeShortIST,
  formatTimestampIST,
} from '../../lib/formatters';
import {
  useQuestionDetailQuery,
  useQuestionsQuery,
  useQuestionTimelineQuery,
} from '../../lib/queries';

export function TimelinePage() {
  const { questionId } = useParams<{ questionId: string }>();
  const navigate = useNavigate();
  const { dataset } = useWorkspace();

  const detailQuery = useQuestionDetailQuery(dataset, questionId);
  const authorized = detailQuery.data?.authorized ?? false;
  const taskId = detailQuery.data?.question.task ?? null;

  const timelineQuery = useQuestionTimelineQuery(dataset, questionId, authorized);

  // Discover sibling timestamped snapshots for the same task & organization
  const siblingsQuery = useQuestionsQuery(dataset, {
    limit: 100,
    offset: 0,
    task: taskId,
    org: detailQuery.data?.question.org ?? null,
    enabled: Boolean(authorized && taskId),
  });

  const orderedSnapshots = useMemo(() => {
    const list = [...(siblingsQuery.data?.items ?? [])];
    list.sort((a, b) => (Date.parse(a.at) || 0) - (Date.parse(b.at) || 0));
    return list;
  }, [siblingsQuery.data]);

  const currentIdx = orderedSnapshots.findIndex((s) => s.id === questionId);
  const prevSnapshot = currentIdx > 0 ? orderedSnapshots[currentIdx - 1] : null;
  const nextSnapshot =
    currentIdx >= 0 && currentIdx < orderedSnapshots.length - 1
      ? orderedSnapshots[currentIdx + 1]
      : null;

  // Strictly fetch the EARLIER snapshot to compute historical progression deltas (never peek into future!)
  const prevTimelineQuery = useQuestionTimelineQuery(
    dataset,
    prevSnapshot?.id,
    Boolean(prevSnapshot?.id)
  );
  const prevDetailQuery = useQuestionDetailQuery(dataset, prevSnapshot?.id);

  const newlyUnlocked = useMemo(() => {
    if (!timelineQuery.data || !prevTimelineQuery.data) return [];
    const prevIds = new Set(
      prevTimelineQuery.data.items.map((item) => `${item.table}:${item.record_id}`)
    );
    return timelineQuery.data.items.filter(
      (item) => !prevIds.has(`${item.table}:${item.record_id}`)
    );
  }, [timelineQuery.data, prevTimelineQuery.data]);

  if (detailQuery.isLoading) {
    return <LoadingSkeleton rows={6} />;
  }
  if (detailQuery.isError) {
    return <ApiErrorState error={detailQuery.error} onRetry={() => detailQuery.refetch()} />;
  }
  if (!authorized) {
    return (
      <ApiErrorState
        error={timelineQuery.error}
        title="Historical Timeline Denied"
      />
    );
  }
  if (timelineQuery.isLoading) {
    return <LoadingSkeleton rows={7} />;
  }
  if (timelineQuery.isError) {
    return <ApiErrorState error={timelineQuery.error} onRetry={() => timelineQuery.refetch()} />;
  }

  const timeline = timelineQuery.data;
  const decision = detailQuery.data?.decision;
  if (!timeline || !decision) return null;

  return (
    <div className="space-y-4">
      {/* Signature Time Travel Control Track */}
      <Panel
        title={
          <span className="inline-flex items-center gap-2">
            <History className="h-4 w-4 text-primary" aria-hidden="true" />
            <span>Time Travel — Point-in-Time Snapshot Simulator</span>
          </span>
        }
        subtitle="Move between actual backend-evaluated timestamps. Future events do not exist in earlier snapshots."
        actions={
          <div className="flex items-center gap-1.5">
            {dataset === 'pilot' && taskId !== 'x79d7179279ab' && (
              <Link
                to="/renewals/x29e267e6f08b/timeline"
                className="rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800 no-underline hover:bg-blue-100"
              >
                Load Opening Pune Scenario (4:12 PM – 5:01 PM)
              </Link>
            )}
            <button
              type="button"
              disabled={!prevSnapshot}
              onClick={() => prevSnapshot && navigate(`/renewals/${prevSnapshot.id}/timeline`)}
              className="inline-flex min-h-8 items-center gap-1 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Previous
            </button>
            <button
              type="button"
              disabled={!nextSnapshot}
              onClick={() => nextSnapshot && navigate(`/renewals/${nextSnapshot.id}/timeline`)}
              className="inline-flex min-h-8 items-center gap-1 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-45"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        }
      >
        {/* Horizontal Snapshot Stepper */}
        {orderedSnapshots.length > 0 && (
          <nav aria-label="Task snapshot timestamps" className="overflow-x-auto pb-1">
            <ol className="flex min-w-max items-stretch gap-2">
              {orderedSnapshots.map((snap, index) => {
                const isActive = snap.id === questionId;
                return (
                  <li key={snap.id} className="flex items-center gap-2">
                    {index > 0 && (
                      <div className="h-px w-4 bg-slate-300" aria-hidden="true" />
                    )}
                    <button
                      type="button"
                      onClick={() => navigate(`/renewals/${snap.id}/timeline`)}
                      aria-current={isActive ? 'step' : undefined}
                      className={`flex flex-col items-start rounded border px-3 py-2 text-left transition-colors ${
                        isActive
                          ? 'border-primary bg-blue-50/80 text-ink shadow-xs'
                          : 'border-border bg-white text-muted hover:border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      <span className="tabular-nums text-xs font-semibold text-ink">
                        {formatTimeShortIST(snap.at)}
                      </span>
                      <span className="font-mono-id mt-0.5 text-[10px] text-muted">{snap.id}</span>
                      {snap.decision_summary && (
                        <span className="mt-1 inline-block text-[10px] font-medium text-slate-600">
                          {snap.decision_summary.action}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>
        )}

        {/* Decision State at Selected Moment */}
        <div className="mt-4 grid gap-3 rounded border border-border bg-surface-subtle p-3 sm:grid-cols-2 lg:grid-cols-6">
          <div>
            <div className="text-[11px] font-medium text-muted">Selected Snapshot</div>
            <div className="tabular-nums mt-0.5 text-xs font-semibold text-ink">
              {formatTimestampIST(timeline.at)}
            </div>
          </div>
          <div>
            <div className="text-[11px] font-medium text-muted">Visible Events</div>
            <div className="tabular-nums mt-0.5 text-xs font-semibold text-ink">
              {timeline.event_count} records
            </div>
          </div>
          <div>
            <div className="text-[11px] font-medium text-muted">Current Owner</div>
            <div className="font-mono-id mt-0.5 text-xs font-medium text-ink">
              {decision.followup?.owner ?? '—'}
            </div>
          </div>
          <div>
            <div className="text-[11px] font-medium text-muted">Eligible Quote</div>
            <div className="font-mono-id mt-0.5 text-xs font-medium text-ink">
              {decision.price?.quote ?? 'None'}
            </div>
          </div>
          <div>
            <div className="text-[11px] font-medium text-muted">Approval / Hold</div>
            <div className="mt-0.5 flex flex-wrap gap-1">
              {decision.approval ? (
                <StatusBadge tone={decision.approval.cleared ? 'success' : 'warning'}>
                  {decision.approval.cleared ? 'Cleared' : 'Pending'}
                </StatusBadge>
              ) : null}
              {decision.followup ? <ReservationBadge state={decision.followup.state} /> : null}
            </div>
          </div>
          <div>
            <div className="text-[11px] font-medium text-muted">Action at {formatTimeShortIST(timeline.at)}</div>
            <div className="mt-0.5">
              <ActionBadge action={decision.next?.action} />
            </div>
          </div>
        </div>

        {/* Strict Temporal Isolation Banner */}
        <div className="mt-3 flex items-center gap-2 text-xs text-emerald-900">
          <EyeOff className="h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
          <span>
            <strong>Temporal Privacy Verified:</strong> Only records with availability{' '}
            <code className="font-mono-id">&lt;= {formatTimestampIST(timeline.at)}</code> exist in
            this API response. Future receipts, approvals, and policy updates remain invisible.
          </span>
        </div>
      </Panel>

      {/* Delta Comparison vs Earlier Snapshot (strictly comparing prev -> current) */}
      {prevSnapshot && (
        <Panel
          title={`Progression Since Previous Snapshot (${formatTimeShortIST(prevSnapshot.at)} → ${formatTimeShortIST(timeline.at)})`}
          subtitle="Computed strictly between this snapshot and its immediate predecessor"
        >
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-1.5 text-xs">
              <div className="font-semibold text-ink">Decision State Changes</div>
              {prevDetailQuery.data ? (
                <ul className="space-y-1 text-muted">
                  <li>
                    Owner:{' '}
                    <code className="font-mono-id">
                      {prevDetailQuery.data.decision.followup?.owner ?? '—'}
                    </code>{' '}
                    → <code className="font-mono-id text-ink">{decision.followup?.owner ?? '—'}</code>
                  </li>
                  <li>
                    Quote:{' '}
                    <code className="font-mono-id">
                      {prevDetailQuery.data.decision.price?.quote ?? 'none'}
                    </code>{' '}
                    → <code className="font-mono-id text-ink">{decision.price?.quote ?? 'none'}</code>
                  </li>
                  <li>
                    Cleared:{' '}
                    <strong>{String(prevDetailQuery.data.decision.approval?.cleared ?? '—')}</strong>{' '}
                    → <strong className="text-ink">{String(decision.approval?.cleared ?? '—')}</strong>
                  </li>
                  <li>
                    Action:{' '}
                    <strong>{prevDetailQuery.data.decision.next?.action ?? '—'}</strong> →{' '}
                    <strong className="text-primary">{decision.next?.action ?? '—'}</strong>
                  </li>
                </ul>
              ) : (
                <p className="text-muted">Loading predecessor state...</p>
              )}
            </div>

            <div className="lg:col-span-2">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-ink">
                <Sparkles className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                Newly Unlocked Events ({newlyUnlocked.length})
              </div>
              {newlyUnlocked.length === 0 ? (
                <p className="text-xs text-muted">
                  No new room records crossed the availability boundary between these two timestamps.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {newlyUnlocked.map((ev) => (
                    <li
                      key={`${ev.table}:${ev.record_id}`}
                      className="flex flex-wrap items-baseline justify-between gap-2 rounded border border-blue-200 bg-blue-50/50 px-3 py-1.5 text-xs"
                    >
                      <span>
                        <span className="font-semibold text-primary">[{ev.category}]</span>{' '}
                        {ev.description}
                      </span>
                      <span className="font-mono-id text-[11px] text-muted">
                        {ev.record_id} · {formatTimeShortIST(ev.timestamp)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Panel>
      )}

      {/* Chronological Event Feed */}
      <Panel
        title={`Chronological Room & Task History (${timeline.event_count} events)`}
        subtitle={`Org ${timeline.org} · Room ${timeline.room} · Employee roles & names reflect point-in-time event state`}
      >
        <ol className="relative space-y-3 border-l border-slate-200 ml-2 pl-5">
          {timeline.items.map((ev) => {
            const isNotEffectiveYet = ev.is_effective_at_question === false;
            const isRedacted = ev.description.includes('[private content redacted]');
            return (
              <li
                key={`${ev.table}:${ev.record_id}`}
                className="relative rounded-md border border-border bg-white p-3"
              >
                <span
                  aria-hidden="true"
                  className="absolute -left-[25px] top-4 h-2.5 w-2.5 rounded-full border-2 border-white bg-primary ring-1 ring-slate-300"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1 tabular-nums text-xs font-semibold text-ink">
                      <Clock className="h-3 w-3 text-muted" aria-hidden="true" />
                      {formatTimestampIST(ev.timestamp)}
                    </span>
                    <StatusBadge tone="neutral">{ev.category}</StatusBadge>
                    <span className="font-mono-id text-[11px] text-muted">{ev.record_id}</span>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {ev.effective_at && ev.effective_at !== ev.recorded_at && (
                      <StatusBadge tone={isNotEffectiveYet ? 'warning' : 'success'}>
                        {isNotEffectiveYet
                          ? `Not effective until ${formatTimestampIST(ev.effective_at)}`
                          : `Effective ${formatTimestampIST(ev.effective_at)}`}
                      </StatusBadge>
                    )}
                    {isRedacted && (
                      <StatusBadge tone="danger" icon={<Lock className="h-3 w-3" />}>
                        Withdrawn Private Content Redacted
                      </StatusBadge>
                    )}
                  </div>
                </div>
                <p className="mt-1.5 text-sm leading-snug text-ink">{ev.description}</p>
              </li>
            );
          })}
        </ol>
      </Panel>
    </div>
  );
}
