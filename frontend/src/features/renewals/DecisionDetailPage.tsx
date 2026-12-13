import { ArrowRight, ExternalLink, FileCheck2, ShieldAlert } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, EmptyState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { ActionBadge, ReservationBadge, StatusBadge } from '../../components/ui/Badge';
import { DataRow, Panel } from '../../components/ui/Panel';
import {
  formatBps,
  formatINR,
  formatReminderAction,
  formatTimestampIST,
} from '../../lib/formatters';
import {
  useQuestionDetailQuery,
  useQuestionDraftQuery,
  useQuestionEvidenceQuery,
  useQuestionExplainQuery,
} from '../../lib/queries';

function extractSupplierIdentity(
  evidenceItems: Array<{ record_type: string; fields: Record<string, unknown> }> | undefined
): string {
  if (!evidenceItems) return '—';
  const mailItem = evidenceItems.find((i) => i.record_type === 'supplier_email');
  if (mailItem && typeof mailItem.fields['sender'] === 'string') {
    return mailItem.fields['sender'];
  }
  const agItem = evidenceItems.find((i) => i.record_type === 'agreement');
  const txt = typeof agItem?.fields['text'] === 'string' ? agItem.fields['text'] : '';
  const match = txt.match(/Only offers from\s+([^\s]+)\s+count/i);
  if (match) return match[1];
  return '—';
}

function extractOneTimeText(
  evidenceItems: Array<{ record_type: string; fields: Record<string, unknown> }> | undefined
): string {
  if (!evidenceItems) return '—';
  const quoteItem = evidenceItems.find((i) => i.record_type === 'quotation');
  const txt = typeof quoteItem?.fields['text'] === 'string' ? quoteItem.fields['text'] : '';
  const lines = txt
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => /\|\s*once$/i.test(l));
  if (lines.length === 0) return 'None quoted';
  return lines.join('; ');
}

