/**
 * Public list of upcoming public events from every organisation (/events).
 * Unlisted events never appear here.
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Search, Ticket, X } from 'lucide-react';
import { publicEventsService } from '../../services/eventsService';
import PublicEventCard from '../../components/events/PublicEventCard';
import PublicShell from './PublicShell';

const PER_PAGE = 12;
const WHEN = [
  { id: '', label: 'All upcoming' },
  { id: 'now', label: 'Happening now' },
  { id: 'week', label: 'This week' },
  { id: 'month', label: 'This month' },
];

const EventsDiscovery = () => {
  const [items, setItems] = useState(null);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState('');
  const [when, setWhen] = useState('');
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => { document.title = 'Events · AccessHub'; }, []);

  useEffect(() => {
    const t = setTimeout(async () => {
      if (page > 1) setLoadingMore(true);
      try {
        const res = await publicEventsService.list({ search: search || undefined, when: when || undefined, page, per_page: PER_PAGE });
        setItems((prev) => (page > 1 && prev ? [...prev, ...res.data] : res.data));
        setTotal(res.pagination?.total || 0);
        setFailed(false);
      } catch {
        if (page === 1) setItems([]);
        setFailed(true);
      } finally {
        setLoadingMore(false);
      }
    }, search && page === 1 ? 300 : 0);
    return () => clearTimeout(t);
  }, [search, when, page]);

  const reset = (fn) => { setPage(1); fn(); };

  return (
    <PublicShell>
      <section className="ah-band relative overflow-hidden rounded-3xl px-5 py-7 sm:px-10 sm:py-10">
        <p className="text-[0.7857rem] font-semibold uppercase tracking-[0.14em] text-white/75">AccessHub events</p>
        <h1 className="mt-2 font-display text-[1.8571rem] font-bold leading-tight text-white sm:text-4xl">Find an event and register</h1>
        <p className="mt-2 max-w-xl text-sm text-white/80 sm:text-base">
          Register yourself, your group or your company in a minute. You get one QR pass to show at the entrance.
        </p>
        <div className="relative mt-5 max-w-xl sm:mt-6">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-fg-subtle" aria-hidden="true" />
          <input type="search" className="ah-input h-12 pl-11 pr-11 text-base" placeholder="Event, venue or organiser"
            value={search} onChange={(e) => reset(() => setSearch(e.target.value))} aria-label="Search events" />
          {search && (
            <button type="button" onClick={() => reset(() => setSearch(''))} aria-label="Clear search"
              className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-fg-subtle hover:bg-surface-muted">
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </section>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 no-scrollbar sm:mx-0 sm:px-0" role="tablist" aria-label="When">
          {WHEN.map((w) => (
            <button key={w.id} type="button" role="tab" aria-selected={when === w.id} onClick={() => reset(() => setWhen(w.id))}
              className={`h-9 shrink-0 rounded-full px-4 text-sm font-semibold transition-colors ${
                when === w.id ? 'bg-brand-600 text-white shadow-brand' : 'border border-line bg-surface text-fg-muted hover:border-line-strong hover:text-fg'
              }`}>
              {w.label}
            </button>
          ))}
        </div>
        {items && !failed && (
          <p className="text-sm text-fg-subtle" aria-live="polite">{total} event{total === 1 ? '' : 's'}</p>
        )}
      </div>

      <div className="mt-4">
        {items === null && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-52 rounded-2xl" />)}</div>
        )}
        {items?.length === 0 && (
          <div className="ah-card flex flex-col items-center gap-2 px-6 py-14 text-center">
            <Ticket className="h-8 w-8 text-fg-subtle" aria-hidden="true" />
            <p className="font-semibold text-fg">
              {failed ? 'Events couldn’t be loaded. Please try again.' : search || when ? 'No events match' : 'No upcoming events right now'}
            </p>
            {(search || when) && !failed && (
              <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary mt-2" onClick={() => reset(() => { setSearch(''); setWhen(''); })}>
                Show all events
              </button>
            )}
            {!search && !when && <Link to="/" className="mt-1 text-sm font-semibold text-brand-700 hover:underline">Back to AccessHub</Link>}
          </div>
        )}
        {items?.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((e) => <PublicEventCard key={e.slug} event={e} />)}
          </div>
        )}
        {items && items.length < total && (
          <div className="mt-6 flex justify-center">
            <button type="button" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto" disabled={loadingMore} onClick={() => setPage(page + 1)}>
              {loadingMore ? 'Loading…' : `Show more (${total - items.length} left)`}
            </button>
          </div>
        )}
      </div>
    </PublicShell>
  );
};

export default EventsDiscovery;
