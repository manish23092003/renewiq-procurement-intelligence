import { Suspense, lazy } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { LoadingSkeleton } from '../components/feedback/FeedbackStates';
import { AppShell } from '../components/navigation/AppShell';
import { OverviewPage } from '../features/overview/OverviewPage';
import { RenewalDetailLayout } from '../features/renewals/RenewalDetailLayout';
import { RenewalsPage } from '../features/renewals/RenewalsPage';
import { NotFoundPage } from './NotFoundPage';

const DecisionDetailPage = lazy(() =>
  import('../features/renewals/DecisionDetailPage').then((m) => ({
    default: m.DecisionDetailPage,
  }))
);
const TimelinePage = lazy(() =>
  import('../features/timeline/TimelinePage').then((m) => ({
    default: m.TimelinePage,
  }))
);
const EvidencePage = lazy(() =>
  import('../features/evidence/EvidencePage').then((m) => ({
    default: m.EvidencePage,
  }))
);
const ExplainPage = lazy(() =>
  import('../features/explanations/ExplainPage').then((m) => ({
    default: m.ExplainPage,
  }))
);
const ActionsPage = lazy(() =>
  import('../features/actions/ActionsPage').then((m) => ({
    default: m.ActionsPage,
  }))
);
const AutomationPage = lazy(() =>
  import('../features/automation/AutomationPage').then((m) => ({
    default: m.AutomationPage,
  }))
);
const SystemHealthPage = lazy(() =>
  import('../features/system/SystemHealthPage').then((m) => ({
    default: m.SystemHealthPage,
  }))
);

function LazyRoute({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<LoadingSkeleton rows={6} />}>{children}</Suspense>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<AppShell />}>
        <Route index element={<Navigate to="/overview" replace />} />
        <Route path="overview" element={<OverviewPage />} />
        <Route path="renewals" element={<RenewalsPage />} />
        <Route path="renewals/:questionId" element={<RenewalDetailLayout />}>
          <Route
            index
            element={
              <LazyRoute>
                <DecisionDetailPage />
              </LazyRoute>
            }
          />
          <Route
            path="timeline"
            element={
              <LazyRoute>
                <TimelinePage />
              </LazyRoute>
            }
          />
          <Route
            path="evidence"
            element={
              <LazyRoute>
                <EvidencePage />
              </LazyRoute>
            }
          />
          <Route
            path="explain"
            element={
              <LazyRoute>
                <ExplainPage />
              </LazyRoute>
            }
          />
          <Route
            path="actions"
            element={
              <LazyRoute>
                <ActionsPage />
              </LazyRoute>
            }
          />
        </Route>
        <Route
          path="automation"
          element={
            <LazyRoute>
              <AutomationPage />
            </LazyRoute>
          }
        />
        <Route
          path="system"
          element={
            <LazyRoute>
              <SystemHealthPage />
            </LazyRoute>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
