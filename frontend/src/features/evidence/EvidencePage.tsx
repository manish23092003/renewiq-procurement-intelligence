import { useMemo, useState } from 'react';
import { CheckCircle2, EyeOff, FileText, Lock, XCircle } from 'lucide-react';
import { useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, EmptyState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { StatusBadge } from '../../components/ui/Badge';
import { Panel } from '../../components/ui/Panel';
import { formatTimestampIST } from '../../lib/formatters';
import {
  useQuestionDetailQuery,
  useQuestionEvidenceQuery,
  useQuestionTimelineQuery,
} from '../../lib/queries';

type EvidenceFilter = 'all' | 'supporting' | 'contextual' | 'rejected';

interface UnifiedEvidenceRecord {
  uid: string;
  bucket: 'supporting' | 'contextual' | 'rejected';
  record_id: string;
  record_type: string;
  table: string;
  recorded_at: string | null;
  effective_at: string | null;
  is_effective_at_question: boolean;
  validationStatus: string;
  reasonCode?: string;
  explanation: string;
  groups: string[];
  fields?: Record<string, unknown>;
  privateRedacted: boolean;
}

export function EvidencePage() {
  const { questionId } = useParams<{ questionId: string }>();
  const { dataset } = useWorkspace();

  const detailQuery = useQuestionDetailQuery(dataset, questionId);
  const authorized = detailQuery.data?.authorized ?? false;

  const evidenceQuery = useQuestionEvidenceQuery(dataset, questionId, authorized);
  const timelineQuery = useQuestionTimelineQuery(dataset, questionId, authorized);

  const [bucketFilter, setBucketFilter] = useState<EvidenceFilter>('all');
  const [selectedUid, setSelectedUid] = useState<string | null>(null);

  const unified = useMemo<UnifiedEvidenceRecord[]>(() => {
    const ev = evidenceQuery.data;
    if (!ev) return [];

    const records: UnifiedEvidenceRecord[] = [];
    const whyByRecordId = new Map<string, { why: string; group: string; redacted: boolean }>();
    for (const claim of ev.claims) {
      for (const sup of claim.supporting_records) {
        whyByRecordId.set(`${sup.table}:${sup.record_id}`, {
          why: sup.why_qualified,
          group: claim.group,
          redacted: sup.private_content_redacted,
        });
      }
    }

    const supportingKeys = new Set<string>();
    for (const item of ev.items) {
      const key = `${item.table}:${item.record_id}`;
      supportingKeys.add(key);
      const match = whyByRecordId.get(key);
      records.push({
        uid: `sup:${key}`,
        bucket: 'supporting',
        record_id: item.record_id,
        record_type: item.record_type,
        table: item.table,
        recorded_at: item.recorded_at,
        effective_at: item.effective_at,
        is_effective_at_question: item.is_effective_at_question,
        validationStatus: 'Qualified Supporting Evidence',
        explanation: match?.why ?? `Referenced directly by ${item.referenced_by.join(', ')}`,
        groups: item.referenced_by,
        fields: item.fields,
        privateRedacted: Boolean(item.fields['private_content_redacted'] || match?.redacted),
      });
    }

    // Rejected candidates directly from shared solver claims
    const rejectedKeys = new Set<string>();
    for (const claim of ev.claims) {
      for (const rej of claim.rejected_candidates) {
        const key = `${rej.table}:${rej.record_id}`;
        rejectedKeys.add(key);
        records.push({
          uid: `rej:${claim.group}:${key}`,
          bucket: 'rejected',
          record_id: rej.record_id,
          record_type: rej.record_type,
          table: rej.table,
          recorded_at: rej.recorded_at,
          effective_at: rej.effective_at,
          is_effective_at_question: rej.is_effective_at_question,
          validationStatus: 'Rejected Candidate',
          reasonCode: rej.reason_code,
          explanation: rej.reason,
          groups: [claim.group],
          privateRedacted: rej.private_content_redacted,
        });
      }
    }

    // Contextual room events (<= qtime) that are neither active proof nor explicitly in rejected list
    for (const tl of timelineQuery.data?.items ?? []) {
      const key = `${tl.table}:${tl.record_id}`;
      if (supportingKeys.has(key) || rejectedKeys.has(key)) continue;
      records.push({
        uid: `ctx:${key}`,
        bucket: 'contextual',
        record_id: tl.record_id,
        record_type: tl.category,
        table: tl.table,
        recorded_at: tl.recorded_at,
        effective_at: tl.effective_at,
        is_effective_at_question: tl.is_effective_at_question ?? true,
        validationStatus: 'Contextual Historical Record',
        explanation: tl.description,
        groups: ['room_context'],
        fields: { summary: tl.description },
        privateRedacted: tl.description.includes('[private content redacted]'),
      });
    }

    return records;
  }, [evidenceQuery.data, timelineQuery.data]);

  const filtered = useMemo(() => {
    if (bucketFilter === 'all') return unified;
    return unified.filter((r) => r.bucket === bucketFilter);
  }, [unified, bucketFilter]);

  const selectedRecord =
    filtered.find((r) => r.uid === selectedUid) ?? filtered[0] ?? null;

  if (detailQuery.isLoading) return <LoadingSkeleton rows={6} />;
  if (detailQuery.isError) return <ApiErrorState error={detailQuery.error} />;
  if (!authorized) {
    return (
      <ApiErrorState error={evidenceQuery.error} title="Evidence Access Denied" />
    );
  }
  if (evidenceQuery.isLoading) return <LoadingSkeleton rows={6} />;
  if (evidenceQuery.isError) {
    return <ApiErrorState error={evidenceQuery.error} onRetry={() => evidenceQuery.refetch()} />;
  }

  const counts = {
    all: unified.length,
    supporting: unified.filter((r) => r.bucket === 'supporting').length,
    contextual: unified.filter((r) => r.bucket === 'contextual').length,
    rejected: unified.filter((r) => r.bucket === 'rejected').length,
  };

  return (
    <div className="space-y-4">
      {/* Temporal & Scope Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-200 bg-emerald-50/50 px-4 py-2.5 text-xs text-emerald-950">
        <div className="flex items-center gap-2">
          <EyeOff className="h-4 w-4 shrink-0 text-success" aria-hidden="true" />
          <span>
            <strong>Historical Evidence Isolation:</strong> Future records beyond{' '}
            <span className="tabular-nums font-semibold">
              {formatTimestampIST(evidenceQuery.data?.at)}
            </span>{' '}
            do not appear in supporting, contextual, or rejected evidence lists.
          </span>
        </div>
        <span className="font-mono-id text-[11px]">
          {evidenceQuery.data?.org} · {evidenceQuery.data?.room}
        </span>
      </div>

      {/* Category Filter Buttons */}
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Evidence categories">
        {(
          [
            ['all', `All Visible (${counts.all})`],
            ['supporting', `Verified Supporting (${counts.supporting})`],
            ['contextual', `Contextual (${counts.contextual})`],
            ['rejected', `Rejected Candidates (${counts.rejected})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setBucketFilter(key)}
            aria-pressed={bucketFilter === key}
            className={`min-h-8 rounded border px-3 py-1 text-xs font-medium transition-colors ${
              bucketFilter === key
                ? 'border-primary bg-primary text-white'
                : 'border-border bg-surface text-ink hover:bg-slate-50'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No Evidence Records in Category"
          description="Switch category filters to inspect supporting proof, contextual room events, or rejected candidates."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-12">
          {/* Evidence record selector list */}
          <div className="min-w-0 lg:col-span-5">
            <Panel
              title="Evidence Inventory"
              subtitle="Select any item to inspect source fields & validation outcome"
              noPadding
            >
              <ul className="max-h-[640px] divide-y divide-slate-100 overflow-y-auto">
                {filtered.map((item) => {
                  const active = selectedRecord?.uid === item.uid;
                  return (
                    <li key={item.uid}>
                      <button
                        type="button"
                        onClick={() => setSelectedUid(item.uid)}
                        className={`flex w-full flex-col gap-1 px-4 py-3 text-left transition-colors ${
                          active ? 'bg-blue-50/70' : 'hover:bg-slate-50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-id text-xs font-semibold text-ink">
                            {item.record_id}
                          </span>
                          {item.bucket === 'supporting' ? (
                            <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
                              Qualified
                            </StatusBadge>
                          ) : item.bucket === 'rejected' ? (
                            <StatusBadge tone="danger" icon={<XCircle className="h-3 w-3" />}>
                              {item.reasonCode ?? 'Rejected'}
                            </StatusBadge>
                          ) : (
                            <StatusBadge tone="neutral">Context</StatusBadge>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                          <span className="font-medium text-slate-700">{item.record_type}</span>
                          <span>·</span>
                          <span>{item.table}</span>
                          {!item.is_effective_at_question && (
                            <>
                              <span>·</span>
                              <span className="font-medium text-warning">Future effective date</span>
                            </>
                          )}
                        </div>
                        <p className="text-xs text-muted line-clamp-2">{item.explanation}</p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Panel>
          </div>

          {/* Document Inspection Panel */}
          <div className="min-w-0 lg:col-span-7">
            {selectedRecord && (
              <Panel
                title={
                  <span className="inline-flex items-center gap-2">
                    <FileText className="h-4 w-4 text-primary" aria-hidden="true" />
                    <span>Document & Record Inspector</span>
                  </span>
                }
                subtitle={`Table '${selectedRecord.table}' · ${selectedRecord.validationStatus}`}
                actions={
                  selectedRecord.bucket === 'supporting' ? (
                    <StatusBadge tone="success">Qualified Supporting Evidence</StatusBadge>
                  ) : selectedRecord.bucket === 'rejected' ? (
                    <StatusBadge tone="danger">
                      {selectedRecord.reasonCode ?? 'Rejected'}
                    </StatusBadge>
                  ) : (
                    <StatusBadge tone="neutral">Contextual Record</StatusBadge>
                  )
                }
              >
                <div className="space-y-4">
                  <dl className="grid gap-x-6 gap-y-2 rounded border border-border bg-surface-subtle p-3 text-xs sm:grid-cols-2">
                    <div>
                      <dt className="text-muted">Record ID</dt>
                      <dd className="font-mono-id mt-0.5 font-semibold text-ink">
                        {selectedRecord.record_id}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted">Record Type & Table</dt>
                      <dd className="mt-0.5 font-medium text-ink">
                        {selectedRecord.record_type} ({selectedRecord.table})
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted">Recorded Availability</dt>
                      <dd className="tabular-nums mt-0.5 text-ink">
                        {formatTimestampIST(selectedRecord.recorded_at)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted">Contractual Effective Date</dt>
                      <dd className="tabular-nums mt-0.5 text-ink">
                        {formatTimestampIST(selectedRecord.effective_at)}{' '}
                        {!selectedRecord.is_effective_at_question && (
                          <span className="ml-1 font-semibold text-warning">
                            (Not effective at question time)
                          </span>
                        )}
                      </dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="text-muted">Referenced Decision Group(s)</dt>
                      <dd className="font-mono-id mt-0.5 text-ink">
                        {selectedRecord.groups.join(', ')}
                      </dd>
                    </div>
                  </dl>

                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                      Solver Validation Explanation
                    </h3>
                    <p className="mt-1 rounded border border-border bg-white p-3 text-sm text-ink">
                      {selectedRecord.explanation}
                    </p>
                  </div>

                  {selectedRecord.privateRedacted ? (
                    <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-950">
                      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
                      <span>
                        <strong>Withdrawn Private Content Redacted:</strong> Per official privacy
                        rules, private remarks on withdrawn records are stripped by{' '}
                        <code className="font-mono-id">_sanitize_trace_record()</code> while
                        preserving formal status identifiers.
                      </span>
                    </div>
                  ) : selectedRecord.fields ? (
                    <div>
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                        Source Record Content
                      </h3>
                      <div className="mt-1.5 space-y-2 rounded border border-border bg-slate-50 p-3 text-xs">
                        {typeof selectedRecord.fields['text'] === 'string' && (
                          <div>
                            <div className="mb-1 font-medium text-muted">Document Text</div>
                            <pre className="whitespace-pre-wrap rounded border border-border bg-white p-3 font-mono-id text-xs leading-relaxed text-ink">
                              {selectedRecord.fields['text']}
                            </pre>
                          </div>
                        )}
                        {typeof selectedRecord.fields['body'] === 'string' && (
                          <div>
                            <div className="mb-1 font-medium text-muted">Email Body</div>
                            <pre className="whitespace-pre-wrap rounded border border-border bg-white p-3 font-mono-id text-xs leading-relaxed text-ink">
                              {selectedRecord.fields['body']}
                            </pre>
                          </div>
                        )}
                        <dl className="grid gap-2 pt-1 sm:grid-cols-2">
                          {Object.entries(selectedRecord.fields)
                            .filter(([k, v]) => k !== 'text' && k !== 'body' && v !== null && v !== '')
                            .map(([k, v]) => (
                              <div key={k} className="rounded bg-white px-2.5 py-1.5 border border-slate-200/80">
                                <dt className="text-[11px] font-medium text-muted">{k}</dt>
                                <dd className="font-mono-id mt-0.5 break-all text-xs text-ink">
                                  {Array.isArray(v) ? (v.length ? v.join(', ') : '[]') : String(v)}
                                </dd>
                              </div>
                            ))}
                        </dl>
                      </div>
                    </div>
                  ) : null}
                </div>
              </Panel>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
