import { Bell, CheckCircle2, Lock, Mail, PauseCircle, ShieldAlert } from 'lucide-react';
import { useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { ActionBadge, StatusBadge } from '../../components/ui/Badge';
import { CopyButton } from '../../components/ui/CopyButton';
import { DataRow, Panel } from '../../components/ui/Panel';
import { formatReminderAction, formatTimestampIST } from '../../lib/formatters';
import { useQuestionDetailQuery, useQuestionDraftQuery } from '../../lib/queries';

function internalHeadingForAction(action: string): string {
  switch (action) {
    case 'request_hold':
      return 'Internal Capacity Coordination Note';
    case 'pause_contact':
      return 'Internal VP Pause Instruction';
    case 'review_price':
      return 'Internal Financial Review Note';
    case 'closed':
      return 'Reservation Closure Summary';
    case 'escalate':
      return 'Internal Escalation Note';
    default:
      return 'Internal Action Note';
  }
}

export function ActionsPage() {
  const { questionId } = useParams<{ questionId: string }>();
  const { dataset } = useWorkspace();

  const detailQuery = useQuestionDetailQuery(dataset, questionId);
  const authorized = detailQuery.data?.authorized ?? false;
  const draftQuery = useQuestionDraftQuery(dataset, questionId, authorized);

  if (detailQuery.isLoading) return <LoadingSkeleton rows={5} />;
  if (detailQuery.isError) return <ApiErrorState error={detailQuery.error} />;
  if (!authorized) {
    return (
      <ApiErrorState error={draftQuery.error} title="Action Draft Access Denied" />
    );
  }
  if (draftQuery.isLoading) return <LoadingSkeleton rows={5} />;
  if (draftQuery.isError) {
    return <ApiErrorState error={draftQuery.error} onRetry={() => draftQuery.refetch()} />;
  }

  const draft = draftQuery.data;
  if (!draft) return null;

  const fullEmailText = draft.supplier_draft
    ? `To: ${draft.supplier_draft.to}\nSubject: ${draft.supplier_draft.subject}\n\n${draft.supplier_draft.body}`
    : '';

  return (
    <div className="space-y-4">
      {/* Human Review & Zero Side Effects Guardrail */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-950">
        <div className="flex items-start gap-2.5">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <div>
            <strong>Preview Only — Human Review Required:</strong> FastAPI sets{' '}
            <code className="font-mono-id">requires_human_review=true</code> and{' '}
            <code className="font-mono-id">side_effects_executed=false</code>. RenewIQ never
            automatically sends supplier emails, books vehicles, or commits spend.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <ActionBadge action={draft.action} />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Left: Supplier-Facing Draft OR Explicit Suppression Notice */}
        <div className="min-w-0 lg:col-span-7">
          {draft.supplier_draft ? (
            <Panel
              title={
                <span className="inline-flex items-center gap-2">
                  <Mail className="h-4 w-4 text-primary" aria-hidden="true" />
                  <span>Supplier Capacity-Hold Email Preview</span>
                </span>
              }
              subtitle="Draft preview safe for external capacity hold — requires manual copy & send"
              actions={
                <div className="flex items-center gap-2">
                  <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
                    Zero Pricing / Limits Disclosed
                  </StatusBadge>
                  <CopyButton text={fullEmailText} label="Copy Draft Email" />
                </div>
              }
            >
              <div className="space-y-3">
                <div className="rounded border border-border bg-surface-subtle p-3 text-xs space-y-1.5">
                  <div>
                    <span className="font-medium text-muted">To: </span>
                    <span className="font-mono-id font-semibold text-ink">
                      {draft.supplier_draft.to}
                    </span>
                  </div>
                  <div>
                    <span className="font-medium text-muted">Subject: </span>
                    <span className="font-semibold text-ink">{draft.supplier_draft.subject}</span>
                  </div>
                </div>
                <pre className="whitespace-pre-wrap rounded border border-border bg-white p-4 font-mono-id text-xs leading-relaxed text-ink">
                  {draft.supplier_draft.body}
                </pre>
              </div>
            </Panel>
          ) : (
            <Panel
              title="No External Supplier Message Generated"
              subtitle="Deterministic safety policy suppresses supplier email drafts for this action state"
              actions={<StatusBadge tone="neutral">Supplier Draft Suppressed</StatusBadge>}
            >
              <div className="flex items-start gap-3 rounded border border-border bg-surface-subtle p-4 text-xs text-muted">
                {draft.action === 'pause_contact' ? (
                  <PauseCircle className="mt-0.5 h-5 w-5 shrink-0 text-slate-600" aria-hidden="true" />
                ) : (
                  <Lock className="mt-0.5 h-5 w-5 shrink-0 text-slate-600" aria-hidden="true" />
                )}
                <div className="space-y-1">
                  <p className="font-semibold text-ink">
                    Action <code className="font-mono-id">{draft.action}</code> requires internal
                    review rather than supplier outreach.
                  </p>
                  <p>
                    {draft.action === 'pause_contact' &&
                      'Supplier contact is paused by VP instruction; outbound drafts are blocked.'}
                    {draft.action === 'review_price' &&
                      'Commercial approval requires internal price sign-off review before contacting supplier.'}
                    {draft.action === 'closed' &&
                      'A qualifying delivered HOLD receipt already exists; duplicate hold requests are suppressed.'}
                    {draft.action === 'escalate' &&
                      'Cut-off elapsed without confirmed hold; handle internally and never claim capacity is secured.'}
                  </p>
                </div>
              </div>
            </Panel>
          )}
        </div>

        {/* Right: Internal Action Note & Reminder State */}
        <div className="min-w-0 space-y-4 lg:col-span-5">
          <Panel
            title={internalHeadingForAction(draft.action)}
            subtitle="Internal guidance strictly for procurement operators"
            actions={<CopyButton text={draft.internal_note} label="Copy Note" />}
          >
            <p className="rounded border border-border bg-surface-subtle p-3.5 text-sm leading-relaxed text-ink">
              {draft.internal_note}
            </p>
          </Panel>

          <Panel
            title={
              <span className="inline-flex items-center gap-2">
                <Bell className="h-4 w-4 text-primary" aria-hidden="true" />
                <span>Internal Reminder Preview</span>
              </span>
            }
            subtitle="Reconciled single-reminder state per task"
          >
            <dl>
              <DataRow
                label="Reminder Action"
                value={formatReminderAction(draft.internal_reminder.action)}
              />
              <DataRow
                label="Reminder Ring Time"
                value={
                  draft.internal_reminder.ring
                    ? formatTimestampIST(draft.internal_reminder.ring)
                    : 'None'
                }
                tabular
              />
              <DataRow label="Assigned Owner" value={draft.internal_reminder.owner} mono />
              <DataRow
                label="Reminder Ledger ID"
                value={draft.internal_reminder.ledger ?? 'None'}
                mono
              />
            </dl>
          </Panel>
        </div>
      </div>
    </div>
  );
}
