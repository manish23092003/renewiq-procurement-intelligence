import React, { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Lock, Search, ShieldCheck, X } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { ApiErrorState, EmptyState, LoadingSkeleton } from '../../components/feedback/FeedbackStates';
import { SortableTable, TableColumn } from '../../components/tables/SortableTable';
import {
  ActionBadge,
  AuthorizationBadge,
  ReservationBadge,
  StatusBadge,
} from '../../components/ui/Badge';
import { QuestionListItem, QuestionSortDir, QuestionSortField } from '../../lib/api/schemas';
import { formatNumber, formatTimestampIST } from '../../lib/formatters';
import { useQuestionsQuery } from '../../lib/queries';

export function RenewalsPage() {
  const navigate = useNavigate();
  const {
    dataset,
    scopeMode,
    setScopeMode,
    selectedOrg,
    selectedViewer,
    viewerContextError,
    refetchViewerContext,
  } = useWorkspace();

  const [limit, setLimit] = useState<number>(50);
  const [offset, setOffset] = useState<number>(0);
  const [searchInput, setSearchInput] = useState<string>('');
  const [debouncedSearch, setDebouncedSearch] = useState<string>('');
  const [serverTaskFilter, setServerTaskFilter] = useState<string | null>(null);

  const [actionFilter, setActionFilter] = useState<string>('all');
  const [stateFilter, setStateFilter] = useState<string>('all');
  const [riskFilter, setRiskFilter] = useState<string>('all');
  const [accessFilter, setAccessFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<QuestionSortField>('at');
  const [sortDir, setSortDir] = useState<QuestionSortDir>('asc');

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const trimmed = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== trimmed) {
          setOffset(0);
        }
        return trimmed;
      });
    }, 150);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    setOffset(0);
  }, [dataset, scopeMode, selectedOrg, selectedViewer]);

  const query = useQuestionsQuery(dataset, {
    limit,
    offset,
    task: serverTaskFilter,
    org: scopeMode === 'viewer' ? selectedOrg : null,
    viewer: scopeMode === 'viewer' ? selectedViewer : null,
    action: actionFilter === 'all' ? null : actionFilter,
    state: stateFilter === 'all' ? null : stateFilter,
    risk: riskFilter === 'all' ? null : riskFilter,
    authorized: accessFilter === 'all' ? null : accessFilter === 'authorized',
    search: debouncedSearch || null,
    sort_by: sortBy,
    sort_dir: sortDir,
    enabled: scopeMode === 'viewer' ? Boolean(selectedOrg && selectedViewer) : true,
  });

  const rows = query.data?.items ?? [];

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = searchInput.trim();
    setDebouncedSearch(cleaned);
    setOffset(0);
  }

  function clearFilters() {
    setSearchInput('');
    setDebouncedSearch('');
    setServerTaskFilter(null);
    setActionFilter('all');
    setStateFilter('all');
    setRiskFilter('all');
    setAccessFilter('all');
    setSortBy('at');
    setSortDir('asc');
    setOffset(0);
  }

  const columns: TableColumn<QuestionListItem>[] = [
    {
      key: 'id',
      label: 'Question ID',
      sortable: true,
      render: (r) => (
        <div>
          <span className="font-mono-id text-xs font-semibold text-primary">{r.id}</span>
          {r.text ? (
            <p className="mt-0.5 max-w-xs truncate text-xs text-muted">{r.text}</p>
          ) : (
            <p className="mt-0.5 text-[11px] italic text-slate-400">
              Task details hidden (unauthorized)
            </p>
          )}
        </div>
      ),
    },
    {
      key: 'task',
      label: 'Task / Viewer',
      sortable: true,
      render: (r) => (
        <div className="font-mono-id text-xs">
          <div className="text-ink">{r.task ?? '—'}</div>
          <div className="text-[11px] text-muted">
            {r.org} · {r.viewer}
          </div>
        </div>
      ),
    },
    {
      key: 'at',
      label: 'Snapshot (IST)',
      sortable: true,
      render: (r) => (
        <time dateTime={r.at} className="tabular-nums text-xs text-ink whitespace-nowrap">
          {formatTimestampIST(r.at)}
        </time>
      ),
    },
    {
      key: 'authorized',
      label: 'Access',
      sortable: true,
      render: (r) => <AuthorizationBadge authorized={r.authorized} />,
    },
    {
      key: 'state',
      label: 'Reservation',
      sortable: true,
      render: (r) =>
        r.decision_summary ? (
          <ReservationBadge state={r.decision_summary.state} />
        ) : (
          <span className="text-xs text-muted">—</span>
        ),
    },
    {
      key: 'risk',
      label: 'Financial Risk',
      sortable: true,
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
      render: (r) =>
        r.decision_summary ? (
          <ActionBadge action={r.decision_summary.action} />
        ) : (
          <span className="text-xs text-muted">—</span>
        ),
    },
  ];

  const total = query.data?.total ?? 0;
  const currentPage = Math.floor(offset / limit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  const rangeStart = rows.length > 0 ? offset + 1 : 0;
  const rangeEnd = Math.min(offset + rows.length, total);

  const hasActiveFilters = Boolean(
    serverTaskFilter ||
      searchInput ||
      actionFilter !== 'all' ||
      stateFilter !== 'all' ||
      riskFilter !== 'all' ||
      accessFilter !== 'all'
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Procurement Renewals</h1>
          <p className="mt-0.5 text-xs text-muted">
            Dataset-wide server filtering, stable sorting, and point-in-time evaluation across{' '}
            <code className="font-mono-id">{dataset}</code>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          {query.isFetching && !query.isLoading && (
            <span className="text-[11px] font-medium text-primary">Updating…</span>
          )}
          <span className="tabular-nums">
            Showing{' '}
            <strong className="text-ink">
              {formatNumber(rangeStart)}–{formatNumber(rangeEnd)}
            </strong>{' '}
            of <strong className="text-ink">{formatNumber(total)}</strong> matching records
          </span>
        </div>
      </div>

      {/* Explicit scope reminder */}
      <div
        className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-3.5 py-2 text-xs ${
          scopeMode === 'admin_demo_overview'
            ? 'border-blue-200 bg-blue-50/70 text-blue-950'
            : 'border-emerald-200 bg-emerald-50/60 text-emerald-950'
        }`}
      >
        <div className="flex items-center gap-2">
          {scopeMode === 'admin_demo_overview' ? (
            <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
          ) : (
            <Lock className="h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
          )}
          <span>
            {scopeMode === 'admin_demo_overview' ? (
              <>
                <strong>Operator Dataset-Wide Filter Mode:</strong> Filtering across all rooms &
                viewers in <code className="font-mono-id">{dataset}</code>.
              </>
            ) : (
              <>
                <strong>Viewer-Scoped Table:</strong> Filtering strictly within{' '}
                <code className="font-mono-id">
                  {selectedOrg || '…'} / {selectedViewer || '…'}
                </code>
                . Other organizations and rooms are excluded.
              </>
            )}
          </span>
        </div>
        {scopeMode === 'admin_demo_overview' && (
          <button
            type="button"
            onClick={() => setScopeMode('viewer')}
            className="rounded border border-blue-300 bg-white px-2 py-0.5 text-[11px] font-medium text-blue-900 hover:bg-blue-50"
          >
            Return to Viewer Scope
          </button>
        )}
      </div>

      {/* Dataset-wide server search and filters */}
      <div role="search">
        <form
          onSubmit={handleSearchSubmit}
          className="grid gap-3 rounded-md border border-border bg-surface p-3.5 sm:grid-cols-2 lg:grid-cols-6"
        >
          <div className="sm:col-span-2">
            <label htmlFor="renewals-search" className="block text-xs font-medium text-muted">
              Search question, task, viewer, or prompt text
            </label>
            <div className="relative mt-1 flex items-center gap-1.5">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute top-2.5 left-2.5 h-3.5 w-3.5 text-muted"
                  aria-hidden="true"
                />
                <input
                  id="renewals-search"
                  type="search"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="e.g. x29e267e6f08b, x79d7179279ab, Kavya"
                  spellCheck={false}
                  autoCapitalize="none"
                  className="min-h-9 w-full rounded border border-border bg-white py-1.5 pr-3 pl-8 text-xs text-ink"
                />
              </div>
              {searchInput.trim().startsWith('x') && (
                <button
                  type="button"
                  onClick={() => {
                    setServerTaskFilter(searchInput.trim());
                    setSearchInput('');
                    setDebouncedSearch('');
                    setOffset(0);
                  }}
                  className="min-h-9 shrink-0 rounded border border-border bg-surface-subtle px-2.5 text-xs font-medium text-ink hover:bg-slate-100"
                >
                  Filter Task ID
                </button>
              )}
            </div>
          </div>

          <div>
            <label htmlFor="filter-action" className="block text-xs font-medium text-muted">
              Next Action
            </label>
            <select
              id="filter-action"
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setOffset(0);
              }}
              className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="all">All actions</option>
              <option value="request_hold">Request Hold</option>
              <option value="review_price">Review Price</option>
              <option value="pause_contact">Pause Contact</option>
              <option value="escalate">Escalate</option>
              <option value="closed">Closed</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-state" className="block text-xs font-medium text-muted">
              Reservation
            </label>
            <select
              id="filter-state"
              value={stateFilter}
              onChange={(e) => {
                setStateFilter(e.target.value);
                setOffset(0);
              }}
              className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="all">All states</option>
              <option value="open">Open</option>
              <option value="late">Late</option>
              <option value="overdue">Overdue</option>
              <option value="reserved">Reserved</option>
              <option value="expired">Expired</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-risk" className="block text-xs font-medium text-muted">
              Financial Risk
            </label>
            <select
              id="filter-risk"
              value={riskFilter}
              onChange={(e) => {
                setRiskFilter(e.target.value);
                setOffset(0);
              }}
              className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="all">All risk levels</option>
              <option value="over_limit">Over limit</option>
              <option value="within_limit">Within limit</option>
              <option value="missing_price_or_policy">Missing price or policy</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-access" className="block text-xs font-medium text-muted">
              Authorization
            </label>
            <select
              id="filter-access"
              value={accessFilter}
              onChange={(e) => {
                setAccessFilter(e.target.value);
                setOffset(0);
              }}
              className="mt-1 min-h-9 w-full rounded border border-border bg-white px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="all">All snapshots</option>
              <option value="authorized">Authorized only</option>
              <option value="restricted">Restricted only</option>
            </select>
          </div>

          {hasActiveFilters && (
            <div className="flex items-center justify-between border-t border-slate-100 pt-2 sm:col-span-2 lg:col-span-6">
              <div className="text-xs text-muted">
                {serverTaskFilter && (
                  <span>
                    Exact task filter:{' '}
                    <code className="font-mono-id font-semibold text-ink">{serverTaskFilter}</code>
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={clearFilters}
                className="inline-flex min-h-7 items-center gap-1 rounded px-2 text-xs font-medium text-primary hover:bg-blue-50"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                Reset all filters
              </button>
            </div>
          )}
        </form>
      </div>

      {scopeMode === 'viewer' && viewerContextError ? (
        <ApiErrorState error={viewerContextError} onRetry={refetchViewerContext} />
      ) : query.isLoading || (scopeMode === 'viewer' && !selectedOrg) ? (
        <LoadingSkeleton rows={8} />
      ) : query.isError ? (
        <ApiErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : (
        <>
          <SortableTable
            caption={`Procurement renewal questions in ${dataset} dataset`}
            rows={rows}
            columns={columns}
            rowKey={(r) => r.id}
            sortKey={sortBy === 'default' ? null : sortBy}
            sortDirection={sortDir}
            onSortChange={(colKey, nextDir) => {
              setSortBy(colKey as QuestionSortField);
              setSortDir(nextDir);
              setOffset(0);
            }}
            onRowClick={(row) => navigate(`/renewals/${row.id}`)}
            emptyFallback={
              <EmptyState
                title="No matching renewals found"
                description="Adjust your search term, task filter, or status dropdowns."
                action={
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="rounded border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-50"
                  >
                    Clear filters
                  </button>
                }
              />
            }
          />

          {/* Pagination bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface px-4 py-2.5 text-xs">
            <div className="flex items-center gap-2 text-muted">
              <label htmlFor="page-size-select">Rows per page</label>
              <select
                id="page-size-select"
                value={limit}
                onChange={(e) => {
                  setLimit(Number(e.target.value));
                  setOffset(0);
                }}
                className="min-h-8 rounded border border-border bg-white px-2 py-1 text-xs text-ink"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
                <option value={250}>250</option>
                <option value={500}>500</option>
              </select>
            </div>

            <div className="flex items-center gap-2 tabular-nums">
              <span className="text-muted">
                Page <strong className="text-ink">{currentPage}</strong> of {totalPages}
              </span>
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="inline-flex min-h-8 items-center gap-1 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset(offset + limit)}
                className="inline-flex min-h-8 items-center gap-1 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
