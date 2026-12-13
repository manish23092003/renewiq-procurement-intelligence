import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  FileCheck2,
  History,
  LayoutDashboard,
  Lock,
  Menu,
  Search,
  ShieldCheck,
  UserCheck,
  X,
} from 'lucide-react';
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useWorkspace } from '../../app/workspaceContext';
import { DatasetKey } from '../../lib/api/schemas';
import { formatNumber } from '../../lib/formatters';
import { useAdminViewersQuery, useDatasetsQuery, useHealthQuery } from '../../lib/queries';
import { ApiErrorState, EmptyState, LoadingSkeleton } from '../feedback/FeedbackStates';
import { StatusBadge } from '../ui/Badge';
import { NativeDialog } from '../ui/NativeDialog';

const NAV_ITEMS = [
  { to: '/overview', label: 'Command Center', icon: LayoutDashboard },
  { to: '/renewals', label: 'Renewals', icon: FileCheck2 },
  { to: '/automation', label: 'Automation', icon: Activity },
  { to: '/system', label: 'System Health', icon: ShieldCheck },
] as const;

export function AppShell() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { questionId } = useParams();
  const {
    dataset,
    setDataset,
    scopeMode,
    setScopeMode,
    selectedOrg,
    selectedViewer,
    viewerName,
    viewerRole,
    viewerAuthorizedCount,
    viewerTotalCount,
    viewerContextLoading,
    viewerContextError,
    refetchViewerContext,
    setViewerIdentity,
    resetViewerIdentity,
  } = useWorkspace();

  const healthQuery = useHealthQuery();
  const datasetsQuery = useDatasetsQuery();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [scopeDialogOpen, setScopeDialogOpen] = useState(false);
  const [dirSearchInput, setDirSearchInput] = useState('');
  const [dirDebouncedSearch, setDirDebouncedSearch] = useState('');
  const [dirOrgFilter, setDirOrgFilter] = useState('');
  const [dirOffset, setDirOffset] = useState(0);
  const dirLimit = 20;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDirDebouncedSearch(dirSearchInput.trim());
      setDirOffset(0);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [dirSearchInput]);

  useEffect(() => {
    setDirOffset(0);
  }, [dataset, dirOrgFilter]);

  const adminViewersQuery = useAdminViewersQuery(dataset, {
    limit: dirLimit,
    offset: dirOffset,
    org: dirOrgFilter.trim() || null,
    search: dirDebouncedSearch || null,
    enabled: scopeDialogOpen && scopeMode === 'admin_demo_overview',
  });

  const datasetList = datasetsQuery.data?.datasets ?? [];
  const activeDatasetMeta = datasetList.find((d) => d.name === dataset);

  const breadcrumbs = useMemo(() => {
    const crumbs: Array<{ label: string; to?: string }> = [{ label: 'RenewIQ', to: '/overview' }];
    if (pathname.startsWith('/overview')) {
      crumbs.push({ label: 'Command Center' });
    } else if (pathname.startsWith('/renewals')) {
      crumbs.push({ label: 'Renewals', to: '/renewals' });
      if (questionId) {
        crumbs.push({ label: questionId, to: `/renewals/${questionId}` });
        if (pathname.endsWith('/timeline')) crumbs.push({ label: 'Time Travel' });
        else if (pathname.endsWith('/evidence')) crumbs.push({ label: 'Evidence Explorer' });
        else if (pathname.endsWith('/explain')) crumbs.push({ label: 'Decision Explanation' });
        else if (pathname.endsWith('/actions')) crumbs.push({ label: 'Safe Action Center' });
        else crumbs.push({ label: 'Decision Detail' });
      }
    } else if (pathname.startsWith('/automation')) {
      crumbs.push({ label: 'Automation Monitor' });
    } else if (pathname.startsWith('/system')) {
      crumbs.push({ label: 'System Health' });
    }
    return crumbs;
  }, [pathname, questionId]);

  function handleDatasetChange(next: DatasetKey) {
    setDataset(next);
    if (questionId) {
      navigate('/renewals');
    }
  }

  function openScopeDialog() {
    setScopeDialogOpen(true);
  }

  const renderSidebar = (isMobile: boolean) => (
    <div className="flex h-full flex-col bg-navy-950 text-slate-100">
      <div className="flex h-14 items-center justify-between border-b border-white/10 px-4">
        <Link
          to="/overview"
          onClick={() => setMobileNavOpen(false)}
          className="flex items-center gap-2.5 text-white no-underline"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded bg-primary text-xs font-bold tracking-tight text-white">
            RQ
          </span>
          <div>
            <div className="text-sm font-semibold tracking-tight leading-none">RenewIQ</div>
            <div className="mt-0.5 text-[10px] font-medium uppercase tracking-wider text-slate-300">
              Procurement Control
            </div>
          </div>
        </Link>
        {isMobile && (
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation menu"
            className="rounded p-1.5 text-slate-300 hover:bg-white/10 hover:text-white"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav aria-label={isMobile ? 'Mobile navigation' : 'Primary'} className="flex-1 space-y-1 px-2.5 py-4">
        <div className="px-2 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Workspace
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isRenewalsActive = item.to === '/renewals' && pathname.startsWith('/renewals');
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileNavOpen(false)}
              className={({ isActive }) =>
                `flex min-h-9 items-center gap-2.5 rounded px-2.5 py-2 text-sm font-medium transition-colors ${
                  isActive || isRenewalsActive
                    ? 'bg-navy-800 text-white shadow-xs'
                    : 'text-slate-300 hover:bg-navy-900 hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}

        {dataset === 'pilot' && (
          <div className="mt-6 border-t border-white/10 pt-4">
            <div className="px-2 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Signature Demo
            </div>
            <Link
              to="/renewals/x29e267e6f08b/timeline"
              onClick={() => setMobileNavOpen(false)}
              className={`flex min-h-9 items-center gap-2.5 rounded px-2.5 py-2 text-xs font-medium transition-colors ${
                pathname === '/renewals/x29e267e6f08b/timeline'
                  ? 'bg-navy-800 text-white'
                  : 'text-slate-300 hover:bg-navy-900 hover:text-white'
              }`}
            >
              <History className="h-4 w-4 shrink-0 text-blue-300" aria-hidden="true" />
              <div>
                <div className="leading-tight">Pune 5 PM Time Travel</div>
                <div className="font-mono-id mt-0.5 text-[10px] text-slate-400">
                  4:12 PM · x29e267e6f08b
                </div>
              </div>
            </Link>
          </div>
        )}
      </nav>

      <div className="border-t border-white/10 p-3 text-xs text-slate-300">
        <div className="flex items-center justify-between gap-2">
          <span className="text-slate-400">Backend Engine</span>
          {healthQuery.isSuccess && healthQuery.data.ready ? (
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400" aria-hidden="true" />
              Ready v{healthQuery.data.version}
            </span>
          ) : healthQuery.isLoading ? (
            <span className="text-slate-300">Checking...</span>
          ) : (
            <span className="inline-flex items-center gap-1.5 font-medium text-red-300">
              <span className="h-2 w-2 rounded-full bg-red-400" aria-hidden="true" />
              Offline
            </span>
          )}
        </div>
        <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-slate-400">
          <span>Active Dataset</span>
          <span className="font-mono-id text-slate-200">
            {dataset} ({activeDatasetMeta ? formatNumber(activeDatasetMeta.question_count) : '…'} q)
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      <a
        href="#main-content"
        className="visually-hidden fixed top-2 left-2 z-50 rounded bg-navy-950 px-3 py-2 text-xs font-semibold text-white shadow"
      >
        Skip to main content
      </a>

      {/* Desktop persistent navy navigation rail */}
      <aside className="hidden lg:block lg:w-60 lg:shrink-0">{renderSidebar(false)}</aside>

      {/* Mobile slide-over navigation */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/50"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-50 w-64 max-w-[85vw] shrink-0">{renderSidebar(true)}</div>
        </div>
      )}

      {/* Workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-border bg-surface px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded border border-border text-ink hover:bg-slate-50 lg:hidden"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>

            <nav aria-label="Breadcrumb" className="min-w-0">
              <ol className="flex flex-wrap items-center gap-1 text-xs text-muted">
                {breadcrumbs.map((crumb, idx) => {
                  const isLast = idx === breadcrumbs.length - 1;
                  return (
                    <li key={`${crumb.label}-${idx}`} className="flex items-center gap-1">
                      {idx > 0 && (
                        <ChevronRight className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                      )}
                      {crumb.to && !isLast ? (
                        <Link
                          to={crumb.to}
                          className="font-medium text-muted hover:text-ink no-underline"
                        >
                          {crumb.label}
                        </Link>
                      ) : (
                        <span
                          aria-current={isLast ? 'page' : undefined}
                          className={`truncate ${
                            crumb.label.startsWith('x') ? 'font-mono-id' : ''
                          } font-semibold text-ink`}
                        >
                          {crumb.label}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ol>
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Dataset selector */}
            <div className="flex items-center gap-1.5">
              <label htmlFor="global-dataset-select" className="text-xs font-medium text-muted">
                <span className="inline-flex items-center gap-1">
                  <Database className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="sr-only sm:not-sr-only">Dataset</span>
                </span>
              </label>
              <select
                id="global-dataset-select"
                value={dataset}
                onChange={(e) => handleDatasetChange(e.target.value as DatasetKey)}
                className="min-h-8 rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink"
              >
                <option value="pilot">
                  Pilot ({datasetList.find((d) => d.name === 'pilot')?.question_count ?? 121} queries)
                </option>
                <option value="rollout">
                  Rollout ({formatNumber(datasetList.find((d) => d.name === 'rollout')?.question_count ?? 1201)} queries)
                </option>
              </select>
            </div>

            {/* Scope context trigger */}
            <button
              type="button"
              onClick={openScopeDialog}
              className="inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-surface-subtle px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-100"
            >
              {scopeMode === 'admin_demo_overview' ? (
                <>
                  <ShieldCheck className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                  <span>Operator Overview Mode</span>
                </>
              ) : (
                <>
                  <Lock className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                  <span>
                    Viewer: {selectedOrg || '…'} /{' '}
                    <span className="font-mono-id">{selectedViewer || 'resolving'}</span>
                  </span>
                </>
              )}
            </button>
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 sm:px-6">
          <Outlet />
        </main>

        <footer className="border-t border-border bg-surface px-4 py-2.5 text-[11px] text-muted sm:px-6">
          <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-2">
            <span>
              RenewIQ Deterministic Engine • FastAPI source-of-truth • Zero client-side financial
              recalculation
            </span>
            <span className="inline-flex items-center gap-1.5 tabular-nums">
              <Clock className="h-3 w-3" aria-hidden="true" />
              All timestamps rendered in IST (+05:30)
            </span>
          </div>
        </footer>
      </div>

      {/* Viewer / Operator Boundary Configuration Dialog */}
      <NativeDialog
        open={scopeDialogOpen}
        onClose={() => setScopeDialogOpen(false)}
        title="Summary Scope & Access Context"
        maxWidthClass={scopeMode === 'admin_demo_overview' ? 'max-w-2xl' : 'max-w-lg'}
        footer={
          <button
            type="button"
            onClick={() => setScopeDialogOpen(false)}
            className="min-h-8 rounded border border-border bg-white px-3 py-1 text-xs font-medium text-ink hover:bg-slate-50"
          >
            Done
          </button>
        }
      >
        <div className="space-y-4">
          <p className="text-xs leading-relaxed text-muted">
            RenewIQ enforces strict single-viewer and organization isolation on ordinary sessions (
            <code className="font-mono-id">GET /api/viewer/context</code> and{' '}
            <code className="font-mono-id">GET /api/summary</code>). Cross-room aggregation and
            complete viewer discovery require explicit Local Demo Operator Mode.
          </p>

          <div className="rounded border border-border bg-surface-subtle p-3 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-ink">1. Active Viewer Session</span>
              <StatusBadge tone={scopeMode === 'viewer' ? 'success' : 'neutral'}>
                {scopeMode === 'viewer' ? 'Active' : 'Inactive'}
              </StatusBadge>
            </div>

            {viewerContextLoading ? (
              <LoadingSkeleton rows={2} />
            ) : viewerContextError ? (
              <ApiErrorState
                error={viewerContextError}
                onRetry={() => {
                  resetViewerIdentity();
                  refetchViewerContext();
                }}
              />
            ) : (
              <div className="rounded border border-border bg-white p-2.5 text-xs space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-ink">
                    {viewerName ?? selectedViewer ?? 'Resolving…'}
                    {viewerRole ? (
                      <span className="ml-1.5 font-normal text-muted">({viewerRole})</span>
                    ) : null}
                  </span>
                  <span className="tabular-nums text-[11px] font-medium text-muted">
                    {formatNumber(viewerAuthorizedCount)}/{formatNumber(viewerTotalCount)} authorized
                  </span>
                </div>
                <div className="font-mono-id text-[11px] text-muted">
                  Org: <span className="text-ink">{selectedOrg || '—'}</span> · Viewer:{' '}
                  <span className="text-ink">{selectedViewer || '—'}</span>
                </div>
                <p className="text-[11px] text-muted">
                  Ordinary sessions bind exclusively to this active identity with zero sibling or
                  cross-org viewer switching.
                </p>
              </div>
            )}

            {scopeMode !== 'viewer' && (
              <button
                type="button"
                onClick={() => {
                  setScopeMode('viewer');
                  setScopeDialogOpen(false);
                }}
                className="min-h-8 rounded bg-primary px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-hover"
              >
                Switch back to Viewer Scope
              </button>
            )}
          </div>

          <div className="rounded border border-amber-200 bg-amber-50/60 p-3 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-amber-950">
                2. Local Demo Operator Mode
              </span>
              <StatusBadge tone={scopeMode === 'admin_demo_overview' ? 'primary' : 'neutral'}>
                {scopeMode === 'admin_demo_overview' ? 'Active' : 'Restricted'}
              </StatusBadge>
            </div>
            <p className="text-xs text-amber-900">
              Unlocks dataset-wide authorized summaries (<code className="font-mono-id">/api/admin/summary</code>) and the paginated operator viewer directory (<code className="font-mono-id">/api/admin/viewers</code>) using the{' '}
              <code className="font-mono-id">X-RenewIQ-Admin-Scope: local-demo-operator</code>{' '}
              boundary header.
            </p>

            {scopeMode !== 'admin_demo_overview' ? (
              <button
                type="button"
                onClick={() => setScopeMode('admin_demo_overview')}
                className="min-h-8 rounded border border-amber-300 bg-white px-3 py-1.5 text-xs font-medium text-amber-950 hover:bg-amber-100"
              >
                Enable Local Demo Operator Mode
              </button>
            ) : (
              <div className="space-y-2.5 rounded border border-amber-200 bg-white p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-ink">
                    Operator Viewer Directory ({dataset})
                  </span>
                  {adminViewersQuery.data && (
                    <span className="tabular-nums text-[11px] text-muted">
                      {formatNumber(adminViewersQuery.data.total)} total viewers
                    </span>
                  )}
                </div>

                <div className="grid gap-2 sm:grid-cols-2">
                  <div className="relative">
                    <Search
                      className="pointer-events-none absolute top-2.5 left-2.5 h-3.5 w-3.5 text-muted"
                      aria-hidden="true"
                    />
                    <input
                      id="operator-viewer-search"
                      type="search"
                      aria-label="Filter operator viewer directory"
                      value={dirSearchInput}
                      onChange={(e) => setDirSearchInput(e.target.value)}
                      placeholder="Search viewer ID, name, or role"
                      spellCheck={false}
                      autoCapitalize="none"
                      className="min-h-8 w-full rounded border border-border bg-white py-1 pr-2.5 pl-8 text-xs text-ink"
                    />
                  </div>
                  <input
                    id="operator-viewer-org"
                    type="text"
                    aria-label="Filter by organization ID"
                    value={dirOrgFilter}
                    onChange={(e) => setDirOrgFilter(e.target.value)}
                    placeholder="Organization isolation filter (e.g. TW)"
                    spellCheck={false}
                    autoCapitalize="none"
                    className="min-h-8 w-full rounded border border-border bg-white px-2.5 py-1 text-xs text-ink"
                  />
                </div>

                {adminViewersQuery.isLoading ? (
                  <LoadingSkeleton rows={4} />
                ) : adminViewersQuery.isError ? (
                  <ApiErrorState
                    error={adminViewersQuery.error}
                    onRetry={() => adminViewersQuery.refetch()}
                  />
                ) : (adminViewersQuery.data?.items.length ?? 0) === 0 ? (
                  <EmptyState
                    title="No matching viewers"
                    description="No viewers match the current search or organization filter."
                    action={
                      <button
                        type="button"
                        onClick={() => {
                          setDirSearchInput('');
                          setDirDebouncedSearch('');
                          setDirOrgFilter('');
                          setDirOffset(0);
                        }}
                        className="rounded border border-border bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-50"
                      >
                        Reset directory filters
                      </button>
                    }
                  />
                ) : (
                  <>
                    <ul
                      aria-label="Operator viewer directory"
                      className="max-h-56 divide-y divide-slate-100 overflow-y-auto rounded border border-border"
                    >
                      {adminViewersQuery.data!.items.map((item) => {
                        const isCurrent =
                          item.org === selectedOrg && item.viewer === selectedViewer;
                        return (
                          <li
                            key={`${item.org}::${item.viewer}`}
                            className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-2 text-xs hover:bg-slate-50"
                          >
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-semibold text-ink">
                                  {item.name ?? item.viewer}
                                </span>
                                {item.role && (
                                  <span className="text-[11px] text-muted">· {item.role}</span>
                                )}
                                {isCurrent && (
                                  <StatusBadge tone="success">Selected</StatusBadge>
                                )}
                              </div>
                              <div className="font-mono-id text-[11px] text-muted">
                                {item.org} / {item.viewer} · {item.authorized_questions}/
                                {item.total_questions} auth · {item.unique_authorized_tasks} tasks
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                setViewerIdentity(item.org, item.viewer);
                                setScopeMode('viewer');
                                setScopeDialogOpen(false);
                              }}
                              className="inline-flex min-h-7 shrink-0 items-center gap-1 rounded border border-border bg-white px-2 py-1 text-[11px] font-medium text-ink hover:bg-slate-100"
                            >
                              <UserCheck className="h-3 w-3 text-primary" aria-hidden="true" />
                              Inspect Viewer
                            </button>
                          </li>
                        );
                      })}
                    </ul>

                    {adminViewersQuery.data && adminViewersQuery.data.total > 0 && (
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-muted">
                        <span className="tabular-nums">
                          Page {Math.floor(dirOffset / dirLimit) + 1} of{' '}
                          {Math.max(1, Math.ceil(adminViewersQuery.data.total / dirLimit))}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={dirOffset === 0}
                            onClick={() => setDirOffset(Math.max(0, dirOffset - dirLimit))}
                            className="inline-flex min-h-7 items-center gap-1 rounded border border-border bg-white px-2 py-0.5 text-[11px] font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            <ChevronLeft className="h-3 w-3" aria-hidden="true" />
                            Prev Viewers
                          </button>
                          <button
                            type="button"
                            disabled={dirOffset + dirLimit >= adminViewersQuery.data.total}
                            onClick={() => setDirOffset(dirOffset + dirLimit)}
                            className="inline-flex min-h-7 items-center gap-1 rounded border border-border bg-white px-2 py-0.5 text-[11px] font-medium text-ink hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            Next Viewers
                            <ChevronRight className="h-3 w-3" aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      </NativeDialog>
    </div>
  );
}
