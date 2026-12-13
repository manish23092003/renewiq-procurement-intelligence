import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Lock,
  PauseCircle,
  Send,
  ShieldAlert,
} from 'lucide-react';
import { formatActionLabel, formatStateLabel } from '../../lib/formatters';

export type BadgeTone = 'neutral' | 'primary' | 'success' | 'warning' | 'danger';

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-slate-100 text-slate-700 border-slate-200',
  primary: 'bg-blue-50 text-blue-700 border-blue-200',
  success: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  warning: 'bg-amber-50 text-amber-800 border-amber-200',
  danger: 'bg-red-50 text-red-800 border-red-200',
};

export function StatusBadge({
  tone = 'neutral',
  children,
  icon,
  className = '',
}: {
  tone?: BadgeTone;
  children: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-medium leading-4 whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`}
    >
      {icon && (
        <span aria-hidden="true" className="inline-flex shrink-0 items-center">
          {icon}
        </span>
      )}
      <span>{children}</span>
    </span>
  );
}

export function ActionBadge({ action }: { action: string | null | undefined }) {
  switch (action) {
    case 'closed':
      return (
        <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
          {formatActionLabel(action)}
        </StatusBadge>
      );
    case 'review_price':
      return (
        <StatusBadge tone="primary" icon={<CheckCircle2 className="h-3 w-3" />}>
          {formatActionLabel(action)}
        </StatusBadge>
      );
    case 'request_hold':
      return (
        <StatusBadge tone="warning" icon={<Send className="h-3 w-3" />}>
          {formatActionLabel(action)}
        </StatusBadge>
      );
    case 'pause_contact':
      return (
        <StatusBadge tone="neutral" icon={<PauseCircle className="h-3 w-3" />}>
          {formatActionLabel(action)}
        </StatusBadge>
      );
    case 'escalate':
      return (
        <StatusBadge tone="danger" icon={<AlertTriangle className="h-3 w-3" />}>
          {formatActionLabel(action)}
        </StatusBadge>
      );
    default:
      return <StatusBadge tone="neutral">{formatActionLabel(action)}</StatusBadge>;
  }
}

export function ReservationBadge({ state }: { state: string | null | undefined }) {
  switch (state) {
    case 'reserved':
      return (
        <StatusBadge tone="success" icon={<CheckCircle2 className="h-3 w-3" />}>
          {formatStateLabel(state)}
        </StatusBadge>
      );
    case 'open':
      return (
        <StatusBadge tone="primary" icon={<Clock className="h-3 w-3" />}>
          {formatStateLabel(state)}
        </StatusBadge>
      );
    case 'overdue':
      return (
        <StatusBadge tone="warning" icon={<AlertTriangle className="h-3 w-3" />}>
          {formatStateLabel(state)}
        </StatusBadge>
      );
    case 'late':
      return (
        <StatusBadge tone="warning" icon={<Clock className="h-3 w-3" />}>
          {formatStateLabel(state)}
        </StatusBadge>
      );
    case 'expired':
      return (
        <StatusBadge tone="danger" icon={<ShieldAlert className="h-3 w-3" />}>
          {formatStateLabel(state)}
        </StatusBadge>
      );
    default:
      return <StatusBadge tone="neutral">{formatStateLabel(state)}</StatusBadge>;
  }
}

export function AuthorizationBadge({ authorized }: { authorized: boolean }) {
  if (authorized) {
    return <StatusBadge tone="success">Authorized</StatusBadge>;
  }
  return (
    <StatusBadge tone="neutral" icon={<Lock className="h-3 w-3" />}>
      Restricted
    </StatusBadge>
  );
}
