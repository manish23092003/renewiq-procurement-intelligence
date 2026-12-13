import { Link } from 'react-router-dom';
import { FileQuestion } from 'lucide-react';

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-lg py-12 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-border bg-surface text-muted">
        <FileQuestion className="h-6 w-6" aria-hidden="true" />
      </div>
      <h1 className="mt-4 text-xl font-semibold text-ink">Page not found</h1>
      <p className="mt-1.5 text-sm text-muted">
        The requested workspace route does not exist in RenewIQ.
      </p>
      <div className="mt-5 flex justify-center gap-2.5">
        <Link
          to="/overview"
          className="inline-flex min-h-9 items-center rounded bg-primary px-4 py-2 text-xs font-medium text-white no-underline hover:bg-primary-hover"
        >
          Command Center
        </Link>
        <Link
          to="/renewals"
          className="inline-flex min-h-9 items-center rounded border border-border bg-surface px-4 py-2 text-xs font-medium text-ink no-underline hover:bg-slate-50"
        >
          Browse Renewals
        </Link>
      </div>
    </div>
  );
}
