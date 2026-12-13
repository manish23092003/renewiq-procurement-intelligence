import React from 'react';

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = '',
  noPadding = false,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  noPadding?: boolean;
}) {
  return (
    <section className={`rounded-md border border-border bg-surface ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div>
            {title && (
              <h2 className="text-sm font-semibold tracking-tight text-ink">{title}</h2>
            )}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={noPadding ? '' : 'p-4'}>{children}</div>
    </section>
  );
}

export function DataRow({
  label,
  value,
  mono = false,
  tabular = false,
}: {
  label: string;
  value: React.ReactNode;
  mono?: boolean;
  tabular?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-slate-100 py-2 last:border-b-0">
      <dt className="text-xs font-medium text-muted shrink-0">{label}</dt>
      <dd
        className={`text-right text-sm text-ink break-words ${
          mono ? 'font-mono-id text-xs' : ''
        } ${tabular ? 'tabular-nums font-medium' : ''}`}
      >
        {value ?? '—'}
      </dd>
    </div>
  );
}
