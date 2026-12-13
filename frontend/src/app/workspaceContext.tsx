import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { DatasetKey, EventEnvelopeRequest, EventIngestResponse } from '../lib/api/schemas';
import { useViewerContextQuery } from '../lib/queries';

export type SummaryScopeMode = 'viewer' | 'admin_demo_overview';

export interface SessionEventRecord {
  id: string;
  submittedAt: string;
  dataset: DatasetKey;
  envelope: EventEnvelopeRequest;
  outcome: 'accepted' | 'duplicate_replay' | 'rejected';
  response?: EventIngestResponse;
  errorCode?: string;
  errorDetail?: string;
}

interface WorkspaceContextValue {
  dataset: DatasetKey;
  setDataset: (next: DatasetKey) => void;
  scopeMode: SummaryScopeMode;
  setScopeMode: (mode: SummaryScopeMode) => void;
  selectedOrg: string;
  selectedViewer: string;
  viewerName: string | null;
  viewerRole: string | null;
  viewerAuthorizedCount: number;
  viewerTotalCount: number;
  viewerContextLoading: boolean;
  viewerContextError: unknown;
  refetchViewerContext: () => void;
  setViewerIdentity: (org: string, viewer: string) => void;
  resetViewerIdentity: () => void;
  sessionEvents: SessionEventRecord[];
  recordSessionEvent: (entry: SessionEventRecord) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

const STORAGE_DATASET_KEY = 'renewiq.dataset';

function readInitialDataset(): DatasetKey {
  try {
    const urlDataset = new URLSearchParams(window.location.search).get('dataset');
    if (urlDataset === 'pilot' || urlDataset === 'rollout') {
      window.sessionStorage.setItem(STORAGE_DATASET_KEY, urlDataset);
      return urlDataset;
    }
    const saved = window.sessionStorage.getItem(STORAGE_DATASET_KEY);
    if (saved === 'pilot' || saved === 'rollout') {
      return saved;
    }
  } catch {
    // Ignore storage restriction errors in sandboxed contexts
  }
  return 'pilot';
}

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [dataset, setDatasetState] = useState<DatasetKey>(readInitialDataset);
  const [scopeMode, setScopeMode] = useState<SummaryScopeMode>('viewer');
  const [viewerByDataset, setViewerByDataset] = useState<
    Record<string, { org: string; viewer: string }>
  >({});
  const [sessionEvents, setSessionEvents] = useState<SessionEventRecord[]>([]);

  const setDataset = useCallback((next: DatasetKey) => {
    setDatasetState(next);
    try {
      window.sessionStorage.setItem(STORAGE_DATASET_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const currentSelection = viewerByDataset[dataset];

  // Fetch ONLY the active ordinary session viewer (never sibling users or other orgs)
  const viewerContextQuery = useViewerContextQuery(dataset, {
    org: currentSelection?.org,
    viewer: currentSelection?.viewer,
  });

  const resolvedOrg = currentSelection?.org ?? viewerContextQuery.data?.org ?? '';
  const resolvedViewer = currentSelection?.viewer ?? viewerContextQuery.data?.viewer ?? '';

  useEffect(() => {
    if (!currentSelection && viewerContextQuery.data) {
      setViewerByDataset((prev) => ({
        ...prev,
        [dataset]: {
          org: viewerContextQuery.data.org,
          viewer: viewerContextQuery.data.viewer,
        },
      }));
    }
  }, [currentSelection, dataset, viewerContextQuery.data]);

  const setViewerIdentity = useCallback(
    (org: string, viewer: string) => {
      setViewerByDataset((prev) => ({
        ...prev,
        [dataset]: { org, viewer },
      }));
    },
    [dataset]
  );

  const resetViewerIdentity = useCallback(() => {
    setViewerByDataset((prev) => {
      const next = { ...prev };
      delete next[dataset];
      return next;
    });
  }, [dataset]);

  const recordSessionEvent = useCallback((entry: SessionEventRecord) => {
    setSessionEvents((prev) => [entry, ...prev].slice(0, 50));
  }, []);

  const refetchViewerContext = useCallback(() => {
    void viewerContextQuery.refetch();
  }, [viewerContextQuery]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      dataset,
      setDataset,
      scopeMode,
      setScopeMode,
      selectedOrg: resolvedOrg,
      selectedViewer: resolvedViewer,
      viewerName: viewerContextQuery.data?.name ?? null,
      viewerRole: viewerContextQuery.data?.role ?? null,
      viewerAuthorizedCount: viewerContextQuery.data?.authorized_questions ?? 0,
      viewerTotalCount: viewerContextQuery.data?.total_questions ?? 0,
      viewerContextLoading: viewerContextQuery.isLoading,
      viewerContextError: viewerContextQuery.isError ? viewerContextQuery.error : null,
      refetchViewerContext,
      setViewerIdentity,
      resetViewerIdentity,
      sessionEvents,
      recordSessionEvent,
    }),
    [
      dataset,
      setDataset,
      scopeMode,
      resolvedOrg,
      resolvedViewer,
      viewerContextQuery.data,
      viewerContextQuery.isLoading,
      viewerContextQuery.isError,
      viewerContextQuery.error,
      refetchViewerContext,
      setViewerIdentity,
      resetViewerIdentity,
      sessionEvents,
      recordSessionEvent,
    ]
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error('useWorkspace must be used within WorkspaceProvider');
  }
  return ctx;
}
