import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

export function NativeDialog({
  open,
  onClose,
  title,
  children,
  footer,
  maxWidthClass = 'max-w-lg',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  maxWidthClass?: string;
}) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.returnValue = '';
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  function handleDialogClose() {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.returnValue = '';
    }
    onClose();
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={handleDialogClose}
      className={`w-[calc(100vw-2rem)] ${maxWidthClass}`}
    >
      <div className="flex flex-col">
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3.5">
          <h1 id={titleId} className="text-base font-semibold text-ink">
            {title}
          </h1>
          <button
            type="button"
            onClick={() => dialogRef.current?.close('cancel')}
            aria-label={`Close ${title}`}
            className="inline-flex h-8 w-8 items-center justify-center rounded text-muted hover:bg-slate-100 hover:text-ink"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4 text-sm text-ink">{children}</div>
        {footer && (
          <div className="flex items-center justify-end gap-2 border-t border-border bg-slate-50 px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </dialog>
  );
}
