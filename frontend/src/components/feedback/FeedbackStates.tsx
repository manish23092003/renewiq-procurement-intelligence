import React, { createContext, useCallback, useContext, useState } from 'react';
import { AlertCircle, CheckCircle2, Info, Lock, RefreshCw, X } from 'lucide-react';
import { ApiClientError } from '../../lib/api/client';

export interface ToastItem {
  id: string;
  tone: 'info' | 'success' | 'danger';
  message: string;
}

interface ToastContextValue {
  notify: (toast: Omit<ToastItem, 'id'>) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const notify = useCallback((toast: Omit<ToastItem, 'id'>) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { ...toast, id }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex max-w-sm flex-col gap-2"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto flex items-start gap-2.5 rounded-md border px-3.5 py-2.5 text-xs font-medium shadow-lg ${
              t.tone === 'success'
                ? 'border-emerald-200 bg-white text-emerald-900'
                : t.tone === 'danger'
                ? 'border-red-200 bg-white text-red-900'
                : 'border-slate-200 bg-white text-ink'
            }`}
          >
            {t.tone === 'success' ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
            ) : t.tone === 'danger' ? (
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
            ) : (
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            )}
            <span className="flex-1">{t.message}</span>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Dismiss notification"
              className="rounded p-0.5 text-muted hover:bg-slate-100 hover:text-ink"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return { notify: () => {} };
  }
  return ctx;
}

export function LoadingSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading workspace data" className="space-y-3">
      <div className="h-8 w-56 animate-pulse rounded bg-slate-200/80" />
      <div className="rounded-md border border-border bg-surface p-4 space-y-2.5">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="h-6 w-full animate-pulse rounded bg-slate-100" />
        ))}
      </div>
    </div>
  );
}

export function ApiErrorState({
  error,
  onRetry,
  title,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  const apiErr = error instanceof ApiClientError ? error : null;
  const isDenied = apiErr?.status === 403 || apiErr?.code === 'ACCESS_DENIED';
  const isOffline = apiErr?.code === 'BACKEND_UNREACHABLE';

  const heading =
    title ??
    (isDenied
      ? 'Access Restricted'
      : isOffline
      ? 'Backend Service Unavailable'
      : 'Unable to Load Data');
  const message =
    apiErr?.detail ?? (error instanceof Error ? error.message : 'An unexpected error occurred.');

  return (
    <div
      role="alert"
      className={`rounded-md border p-4 ${
        isDenied
          ? 'border-amber-200 bg-amber-50/60 text-amber-950'
          : 'border-red-200 bg-red-50/50 text-red-950'
      }`}
    >
      <div className="flex items-start gap-3">
        {isDenied ? (
          <Lock className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
        ) : (
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-danger" aria-hidden="true" />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">{heading}</h3>
            {apiErr?.code && (
              <span className="font-mono-id rounded bg-white/80 px-1.5 py-0.5 text-[11px] font-medium border border-black/10">
                {apiErr.code}
              </span>
            )}
          </div>
          <p className="mt-1 text-sm opacity-90">{message}</p>
          {onRetry && !isDenied && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-white px-3 py-1.5 text-xs font-medium text-ink shadow-xs hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry request
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-md border border-dashed border-slate-300 bg-surface p-8 text-center">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <p className="mx-auto mt-1 max-w-md text-xs text-muted">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
