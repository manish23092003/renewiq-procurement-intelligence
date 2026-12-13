import React, { useId, useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react';

export interface TableColumn<T> {
  key: string;
  label: string;
  align?: 'left' | 'right';
  sortable?: boolean;
  sortValue?: (row: T) => string | number;
  render: (row: T) => React.ReactNode;
  headerClassName?: string;
  cellClassName?: string;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

export function SortableTable<T>({
  caption,
  rows,
  columns,
  rowKey,
  onRowClick,
  initialSortKey,
  initialDirection = 'desc',
  sortKey: controlledSortKey,
  sortDirection: controlledSortDirection,
  onSortChange,
  emptyFallback,
}: {
  caption: string;
  rows: T[];
  columns: TableColumn<T>[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  initialSortKey?: string;
  initialDirection?: 'ascending' | 'descending' | 'asc' | 'desc';
  sortKey?: string | null;
  sortDirection?: 'ascending' | 'descending' | 'asc' | 'desc';
  onSortChange?: (columnKey: string, nextDirection: 'asc' | 'desc') => void;
  emptyFallback?: React.ReactNode;
}) {
  const captionId = useId();
  const normalizedInitDir =
    initialDirection === 'asc' || initialDirection === 'ascending' ? 'ascending' : 'descending';
  const [internalSortKey, setInternalSortKey] = useState<string | null>(initialSortKey ?? null);
  const [internalSortDir, setInternalSortDir] = useState<'ascending' | 'descending'>(
    normalizedInitDir
  );
  const [announcement, setAnnouncement] = useState<string>('');

  const isControlled = typeof onSortChange === 'function';
  const sortKey = isControlled ? (controlledSortKey ?? null) : internalSortKey;
  const sortDir: 'ascending' | 'descending' = isControlled
    ? controlledSortDirection === 'asc' || controlledSortDirection === 'ascending'
      ? 'ascending'
      : 'descending'
    : internalSortDir;

  const sortedRows = useMemo(() => {
    if (isControlled || !sortKey) return rows;
    const col = columns.find((c) => c.key === sortKey);
    if (!col || !col.sortValue) return rows;
    const factor = sortDir === 'ascending' ? 1 : -1;
    const getVal = col.sortValue;
    return [...rows].sort((a, b) => {
      const va = getVal(a);
      const vb = getVal(b);
      if (typeof va === 'number' && typeof vb === 'number') {
        return factor * (va - vb);
      }
      return factor * collator.compare(String(va), String(vb));
    });
  }, [isControlled, rows, columns, sortKey, sortDir]);

  function toggleSort(col: TableColumn<T>) {
    if (!col.sortable) return;
    const nextDir: 'ascending' | 'descending' =
      sortKey === col.key ? (sortDir === 'ascending' ? 'descending' : 'ascending') : 'ascending';
    if (isControlled && onSortChange) {
      onSortChange(col.key, nextDir === 'ascending' ? 'asc' : 'desc');
    } else {
      setInternalSortKey(col.key);
      setInternalSortDir(nextDir);
    }
    setAnnouncement(`Sorted by ${col.label}, ${nextDir}, ${rows.length} rows`);
  }

  if (rows.length === 0 && emptyFallback) {
    return <>{emptyFallback}</>;
  }

  return (
    <div
      tabIndex={0}
      role="region"
      aria-labelledby={captionId}
      className="relative max-w-full overflow-x-auto rounded-md border border-border bg-surface"
    >
      <div role="status" aria-live="polite" className="visually-hidden">
        {announcement}
      </div>
      <table className="w-full min-w-[720px] border-collapse text-left text-sm">
        <caption id={captionId} className="visually-hidden">
          {caption}
        </caption>
        <thead className="sticky top-0 z-10 border-b border-border bg-surface-subtle text-xs font-semibold uppercase tracking-wide text-muted">
          <tr>
            {columns.map((col) => {
              const isSorted = sortKey === col.key;
              return (
                <th
                  key={col.key}
                  scope="col"
                  aria-sort={isSorted ? sortDir : undefined}
                  className={`${col.sortable ? 'p-0' : 'px-3.5 py-2.5'} ${
                    col.align === 'right' ? 'text-right' : 'text-left'
                  } ${col.headerClassName ?? ''}`}
                >
                  {col.sortable ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(col)}
                      aria-description="Sortable"
                      className={`inline-flex min-h-9 w-full items-center gap-1.5 px-3.5 py-2.5 font-semibold uppercase tracking-wide text-muted transition-colors hover:bg-slate-100 hover:text-ink ${
                        col.align === 'right' ? 'justify-end' : 'justify-start'
                      }`}
                    >
                      <span>{col.label}</span>
                      <span aria-hidden="true" className="inline-flex shrink-0 text-slate-400">
                        {isSorted ? (
                          sortDir === 'ascending' ? (
                            <ArrowUp className="h-3.5 w-3.5 text-primary" />
                          ) : (
                            <ArrowDown className="h-3.5 w-3.5 text-primary" />
                          )
                        ) : (
                          <ArrowUpDown className="h-3.5 w-3.5 opacity-60" />
                        )}
                      </span>
                    </button>
                  ) : (
                    col.label
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {sortedRows.map((row) => (
            <tr
              key={rowKey(row)}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={
                onRowClick
                  ? 'cursor-pointer transition-colors hover:bg-slate-50/90 focus-within:bg-blue-50/40'
                  : 'transition-colors hover:bg-slate-50/50'
              }
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={`px-3.5 py-2.5 align-middle text-sm text-ink ${
                    col.align === 'right' ? 'text-right' : 'text-left'
                  } ${col.cellClassName ?? ''}`}
                >
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
