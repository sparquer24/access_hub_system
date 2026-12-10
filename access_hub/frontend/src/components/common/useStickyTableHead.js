import { useCallback, useRef, useState } from 'react';

/**
 * Sticky table headings that still allow sideways scrolling.
 *
 * A wrapper with overflow-x:auto becomes its own scroll box, so a sticky <thead> inside it
 * can't stick to the page. This hook measures the wrapper: when the table fits its width
 * (the normal case on a desktop) the wrapper is left without overflow so the headings stick
 * under the page header (see .ah-sticky-head in index.css). When the table is wider than
 * the screen it falls back to a normal sideways-scrolling wrapper.
 *
 * Usage:  const tableWrap = useStickyTableHead();
 *         <div ref={tableWrap.ref} className={tableWrap.className}><table>…</table></div>
 */
export const useStickyTableHead = () => {
  const [fits, setFits] = useState(false);
  const cleanup = useRef(null);

  // Callback ref: works even when the table mounts later (after loading finishes)
  const ref = useCallback((node) => {
    if (cleanup.current) {
      cleanup.current();
      cleanup.current = null;
    }
    if (!node || typeof ResizeObserver === 'undefined') return;

    const check = () => setFits(node.scrollWidth <= node.clientWidth + 1);
    check();
    const observer = new ResizeObserver(check);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    cleanup.current = () => observer.disconnect();
  }, []);

  return { ref, className: `${fits ? 'ah-sticky-head' : 'overflow-x-auto'} rounded-t-[inherit]` };
};

export default useStickyTableHead;
