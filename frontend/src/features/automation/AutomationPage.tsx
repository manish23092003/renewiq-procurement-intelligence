import React, { useMemo, useRef, useState } from 'react';
import { Activity, AlertCircle, CheckCircle2, Play, RotateCcw } from 'lucide-react';
import { Link } from 'react-router-dom';
import { SessionEventRecord, useWorkspace } from '../../app/workspaceContext';
import { useToast } from '../../components/feedback/FeedbackStates';
import { StatusBadge } from '../../components/ui/Badge';
import { NativeDialog } from '../../components/ui/NativeDialog';
import { Panel } from '../../components/ui/Panel';
import { ApiClientError } from '../../lib/api/client';
import { ALLOWED_TABLES, EventEnvelopeRequest, EventEnvelopeRequestSchema } from '../../lib/api/schemas';
import { formatTimestampIST } from '../../lib/formatters';
import { useDatasetsQuery, useHealthQuery, useIngestEventMutation } from '../../lib/queries';

interface PresetTemplate {
  key: string;
  label: string;
  description: string;
  table: (typeof ALLOWED_TABLES)[number];
  operation: 'insert' | 'replace';
  emittedAt: string;
  record: Record<string, unknown>;
}

const PRESETS: PresetTemplate[] = [
  {
    key: 'delivered_hold',
    label: 'Delivered Hold Mail (insert)',
    description: 'Insert a valid delivered HOLD PN-N12 email for Pilot opening task.',
    table: 'mail',
    operation: 'insert',
    emittedAt: '2026-12-14T16:15+05:30',
    record: {
      id: 'mail_demo_hold_1',
      org: 'TW',
      room: 'x8a316f1860a0',
      at: '2026-12-14T16:15+05:30',
      sender: 'arjun.mehta@transwave.example',
      to: 'pune.nights@copperleaf.example',
      subject: 'Capacity hold',
      body: 'HOLD PN-N12 / Live demo hold confirmation for night shift buses.',
      files: [],
      delivery: 'delivered',
    },
  },
  {
    key: 'reminder_closed',
    label: 'Close Task Reminder (insert)',
    description: 'Append a closed reminder row at 16:48 IST without erasing earlier 16:12 state.',
    table: 'reminders',
    operation: 'insert',
    emittedAt: '2026-12-14T16:48+05:30',
    record: {
      id: 'rem_demo_closed_1',
      org: 'TW',
      room: 'x8a316f1860a0',
      at: '2026-12-14T16:48+05:30',
      task: 'x79d7179279ab',
      owner: 'xac8a486478f2',
      due: '2026-12-14T15:30+05:30',
      status: 'closed',
    },
  },
  {
    key: 'staff_replace',
    label: 'Temporal Staff Role Replace (replace)',
    description: 'Update staff identity cleanly with explicit emitted_at, keeping historical roles intact.',
    table: 'staff',
    operation: 'replace',
    emittedAt: '2026-12-14T16:40+05:30',
    record: {
      id: 'x3a55a8c76652',
      org: 'TW',
      name: 'Arjun Mehta',
      email: 'arjun.mehta@transwave.example',
      role: 'lead',
      active: true,
    },
  },
  {
    key: 'illegal_replace',
    label: 'Test Atomicity: Historical Mail Replace (Rejected 422)',
    description: 'Demonstrates atomic rejection when attempting replace on historical mail table.',
    table: 'mail',
    operation: 'replace',
    emittedAt: '2026-12-14T16:25+05:30',
    record: {
      id: 'xae6c6cc6e6b2',
      org: 'TW',
      room: 'x8a316f1860a0',
      at: '2026-12-14T15:40+05:30',
      sender: 'arjun.mehta@transwave.example',
      to: 'pune.nights@copperleaf.example',
      body: 'Tampered historical mail',
      files: [],
      delivery: 'delivered',
    },
  },
];

