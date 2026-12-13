import { useState } from 'react';
import { Activity, CheckCircle2, FileText, RefreshCw, ShieldCheck } from 'lucide-react';
import { ApiErrorState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { StatusBadge } from '../../components/ui/Badge';
import { DataRow, Panel } from '../../components/ui/Panel';
import { formatNumber } from '../../lib/formatters';
import { useDatasetsQuery, useHealthQuery } from '../../lib/queries';

// Verified historical verification reports recorded on disk in workspace artifacts
// (FINAL_TEST_REPORT.md, FINAL_FRONTEND_QA.md, pilot_report.json, rollout_report.json, PERFORMANCE_REPORT.md).
// Explicitly displayed as Historical Report Artifacts — never misrepresented as live browser runs.
const RECORDED_TEST_REPORTS = [
  {
    suite: 'Core, Hardened, Incremental & Pipeline Unit Suite',
    command: 'python -m unittest discover -s tests -v',
    artifact: 'FINAL_TEST_REPORT.md',
    result: '41/41 PASS',
    notes: 'Covers temporal privacy, withdrawn sanitization, bps arithmetic, --input-dir, and atomic replay.',
  },
  {
    suite: 'FastAPI Backend Security & API Suite',
    command: '.\\.venv-api\\Scripts\\python.exe -m unittest discover -s backend/tests -v',
    artifact: 'FINAL_FRONTEND_QA.md',
    result: '22/22 PASS',
    notes: 'Verifies viewer context, paginated admin viewer discovery (>250 rollout), dataset-wide filters, and isolation.',
  },
  {
    suite: 'Frontend React & Accessibility Test Suite',
    command: 'npm test (inside frontend/)',
    artifact: 'FINAL_FRONTEND_QA.md',
    result: '13/13 PASS',
    notes: 'Verifies single-viewer non-impersonation, operator directory pagination, server filters, Time Travel, and drafts.',
  },
  {
    suite: 'Official Checker — Pilot (1,000)',
    command: 'python pipeline_runner.py --dataset pilot --check',
    artifact: 'pilot_report.json',
    result: '121/121 | 605/605 groups | 20.00/20 PASS',
    notes: 'Byte-identical SHA-256 (8ef8892e24874f3a) vs protected baseline renewal_solver.py.',
  },
  {
    suite: 'Official Checker — Rollout (10,000)',
    command: 'python pipeline_runner.py --dataset rollout --check',
    artifact: 'rollout_report.json',
    result: '1201/1201 | 6005/6005 groups | 20.00/20 PASS',
    notes: 'Byte-identical SHA-256 (89d17793dd50faa3) vs protected baseline renewal_solver.py.',
  },
] as const;

const RECORDED_BENCHMARKS = [
  {
    dataset: 'Pilot (1,000 / 121 queries)',
    inputLoad: '0.009s',
    indexBuild: '0.014s',
    totalRun: '0.032s',
    warmP95: '0.064 ms',
    peakRss: '22.28 MiB',
    incrementalQuery: '0.108 ms',
    pipelineValidated: '2,252 rows / 0 rejected',
  },
  {
    dataset: 'Rollout (10,000 / 1,201 queries)',
    inputLoad: '0.085s',
    indexBuild: '0.172s',
    totalRun: '0.360s',
    warmP95: '0.136 ms',
    peakRss: '58.35 MiB',
    incrementalQuery: '0.093 ms',
    pipelineValidated: '22,494 rows / 0 rejected',
  },
] as const;

export function SystemHealthPage() {
  const healthQuery = useHealthQuery();
  const datasetsQuery = useDatasetsQuery();
  const [lastPingMs, setLastPingMs] = useState<number | null>(null);
  const [lastPingAt, setLastPingAt] = useState<string | null>(null);

  async function runLivePing() {
    const start = performance.now();
    await Promise.all([healthQuery.refetch(), datasetsQuery.refetch()]);
    setLastPingMs(Math.round(performance.now() - start));
    setLastPingAt(new Date().toLocaleTimeString());
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">System Health & Audit</h1>
          <p className="mt-0.5 text-xs text-muted">
            Live FastAPI readiness separated strictly from recorded workspace verification
            artifacts.
          </p>
        </div>

        <button
          type="button"
          onClick={runLivePing}
          disabled={healthQuery.isFetching || datasetsQuery.isFetching}
          className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${healthQuery.isFetching ? 'animate-spin' : ''}`}
            aria-hidden="true"
          />
          Verify Live Backend Now
        </button>
      </div>

      {/* SECTION 1: Live Session Telemetry */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title={
            <span className="inline-flex items-center gap-2">
              <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>Live API Readiness (Current Session)</span>
            </span>
          }
          subtitle="Queried live via GET /api/health"
          actions={
            healthQuery.data?.ready ? (
              <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
                Live Session: Ready
              </StatusBadge>
            ) : healthQuery.isLoading ? (
              <StatusBadge tone="neutral">Checking</StatusBadge>
            ) : (
              <StatusBadge tone="danger">Offline</StatusBadge>
            )
          }
        >
          {healthQuery.isLoading ? (
            <LoadingSkeleton rows={4} />
          ) : healthQuery.isError ? (
            <ApiErrorState error={healthQuery.error} onRetry={() => healthQuery.refetch()} />
          ) : healthQuery.data ? (
            <dl>
              <DataRow label="Application" value={healthQuery.data.application} />
              <DataRow label="API Version" value={healthQuery.data.version} mono />
              <DataRow
                label="Loaded Engines (Memory)"
                value={
                  healthQuery.data.loaded_datasets.length
                    ? healthQuery.data.loaded_datasets.join(', ')
                    : 'None yet (lazy initialized on request)'
                }
                mono
              />
              <DataRow
                label="Available Datasets"
                value={healthQuery.data.available_datasets.join(', ')}
                mono
              />
              <DataRow
                label="Manual Ping Latency"
                value={lastPingMs !== null ? `${lastPingMs} ms at ${lastPingAt}` : 'Initial mount'}
                tabular
              />
            </dl>
          ) : null}
        </Panel>

        <Panel
          title="Dataset Inventory & Engine Initialization (Live)"
          subtitle="Actual JSONL counts reported by GET /api/datasets"
        >
          {datasetsQuery.isLoading ? (
            <LoadingSkeleton rows={4} />
          ) : datasetsQuery.isError ? (
            <ApiErrorState error={datasetsQuery.error} onRetry={() => datasetsQuery.refetch()} />
          ) : (
            <div className="space-y-3">
              {(datasetsQuery.data?.datasets ?? []).map((ds) => (
                <div
                  key={ds.name}
                  className="rounded border border-border bg-surface-subtle p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-ink uppercase">
                      {ds.name} ({ds.size_label} staff scale)
                    </span>
                    <StatusBadge tone={ds.loaded ? 'success' : 'neutral'}>
                      {ds.loaded ? 'Engine Cached in Memory' : 'Lazy / Unloaded'}
                    </StatusBadge>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 tabular-nums text-muted">
                    <span>
                      Questions: <strong className="text-ink">{formatNumber(ds.question_count)}</strong>
                    </span>
                    <span>
                      Domain Records:{' '}
                      <strong className="text-ink">{formatNumber(ds.total_table_records)}</strong>
                    </span>
                    <span>
                      Mail: <strong className="text-ink">{formatNumber(ds.record_counts['mail'])}</strong>
                    </span>
                    <span>
                      Documents:{' '}
                      <strong className="text-ink">{formatNumber(ds.record_counts['documents'])}</strong>
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      {/* SECTION 2: Recorded Historical Reports (explicitly distinguished from live execution) */}
      <Panel
        title={
          <span className="inline-flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" aria-hidden="true" />
            <span>Recorded Workspace Verification Artifacts (Pre-Session Reports)</span>
          </span>
        }
        subtitle="Captured directly from FINAL_TEST_REPORT.md, FINAL_ENGINE_AUDIT.md, pilot_report.json & rollout_report.json. Not executed in the browser."
        actions={
          <StatusBadge tone="neutral" icon={<ShieldCheck className="h-3 w-3" />}>
            Historical Report Artifact
          </StatusBadge>
        }
      >
        <div className="space-y-4">
          <div className="overflow-x-auto rounded border border-border">
            <table className="w-full min-w-[680px] border-collapse text-left text-xs">
              <thead className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wide text-muted">
                <tr>
                  <th scope="col" className="px-3.5 py-2.5">
                    Verification Suite
                  </th>
                  <th scope="col" className="px-3.5 py-2.5">
                    Recorded Result
                  </th>
                  <th scope="col" className="px-3.5 py-2.5">
                    Source Report
                  </th>
                  <th scope="col" className="px-3.5 py-2.5">
                    Scope & Command
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {RECORDED_TEST_REPORTS.map((row) => (
                  <tr key={row.suite}>
                    <td className="px-3.5 py-2.5 font-medium text-ink">{row.suite}</td>
                    <td className="px-3.5 py-2.5">
                      <StatusBadge tone="success">{row.result}</StatusBadge>
                    </td>
                    <td className="px-3.5 py-2.5 font-mono-id text-muted">{row.artifact}</td>
                    <td className="px-3.5 py-2.5 text-muted">
                      <div>{row.notes}</div>
                      <code className="font-mono-id mt-0.5 block text-[10px] text-slate-500">
                        {row.command}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
              Recorded Engine &amp; Pipeline Benchmarks (benchmark_hardened.py &amp; pipeline_runner.py)
            </h3>
            <div className="overflow-x-auto rounded border border-border">
              <table className="w-full min-w-[680px] border-collapse text-left text-xs">
                <thead className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wide text-muted">
                  <tr>
                    <th scope="col" className="px-3.5 py-2">
                      Dataset
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Input Load
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Index Build
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Total Batch
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Warm p95 Lookup
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Incremental Update
                    </th>
                    <th scope="col" className="px-3.5 py-2 text-right">
                      Peak RSS
                    </th>
                    <th scope="col" className="px-3.5 py-2">
                      Pipeline Run
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white tabular-nums">
                  {RECORDED_BENCHMARKS.map((bm) => (
                    <tr key={bm.dataset}>
                      <td className="px-3.5 py-2 font-medium text-ink">{bm.dataset}</td>
                      <td className="px-3.5 py-2 text-right text-ink">{bm.inputLoad}</td>
                      <td className="px-3.5 py-2 text-right text-ink">{bm.indexBuild}</td>
                      <td className="px-3.5 py-2 text-right text-ink">{bm.totalRun}</td>
                      <td className="px-3.5 py-2 text-right font-semibold text-success">
                        {bm.warmP95}
                      </td>
                      <td className="px-3.5 py-2 text-right text-ink">{bm.incrementalQuery}</td>
                      <td className="px-3.5 py-2 text-right text-ink">{bm.peakRss}</td>
                      <td className="px-3.5 py-2 text-muted">{bm.pipelineValidated}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </Panel>
    </div>
  );
}