export function DecisionDetailPage() {
  const { questionId } = useParams<{ questionId: string }>();
  const { dataset } = useWorkspace();

  const detailQuery = useQuestionDetailQuery(dataset, questionId);
  const authorized = detailQuery.data?.authorized ?? false;

  const evidenceQuery = useQuestionEvidenceQuery(dataset, questionId, authorized);
  const explainQuery = useQuestionExplainQuery(dataset, questionId, authorized);
  const draftQuery = useQuestionDraftQuery(dataset, questionId, authorized);

  if (detailQuery.isLoading) {
    return <LoadingSkeleton rows={6} />;
  }
  if (detailQuery.isError) {
    return <ApiErrorState error={detailQuery.error} onRetry={() => detailQuery.refetch()} />;
  }
  const detail = detailQuery.data;
  if (!detail) return null;

  const { decision, question } = detail;
  const ag = decision.agreement;
  if (!detail.authorized || ag === null) {
    return (
      <EmptyState
        title="No Contractual Decision Exposed"
        description="Under RenewIQ fail-closed privacy rules, unauthorized viewers and pre-task timestamps return null for all five official groups."
      />
    );
  }

  const pr = decision.price;
  const ap = decision.approval;
  const fu = decision.followup;
  const nx = decision.next;

  const evItems = evidenceQuery.data?.items;
  const financeSignoff = evItems?.find((i) => i.record_type === 'finance_signoff');
  const vpSignoff = evItems?.find((i) => i.record_type === 'vp_signoff');
  const policyItem = evItems?.find((i) => i.record_type === 'policy');

  const supplierEmail = extractSupplierIdentity(evItems);
  const oneTimeText = extractOneTimeText(evItems);

  return (
    <div className="space-y-4">
      {/* A. Renewal Header Breakdown */}
      <Panel
        title="A. Renewal Header"
        subtitle="Authorized scope metadata & contractual counterparty anchor"
        actions={
          <div className="flex items-center gap-2">
            <Link
              to={`/renewals/${question.id}/timeline`}
              className="inline-flex min-h-8 items-center gap-1 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink no-underline hover:bg-slate-50"
            >
              Inspect Time Travel
              <ArrowRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
            </Link>
          </div>
        }
      >
        <dl className="grid gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
          <DataRow label="Supplier" value={supplierEmail} mono />
          <DataRow label="Organisation" value={question.org} />
          <DataRow label="Task ID" value={question.task} mono />
          <DataRow label="Schedule Lot" value={ag.lot} mono />
          <DataRow label="Question Timestamp" value={formatTimestampIST(question.at)} tabular />
          <DataRow
            label="Reservation Status"
            value={fu ? <ReservationBadge state={fu.state} /> : '—'}
          />
        </dl>
      </Panel>

      {/* B. Financial Analysis & C. Approval Status */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title="B. Financial Analysis"
          subtitle="Verified integer INR calculations from HardenedRenewalEngine"
          actions={
            pr && ap ? (
              ap.over_limit ? (
                <StatusBadge tone="danger">Over Policy Limit</StatusBadge>
              ) : (
                <StatusBadge tone="success">Within Policy Limit</StatusBadge>
              )
            ) : null
          }
        >
          <dl>
            <DataRow label="Agreement Document" value={ag.source} mono />
            <DataRow
              label="Effective Amendments"
              value={ag.riders.length ? ag.riders.join(', ') : 'None effective'}
              mono
            />
            <DataRow label="Original Contractual Value" value={formatINR(ag.original)} tabular />
            <DataRow label="Current Contractual Value" value={formatINR(ag.current)} tabular />
            <DataRow
              label="Latest Valid Quotation"
              value={pr ? `${pr.quote} (mail ${pr.letter})` : 'No eligible quotation'}
              mono={Boolean(pr)}
            />
            <DataRow
              label="Recurring Annual Value"
              value={pr ? formatINR(pr.annual) : '—'}
              tabular
            />
            <DataRow label="One-Time Charges (Source Line)" value={oneTimeText} />
            <DataRow label="Actual Increase" value={pr ? formatINR(pr.increase) : '—'} tabular />
            <DataRow label="Basis Points" value={pr ? formatBps(pr.bps) : '—'} tabular />
            <DataRow label="First-Year Cost" value={pr ? formatINR(pr.year_one) : '—'} tabular />
          </dl>
        </Panel>

        <Panel
          title="C. Approval Governance"
          subtitle="Policy bounds, officer decisions & VP pause state"
          actions={
            ap ? (
              ap.cleared ? (
                <StatusBadge tone="success">Cleared</StatusBadge>
              ) : ap.paused ? (
                <StatusBadge tone="neutral">VP Paused</StatusBadge>
              ) : (
                <StatusBadge tone="warning">Pending Approval</StatusBadge>
              )
            ) : null
          }
        >
          {ap ? (
            <dl>
              <DataRow label="Applicable Policy" value={ap.policy} mono />
              {policyItem && (
                <DataRow
                  label="Policy Thresholds"
                  value={`Max ${formatBps(Number(policyItem.fields['max_bps']))} · Year-1 ${formatINR(
                    Number(policyItem.fields['year_one_limit'])
                  )}`}
                  tabular
                />
              )}
              <DataRow
                label="Finance Sign-Off"
                value={
                  ap.finance ? (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="font-mono-id">{ap.finance}</span>
                      {financeSignoff?.fields['decision'] != null && (
                        <StatusBadge
                          tone={
                            financeSignoff.fields['decision'] === 'withdrawn'
                              ? 'danger'
                              : 'success'
                          }
                        >
                          {String(financeSignoff.fields['decision'])}
                        </StatusBadge>
                      )}
                    </span>
                  ) : (
                    'None recorded'
                  )
                }
              />
              <DataRow
                label="VP Sign-Off"
                value={
                  ap.vp ? (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="font-mono-id">{ap.vp}</span>
                      {vpSignoff?.fields['decision'] != null && (
                        <StatusBadge
                          tone={
                            vpSignoff.fields['decision'] === 'withdrawn'
                              ? 'danger'
                              : 'success'
                          }
                        >
                          {String(vpSignoff.fields['decision'])}
                        </StatusBadge>
                      )}
                    </span>
                  ) : (
                    'None recorded'
                  )
                }
              />
              <DataRow
                label="VP Instruction"
                value={
                  ap.instruction
                    ? `${ap.instruction} (${ap.paused ? 'Pause active' : 'No active pause'})`
                    : 'None'
                }
                mono={Boolean(ap.instruction)}
              />
              <DataRow
                label="Over-Limit Status"
                value={ap.over_limit ? 'Yes — VP exception required' : 'No — within policy limits'}
              />
              <DataRow
                label="Final Cleared Status"
                value={ap.cleared ? 'Cleared for commercial acceptance' : 'Not cleared'}
              />
            </dl>
          ) : (
            <EmptyState
              title="No Policy Recorded"
              description="No active room policy was effective at this snapshot timestamp."
            />
          )}
        </Panel>
      </div>

      {/* D. Reservation & Ownership and E. Next Action */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title="D. Reservation & Ownership"
          subtitle="Accepted handoff tracking & verified HOLD proof rules"
        >
          {fu ? (
            <dl>
              <DataRow label="Current Owner" value={fu.owner} mono />
              <DataRow
                label="Accepted Handoff"
                value={fu.handoff ? fu.handoff : 'Task initial owner (no accepted handoff)'}
                mono={Boolean(fu.handoff)}
              />
              <DataRow label="Task Due Date" value={formatTimestampIST(fu.due)} tabular />
              <DataRow label="Supplier Cut-Off" value={formatTimestampIST(ag.cutoff)} tabular />
              <DataRow label="Booking Desk" value={ag.desk} mono />
              <DataRow
                label="Reservation Receipt"
                value={fu.receipt ? fu.receipt : 'No qualifying HOLD email received'}
                mono={Boolean(fu.receipt)}
              />
              <DataRow label="Follow-Up State" value={<ReservationBadge state={fu.state} />} />
            </dl>
          ) : null}
        </Panel>

        <Panel
          title="E. Recommended Next Action"
          subtitle="Strict precedence resolution & reminder reconciliation"
          actions={nx ? <ActionBadge action={nx.action} /> : null}
        >
          {nx ? (
            <div className="space-y-3">
              <dl>
                <DataRow label="Recommended Action" value={<ActionBadge action={nx.action} />} />
                <DataRow
                  label="Decision Reason"
                  value={
                    explainQuery.data?.summary_explanation ??
                    draftQuery.data?.internal_note ??
                    'Derived by HardenedRenewalEngine precedence rules'
                  }
                />
                <DataRow
                  label="Reminder State"
                  value={formatReminderAction(nx.reminder)}
                />
                <DataRow
                  label="Reminder Ring Time"
                  value={nx.ring ? formatTimestampIST(nx.ring) : 'None (cancelled or inactive)'}
                  tabular
                />
                <DataRow label="Reminder Ledger Row" value={nx.ledger ?? 'None'} mono />
              </dl>

              <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                <Link
                  to={`/renewals/${question.id}/actions`}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded bg-primary px-3 py-1.5 text-xs font-medium text-white no-underline hover:bg-primary-hover"
                >
                  <FileCheck2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Review Safe Action Draft
                </Link>
                <Link
                  to={`/renewals/${question.id}/explain`}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink no-underline hover:bg-slate-50"
                >
                  <ShieldAlert className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                  Inspect Shared Trace
                </Link>
                <Link
                  to={`/renewals/${question.id}/evidence`}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink no-underline hover:bg-slate-50"
                >
                  <ExternalLink className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                  Evidence Documents
                </Link>
              </div>
            </div>
          ) : null}
        </Panel>
      </div>
    </div>
  );
}