export function AutomationPage() {
  const { dataset, sessionEvents, recordSessionEvent } = useWorkspace();
  const { notify } = useToast();

  const healthQuery = useHealthQuery();
  const datasetsQuery = useDatasetsQuery();
  const ingestMutation = useIngestEventMutation(dataset);

  const [eventId, setEventId] = useState('ui_ev_001');
  const [sequence, setSequence] = useState<string>('');
  const [emittedAt, setEmittedAt] = useState('2026-12-14T16:15+05:30');
  const [table, setTable] = useState<(typeof ALLOWED_TABLES)[number]>('mail');
  const [operation, setOperation] = useState<'insert' | 'replace'>('insert');
  const [recordText, setRecordText] = useState(JSON.stringify(PRESETS[0].record, null, 2));

  const [validationError, setValidationError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [pendingEnvelope, setPendingEnvelope] = useState<EventEnvelopeRequest | null>(null);
  const recordTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  function loadPreset(preset: PresetTemplate) {
    setTable(preset.table);
    setOperation(preset.operation);
    setEmittedAt(preset.emittedAt);
    setEventId(`ui_${preset.key}_${sessionEvents.length + 1}`);
    setRecordText(JSON.stringify(preset.record, null, 2));
    setValidationError(null);
  }

  function validateEnvelope(): EventEnvelopeRequest | null {
    let parsedRecord: unknown;
    try {
      parsedRecord = JSON.parse(recordText);
    } catch (err) {
      setValidationError(
        `Record JSON syntax error: ${err instanceof Error ? err.message : 'Invalid JSON'}`
      );
      recordTextareaRef.current?.focus();
      return null;
    }

    const seqNum = sequence.trim() ? Number(sequence.trim()) : null;
    if (sequence.trim() && (!Number.isInteger(seqNum) || (seqNum ?? 0) < 0)) {
      setValidationError('Sequence must be a non-negative integer when provided.');
      return null;
    }

    const candidate = {
      schema_version: '1.0' as const,
      event_id: eventId.trim() || null,
      sequence: seqNum,
      emitted_at: emittedAt.trim() || null,
      table,
      operation,
      record: parsedRecord,
    };

    const checked = EventEnvelopeRequestSchema.safeParse(candidate);
    if (!checked.success) {
      setValidationError(checked.error.issues[0]?.message ?? 'Invalid envelope schema.');
      return null;
    }
    setValidationError(null);
    return checked.data;
  }

  function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    const env = validateEnvelope();
    if (!env) return;
    setPendingEnvelope(env);
    setConfirmOpen(true);
  }

  async function executeIngestion() {
    if (!pendingEnvelope) return;
    setConfirmOpen(false);
    try {
      const resp = await ingestMutation.mutateAsync(pendingEnvelope);
      const outcome: SessionEventRecord['outcome'] = resp.duplicate_replay
        ? 'duplicate_replay'
        : 'accepted';
      recordSessionEvent({
        id: `${Date.now()}-${resp.event_id}`,
        submittedAt: new Date().toISOString(),
        dataset,
        envelope: pendingEnvelope,
        outcome,
        response: resp,
      });
      notify({
        tone: 'success',
        message: resp.duplicate_replay
          ? `Idempotent duplicate replay recorded for ${resp.table}:${resp.record_id}.`
          : `Event ${resp.event_id} accepted (${resp.changed_question_ids.length} question(s) updated).`,
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      recordSessionEvent({
        id: `${Date.now()}-${pendingEnvelope.event_id ?? 'rejected'}`,
        submittedAt: new Date().toISOString(),
        dataset,
        envelope: pendingEnvelope,
        outcome: 'rejected',
        errorCode: apiErr?.code ?? 'ERROR',
        errorDetail: apiErr?.detail ?? (err instanceof Error ? err.message : 'Failed'),
      });
      notify({
        tone: 'danger',
        message: `Event rejected atomically: ${apiErr?.code ?? 'ERROR'}`,
      });
    } finally {
      setPendingEnvelope(null);
    }
  }

  const counts = useMemo(() => {
    const accepted = sessionEvents.filter((e) => e.outcome === 'accepted').length;
    const duplicates = sessionEvents.filter((e) => e.outcome === 'duplicate_replay').length;
    const rejected = sessionEvents.filter((e) => e.outcome === 'rejected').length;
    return { total: sessionEvents.length, accepted, duplicates, rejected };
  }, [sessionEvents]);

  const activeDs = datasetsQuery.data?.datasets.find((d) => d.name === dataset);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Automation Monitor</h1>
          <p className="mt-0.5 text-xs text-muted">
            Versioned <code className="font-mono-id">v1.0</code> incremental event ingestion against{' '}
            <code className="font-mono-id">HardenedRenewalEngine.apply_record()</code>. Updates
            live strictly in memory; source JSONL datasets remain untouched.
          </p>
        </div>
        <StatusBadge tone={healthQuery.data?.ready ? 'success' : 'warning'}>
          {activeDs?.loaded ? `Engine Loaded (${dataset})` : `Lazy Engine Ready (${dataset})`}
        </StatusBadge>
      </div>

      {/* Session Event Telemetry Strip */}
      <div className="grid grid-cols-2 divide-y divide-border overflow-hidden rounded-md border border-border bg-surface sm:grid-cols-4 sm:divide-x sm:divide-y-0">
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
            Session Events
          </div>
          <div className="tabular-nums mt-1 text-2xl font-semibold text-ink">{counts.total}</div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">Accepted</div>
          <div className="tabular-nums mt-1 text-2xl font-semibold text-success">
            {counts.accepted}
          </div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
            Duplicate Replays
          </div>
          <div className="tabular-nums mt-1 text-2xl font-semibold text-primary">
            {counts.duplicates}
          </div>
        </div>
        <div className="px-4 py-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-muted">
            Rejected (Atomic)
          </div>
          <div className="tabular-nums mt-1 text-2xl font-semibold text-danger">
            {counts.rejected}
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Left: Envelope Builder */}
        <div className="min-w-0 lg:col-span-6">
          <Panel
            title={
              <span className="inline-flex items-center gap-2">
                <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
                <span>Submit Event Envelope (v1.0)</span>
              </span>
            }
            subtitle={`Target dataset: ${dataset}`}
          >
            <div className="mb-4">
              <div className="text-xs font-medium text-muted">Scenario Templates</div>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {PRESETS.map((preset) => (
                  <button
                    key={preset.key}
                    type="button"
                    onClick={() => loadPreset(preset)}
                    className="rounded border border-border bg-surface-subtle px-2.5 py-1 text-[11px] font-medium text-ink hover:bg-slate-100"
                    title={preset.description}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>

            <form onSubmit={handleFormSubmit} className="space-y-3" noValidate>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="ev-table" className="block text-xs font-medium text-ink">
                    Target Table
                  </label>
                  <select
                    id="ev-table"
                    value={table}
                    onChange={(e) => setTable(e.target.value as (typeof ALLOWED_TABLES)[number])}
                    className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 font-mono-id text-xs text-ink"
                  >
                    {ALLOWED_TABLES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="ev-op" className="block text-xs font-medium text-ink">
                    Operation
                  </label>
                  <select
                    id="ev-op"
                    value={operation}
                    onChange={(e) => setOperation(e.target.value as 'insert' | 'replace')}
                    className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 font-mono-id text-xs text-ink"
                  >
                    <option value="insert">insert (append-only)</option>
                    <option value="replace">replace (tasks &amp; staff only)</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="ev-id" className="block text-xs font-medium text-ink">
                    Event ID (optional)
                  </label>
                  <input
                    id="ev-id"
                    type="text"
                    value={eventId}
                    onChange={(e) => setEventId(e.target.value)}
                    spellCheck={false}
                    className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 font-mono-id text-xs text-ink"
                  />
                </div>

                <div>
                  <label htmlFor="ev-seq" className="block text-xs font-medium text-ink">
                    Sequence (optional monotonic integer)
                  </label>
                  <input
                    id="ev-seq"
                    type="text"
                    inputMode="numeric"
                    value={sequence}
                    onChange={(e) => setSequence(e.target.value)}
                    placeholder="Leave blank if untracked"
                    className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 font-mono-id text-xs text-ink"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="ev-emitted" className="block text-xs font-medium text-ink">
                  Emitted Timestamp (ISO-8601 aware; required for replace)
                </label>
                <input
                  id="ev-emitted"
                  type="text"
                  value={emittedAt}
                  onChange={(e) => setEmittedAt(e.target.value)}
                  spellCheck={false}
                  className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 font-mono-id text-xs text-ink"
                />
              </div>

              <div>
                <label htmlFor="ev-record" className="block text-xs font-medium text-ink">
                  Record JSON Payload
                </label>
                <textarea
                  ref={recordTextareaRef}
                  id="ev-record"
                  rows={8}
                  value={recordText}
                  onChange={(e) => {
                    setRecordText(e.target.value);
                    if (validationError) setValidationError(null);
                  }}
                  onBlur={() => validateEnvelope()}
                  aria-invalid={Boolean(validationError)}
                  aria-describedby={validationError ? 'ev-validation-error' : undefined}
                  spellCheck={false}
                  className="mt-1 w-full rounded border border-border bg-slate-50 p-2.5 font-mono-id text-xs text-ink"
                />
              </div>

              {validationError && (
                <div
                  id="ev-validation-error"
                  role="alert"
                  className="flex items-start gap-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{validationError}</span>
                </div>
              )}

              <div className="flex items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => loadPreset(PRESETS[0])}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-50"
                >
                  <RotateCcw className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                  Reset Form
                </button>
                <button
                  type="submit"
                  disabled={ingestMutation.isPending}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded bg-primary px-4 py-1.5 text-xs font-medium text-white hover:bg-primary-hover disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  {ingestMutation.isPending ? 'Submitting...' : 'Review & Ingest Event'}
                </button>
              </div>
            </form>
          </Panel>
        </div>

        {/* Right: Session Event Ledger */}
        <div className="min-w-0 lg:col-span-6">
          <Panel
            title="Session Ingestion Audit Log"
            subtitle="Live responses from POST /api/events including changed snapshots"
          >
            {sessionEvents.length === 0 ? (
              <p className="py-8 text-center text-xs text-muted">
                No events ingested during this UI session yet. Choose a template on the left to test
                live re-evaluation or atomic rejection.
              </p>
            ) : (
              <ul className="space-y-3">
                {sessionEvents.map((ev) => (
                  <li
                    key={ev.id}
                    className={`rounded-md border p-3 text-xs ${
                      ev.outcome === 'rejected'
                        ? 'border-red-200 bg-red-50/40'
                        : ev.outcome === 'duplicate_replay'
                        ? 'border-blue-200 bg-blue-50/40'
                        : 'border-emerald-200 bg-emerald-50/40'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {ev.outcome === 'rejected' ? (
                          <StatusBadge tone="danger" icon={<AlertCircle className="h-3 w-3" />}>
                            Rejected ({ev.errorCode})
                          </StatusBadge>
                        ) : ev.outcome === 'duplicate_replay' ? (
                          <StatusBadge tone="primary">Duplicate Replay</StatusBadge>
                        ) : (
                          <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
                            Accepted
                          </StatusBadge>
                        )}
                        <span className="font-mono-id font-semibold text-ink">
                          {ev.envelope.table} · {ev.envelope.operation}
                        </span>
                      </div>
                      <span className="tabular-nums text-[11px] text-muted">
                        {formatTimestampIST(ev.submittedAt)}
                      </span>
                    </div>

                    <p className="mt-1.5 text-ink">
                      {ev.outcome === 'rejected' ? ev.errorDetail : ev.response?.message}
                    </p>

                    {ev.response && ev.response.changed_question_ids.length > 0 && (
                      <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-black/5 pt-2">
                        <span className="text-[11px] font-medium text-muted">
                          Changed snapshots:
                        </span>
                        {ev.response.changed_question_ids.slice(0, 8).map((qid) => (
                          <Link
                            key={qid}
                            to={`/renewals/${qid}`}
                            className="font-mono-id rounded border border-blue-200 bg-white px-1.5 py-0.5 text-[11px] font-semibold text-primary no-underline hover:bg-blue-50"
                          >
                            {qid}
                          </Link>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      {/* Confirmation Dialog before In-Memory Ingestion */}
      <NativeDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Confirm In-Memory Event Ingestion"
        footer={
          <>
            <button
              type="button"
              onClick={() => setConfirmOpen(false)}
              className="min-h-8 rounded border border-border bg-white px-3 py-1 text-xs font-medium text-ink hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={executeIngestion}
              className="min-h-8 rounded bg-primary px-3 py-1 text-xs font-medium text-white hover:bg-primary-hover"
            >
              Submit to POST /api/events
            </button>
          </>
        }
      >
        {pendingEnvelope && (
          <div className="space-y-3 text-xs">
            <p className="text-muted">
              This will submit envelope{' '}
              <code className="font-mono-id text-ink">{pendingEnvelope.event_id ?? 'auto'}</code> to{' '}
              <code className="font-mono-id text-ink">
                POST /api/events?dataset={dataset}
              </code>
              . Original JSONL files on disk remain completely untouched; engine updates are held
              only in API memory.
            </p>
            <pre className="max-h-60 overflow-auto rounded border border-border bg-slate-50 p-3 font-mono-id text-[11px] text-ink">
              {JSON.stringify(pendingEnvelope, null, 2)}
            </pre>
          </div>
        )}
      </NativeDialog>
    </div>
  );
}
