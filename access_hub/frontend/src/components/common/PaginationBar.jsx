import React, { useRef } from 'react';
import PropTypes from 'prop-types';
import { ChevronLeft, ChevronRight } from 'lucide-react';

/**
 * One pagination bar for every list in the app: "Showing 26–50 of 134", numbered
 * pages (just "2 / 6" on phones), and an optional rows-per-page picker.
 *
 * It sticks to the bottom of the page scroller while its table is on screen, so you
 * never have to scroll to the end of a long list to change page. Because of that it
 * must sit inside a card WITHOUT overflow:hidden (put the table in its own
 * overflow-x-auto wrapper, then this bar below it).
 *
 * Hidden when everything fits on one page at the smallest page size.
 */

// 1 … 4 5 6 … 12
const pageWindow = (page, totalPages) => {
  if (totalPages <= 7) return Array.from({ length: totalPages }, (_, i) => i + 1);
  const items = [1];
  const start = Math.max(2, page - 1);
  const end = Math.min(totalPages - 1, page + 1);
  if (start > 2) items.push('gap-start');
  for (let p = start; p <= end; p += 1) items.push(p);
  if (end < totalPages - 1) items.push('gap-end');
  items.push(totalPages);
  return items;
};

const btn = 'h-9 min-w-[2.25rem] px-2 inline-flex items-center justify-center rounded-lg border text-sm transition-colors '
  + 'focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-40 disabled:cursor-not-allowed';
const btnIdle = 'border-line bg-surface text-fg-muted hover:text-fg hover:border-line-strong';
const btnActive = 'border-brand-600 bg-brand-600 text-white font-semibold';

const PaginationBar = ({
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 25, 50, 100],
  itemLabel = 'entries',
  sticky = true,
  className = '',
}) => {
  const ref = useRef(null);
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const smallest = Math.min(pageSize, ...pageSizeOptions);

  if (!total || total <= smallest) return null;

  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);

  const go = (next) => {
    const target = Math.min(Math.max(1, next), totalPages);
    if (target === page) return;
    onPageChange(target);
    // Bring the top of the list back into view (below the sticky sub header)
    const card = ref.current?.closest('.ah-card');
    if (card) {
      card.style.scrollMarginTop = '5.5rem';
      card.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
  };

  return (
    <div
      ref={ref}
      className={`${sticky ? 'sticky bottom-0 z-10 ' : ''}flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between border-t border-line bg-surface-muted rounded-b-[inherit] px-3 sm:px-4 py-2.5 ${className}`}
    >
      <p className="text-sm text-fg-muted tabular-nums">
        Showing <span className="font-semibold text-fg">{from}–{to}</span> of <span className="font-semibold text-fg">{total}</span> {itemLabel}
      </p>

      <div className="flex items-center justify-between sm:justify-end gap-3">
        {typeof onPageSizeChange === 'function' && (
          <label className="flex items-center gap-1.5 text-xs text-fg-subtle">
            <span className="hidden sm:inline">Rows per page</span>
            <select
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              className="h-9 rounded-lg border border-line bg-surface px-2 text-sm text-fg focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
              aria-label="Rows per page"
            >
              {pageSizeOptions.map((size) => <option key={size} value={size}>{size}</option>)}
            </select>
          </label>
        )}

        <nav className="flex items-center gap-1" aria-label="Pagination">
          <button type="button" className={`${btn} ${btnIdle}`} onClick={() => go(page - 1)} disabled={page <= 1} aria-label="Previous page">
            <ChevronLeft className="w-4 h-4" />
          </button>

          <span className="hidden sm:flex items-center gap-1">
            {pageWindow(page, totalPages).map((item) => (typeof item === 'number' ? (
              <button
                key={item}
                type="button"
                className={`${btn} ${item === page ? btnActive : btnIdle}`}
                onClick={() => go(item)}
                aria-label={`Page ${item}`}
                aria-current={item === page ? 'page' : undefined}
              >
                {item}
              </button>
            ) : (
              <span key={item} className="px-1 text-fg-subtle" aria-hidden="true">…</span>
            )))}
          </span>
          <span className="sm:hidden px-2 text-sm text-fg-muted tabular-nums" aria-live="polite">{page} / {totalPages}</span>

          <button type="button" className={`${btn} ${btnIdle}`} onClick={() => go(page + 1)} disabled={page >= totalPages} aria-label="Next page">
            <ChevronRight className="w-4 h-4" />
          </button>
        </nav>
      </div>
    </div>
  );
};

PaginationBar.propTypes = {
  page: PropTypes.number.isRequired,
  pageSize: PropTypes.number.isRequired,
  total: PropTypes.number.isRequired,
  onPageChange: PropTypes.func.isRequired,
  onPageSizeChange: PropTypes.func,
  pageSizeOptions: PropTypes.arrayOf(PropTypes.number),
  itemLabel: PropTypes.string,
  sticky: PropTypes.bool,
  className: PropTypes.string,
};

export default PaginationBar;
