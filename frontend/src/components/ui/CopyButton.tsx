import { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { useToast } from '../feedback/FeedbackStates';

export function CopyButton({
  text,
  label = 'Copy',
  ariaLabel,
  className = '',
}: {
  text: string;
  label?: string;
  ariaLabel?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  const { notify } = useToast();

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      notify({ tone: 'success', message: `${label} copied to clipboard.` });
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      notify({ tone: 'danger', message: 'Clipboard access unavailable in this browser context.' });
    }
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      aria-label={ariaLabel ?? label}
      className={`inline-flex min-h-8 items-center gap-1.5 rounded border border-border bg-surface px-2.5 py-1 text-xs font-medium text-ink transition-colors hover:bg-slate-50 active:bg-slate-100 ${className}`}
    >
      {copied ? (
        <Check className="h-3.5 w-3.5 text-success" aria-hidden="true" />
      ) : (
        <Copy className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
      )}
      <span>{copied ? 'Copied' : label}</span>
    </button>
  );
}
