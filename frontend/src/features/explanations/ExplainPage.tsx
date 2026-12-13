import { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronRight, Code2, XCircle } from 'lucide-react';
import { useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { StatusBadge } from '../../components/ui/Badge';
import { CopyButton } from '../../components/ui/CopyButton';
import { Panel } from '../../components/ui/Panel';
import { formatTimestampIST } from '../../lib/formatters';
import { useQuestionDetailQuery, useQuestionExplainQuery } from '../../lib/queries';

const GROUP_TITLES: Record<string, string> = {
  agreement: '1. Contractual Baseline & Effective Riders',
  price: '2. Eligible Quotation & Financial Comparison',
  approval: '3. Policy Limits, Finance/VP Approvals & Hold Directive',
  followup: '4. Ownership Handoff & Supplier Hold Confirmation',
  next: '5. Recommended Action Precedence & Reminder State',
};

export function ExplainPage() {
  const { questionId } = useParams<{ questionId: string }>();
  const { dataset } = useWorkspace();

  const detailQuery = useQuestionDetailQuery(dataset, questionId);
  const authorized = detailQuery.data?.authorized ?? false;
  const explainQuery = useQuestionExplainQuery(dataset, questionId, authorized);

  const [expandedTechnical, setExpandedTechnical] = useState<Record<string, boolean>>({});
  const [showRawJson, setShowRawJson] = useState(false);

  if (detailQuery.isLoading) return <LoadingSkeleton rows={6} />;
  if (detailQuery.isError) return <ApiErrorState error={detailQuery.error} />;
  if (!authorized) {
    return (
      <ApiErrorState error={explainQuery.error} title="Decision Explanation Denied" />
    );
  }
  if (explainQuery.isLoading) return <LoadingSkeleton rows={6} />;
  if (explainQuery.isError) {
    return <ApiErrorState error={explainQuery.error} onRetry={() => explainQuery.refetch()} />;
  }

  const trace = explainQuery.data;
  if (!trace) return null;

  return (
    <div className="space-y-4">
      {/* Plain-English Procurement Decision Summary */}
      <Panel
        title="Managerial Decision Brief"
        subtitle="Non-technical summary generated from the shared deterministic rule evaluation"
        actions={
          <CopyButton
            text={JSON.stringify(trace, null, 2)}
            label="Copy Full Trace JSON"
          />
        }
      >
        <p className="text-sm font-medium leading-relaxed text-ink">{trace.summary_explanation}</p>
      </Panel>

      {/* Five Shared-Rule Claims */}
      <div className="space-y-3">
        {trace.claims.map((claim) => {
          const isOpen = Boolean(expandedTechnical[claim.group]);
          const panelId = `tech-trace-${claim.group}`;
          return (
            <Panel
              key={claim.group}
              title={GROUP_TITLES[claim.group] ?? claim.group}
              subtitle={claim.claim}
              actions={
                <div className="flex items-center gap-2">
                  <StatusBadge tone="success">
                    {claim.supporting_records.length} supporting
                  </StatusBadge>
                  {claim.rejected_candidates.length > 0 && (
                    <StatusBadge tone="danger">
                      {claim.rejected_candidates.length} rejected
                    </StatusBadge>
                  )}
                </div>
              }
            >
              <div className="space-y-3">
                {/* Managerial conclusion */}
                <div className="rounded border border-border bg-surface-subtle px-3.5 py-2.5 text-sm text-ink">
                  <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                    Verdict:{' '}
                  </span>
                  {claim.conclusion}
                </div>

                {/* Human-readable rejected summary */}
                {claim.rejected_candidates.length > 0 && (
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                      Why Alternative Candidates Were Excluded
                    </h3>
                    <ul className="mt-1.5 space-y-1.5">
                      {claim.rejected_candidates.map((rej) => (
                        <li
                          key={`${rej.table}-${rej.record_id}-${rej.reason_code}`}
                          className="flex flex-wrap items-baseline justify-between gap-2 rounded border border-red-200/80 bg-red-50/40 px-3 py-2 text-xs"
                        >
                          <div className="flex items-start gap-2">
                            <XCircle
                              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-danger"
                              aria-hidden="true"
                            />
                            <div>
                              <span className="font-mono-id font-semibold text-ink">
                                {rej.record_id}
                              </span>{' '}
                              <span className="text-muted">({rej.record_type}):</span>{' '}
                              <span className="text-ink">{rej.reason}</span>
                            </div>
                          </div>
                          <span className="font-mono-id rounded border border-red-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-danger">
                            {rej.reason_code}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Expandable Technical Trace Button (accessible accordion) */}
                <div className="border-t border-slate-100 pt-2.5">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={panelId}
                    onClick={() =>
                      setExpandedTechnical((prev) => ({
                        ...prev,
                        [claim.group]: !isOpen,
                      }))
                    }
                    className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50"
                  >
                    {isOpen ? (
                      <ChevronDown className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                    )}
                    <Code2 className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                    <span>Technical Rule Evaluation & Supporting Proof</span>
                  </button>

                  {isOpen && (
                    <div id={panelId} className="mt-3 space-y-3 rounded border border-border bg-slate-50 p-3 text-xs">
                      <div>
                        <div className="font-semibold text-ink">Engine Rules Evaluated</div>
                        <ul className="mt-1 list-disc space-y-0.5 pl-5 font-mono-id text-[11px] text-slate-700">
                          {claim.rules_applied.map((rule) => (
                            <li key={rule}>{rule}</li>
                          ))}
                        </ul>
                      </div>

                      <div>
                        <div className="font-semibold text-ink">Qualifying Records</div>
                        {claim.supporting_records.length === 0 ? (
                          <p className="mt-1 text-muted">No qualifying proof needed or present.</p>
                        ) : (
                          <ul className="mt-1.5 space-y-1.5">
                            {claim.supporting_records.map((sup) => (
                              <li
                                key={`${sup.table}-${sup.record_id}`}
                                className="rounded border border-emerald-200 bg-white p-2.5"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <span className="inline-flex items-center gap-1.5 font-mono-id font-semibold text-ink">
                                    <CheckCircle2
                                      className="h-3.5 w-3.5 text-success"
                                      aria-hidden="true"
                                    />
                                    {sup.record_id} ({sup.table}:{sup.record_type})
                                  </span>
                                  <span className="tabular-nums text-[11px] text-muted">
                                    Recorded: {formatTimestampIST(sup.recorded_at)} · Effective:{' '}
                                    {formatTimestampIST(sup.effective_at)}
                                  </span>
                                </div>
                                <p className="mt-1 text-ink">{sup.why_qualified}</p>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </Panel>
          );
        })}
      </div>

      {/* Full Technical JSON Inspector */}
      <Panel
        title="Raw Engine Trace Payload"
        subtitle="Exact ExplainResponse structure emitted by FastAPI GET /explain"
        actions={
          <button
            type="button"
            aria-expanded={showRawJson}
            onClick={() => setShowRawJson((v) => !v)}
            className="min-h-8 rounded border border-border bg-white px-3 py-1 text-xs font-medium text-ink hover:bg-slate-50"
          >
            {showRawJson ? 'Hide JSON' : 'Show JSON'}
          </button>
        }
      >
        {showRawJson ? (
          <pre className="max-h-96 overflow-auto rounded border border-border bg-slate-50 p-3 font-mono-id text-xs text-ink">
            {JSON.stringify(trace, null, 2)}
          </pre>
        ) : (
          <p className="text-xs text-muted">
            Expand above to inspect the full verified <code className="font-mono-id">ExplainResponse</code> JSON returned by FastAPI.
          </p>
        )}
      </Panel>
    </div>
  );
}
