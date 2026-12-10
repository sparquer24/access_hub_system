import { useEffect, useMemo, useState } from 'react';

/**
 * Client-side pagination for a list that is already loaded.
 * `resetKey` (e.g. the search text + filters joined together) sends the user back to
 * page 1 whenever it changes; the page also snaps back if the list shrinks.
 */
export const usePagination = (items, { initialPageSize = 25, resetKey = '' } = {}) => {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = useState(initialPageSize);
  const total = items.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  useEffect(() => { setPage(1); }, [resetKey]);
  useEffect(() => { if (page > totalPages) setPage(totalPages); }, [page, totalPages]);

  const setPageSize = (size) => {
    setPageSizeState(size);
    setPage(1);
  };

  const offset = (page - 1) * pageSize;
  const pageItems = useMemo(() => items.slice(offset, offset + pageSize), [items, offset, pageSize]);

  return { page, setPage, pageSize, setPageSize, total, offset, pageItems };
};

export default usePagination;
