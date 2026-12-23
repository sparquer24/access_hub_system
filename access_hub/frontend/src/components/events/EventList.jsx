/**
 * Events dashboard: every event of the organisation with its status, dates,
 * places used and arrivals.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { message } from 'antd';
import { CalendarDays, CalendarPlus, IndianRupee, Link2, MapPin, Palette, ScanLine, Search, Ticket, Users } from 'lucide-react';
import { eventsService, apiMessage, eventPageUrl } from '../../services/eventsService';
import { Badge, copyText, EVENT_STATE, fmtRange } from './eventUtils';
import EventBrandingDrawer from './EventBrandingDrawer';
import EventPaymentsDrawer from './EventPaymentsDrawer';

const FILTERS = [
  { id: '', label: 'All' },
  { id: 'PUBLISHED', label: 'Published' },
  { id: 'DRAFT', label: 'Drafts' },
  { id: 'CANCELLED', label: 'Cancelled' },
];

const EventList = ({ orgId, organizationName, onOpen, onNew, onCheckIn }) => {
  const [events, setEvents] = useState(null);
  const [branding, setBranding] = useState(false);
  const [payments, setPayments] = useState(false);
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');

  const load = useCallback(async () => {
    try {
      setEvents((await eventsService.list(orgId, { status: status || undefined, search: search || undefined })).data);
    } catch (e) {
      setEvents([]);
      message.error(apiMessage(e, 'Could not load events'));
    }
  }, [orgId, status, search]);

  useEffect(() => {
    const t = setTimeout(load, search ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, search]);

  const copyLink = async (e, event) => {
    e.stopPropagation();
    if (await copyText(eventPageUrl(event.slug))) message.success('Registration link copied');
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-display text-xl font-bold text-fg">Events</h2>
          <p className="text-sm text-fg-muted">Conferences, workshops and other events, with registration and QR check-in.</p>
        </div>
        <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
          <button type="button" onClick={() => setBranding(true)} data-help-target="events.branding" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto shrink-0"
            title="Your logo and colours on event passes">
            <Palette className="h-4 w-4" aria-hidden="true" /> Pass branding
          </button>
          <button type="button" onClick={() => setPayments(true)} data-help-target="events.payments" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto shrink-0"
            title="Your UPI ID and GST, for paid registration types">
            <IndianRupee className="h-4 w-4" aria-hidden="true" /> Payments
          </button>
          <button type="button" onClick={onNew} data-help-target="events.new" className="ah-btn ah-btn-md ah-btn-primary w-full sm:w-auto shrink-0">
            <CalendarPlus className="h-4 w-4" aria-hidden="true" /> New event
          </button>
        </div>
      </div>
      <EventBrandingDrawer orgId={orgId} organizationName={organizationName} open={branding} onClose={() => setBranding(false)} />
      <EventPaymentsDrawer orgId={orgId} open={payments} onClose={() => setPayments(false)} onSaved={load} />

      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div className="ah-segmented max-w-full overflow-x-auto no-scrollbar" role="tablist" aria-label="Filter events">
          {FILTERS.map((f) => (
            <button key={f.id} type="button" role="tab" aria-selected={status === f.id} onClick={() => setStatus(f.id)}
              className={`ah-segment ${status === f.id ? 'ah-segment-active' : 'ah-segment-idle'}`}>{f.label}</button>
          ))}
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-subtle" aria-hidden="true" />
          <input className="ah-input pl-9" placeholder="Search events" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search events" />
        </div>
      </div>

      {events === null && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-48" />)}</div>
      )}

      {events?.length === 0 && (
        <div className="ah-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600">
            <Ticket className="h-6 w-6" aria-hidden="true" />
          </span>
          <p className="font-display text-lg font-bold text-fg">{search || status ? 'No events match' : 'No events yet'}</p>
          <p className="max-w-md text-sm text-fg-muted">
            Create an event, choose who can register (individuals, groups, companies) and how many places each gets.
            Everyone gets a QR pass for the gate.
          </p>
          {!search && !status && (
            <button type="button" onClick={onNew} className="ah-btn ah-btn-md ah-btn-primary mt-1">
              <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Create your first event
            </button>
          )}
        </div>
      )}

      {events?.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {events.map((event) => {
            const state = EVENT_STATE[event.state] || EVENT_STATE.draft;
            const stats = event.stats || {};
            const capacity = event.capacity_total;
            const pct = capacity ? Math.min(100, Math.round((stats.participants / capacity) * 100)) : null;
            const live = event.status === 'PUBLISHED' && (event.state === 'upcoming' || event.state === 'ongoing');
            const toVerify = stats.to_verify || 0;
            const due = stats.due || 0;
            const hasPayBreakdown = stats.to_verify !== undefined || stats.due !== undefined;
            const awaitingApproval = hasPayBreakdown ? Math.max((stats.pending || 0) - toVerify - due, 0) : (stats.pending || 0);
            const hasPaidTypes = event.registration_types?.some((t) => Number(t.price) > 0);
            return (
              <article key={event.id} className="ah-card ah-card-hover flex cursor-pointer flex-col p-4 sm:p-5" onClick={() => onOpen(event.id)}
                onKeyDown={(e) => { if (e.key === 'Enter') onOpen(event.id); }} tabIndex={0} role="link" aria-label={`Open ${event.title}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    <Badge className={state.className}>{state.label}</Badge>
                    {event.visibility === 'UNLISTED' && <Badge className="bg-surface-muted text-fg-muted ring-line">Unlisted</Badge>}
                  </div>
                  {event.category_name && <span className="text-xs font-medium text-fg-subtle">{event.category_name}</span>}
                </div>
                <h3 className="mt-3 break-words font-display text-lg font-bold leading-snug text-fg">{event.title}</h3>
                <p className="mt-1.5 flex items-start gap-1.5 text-sm text-fg-muted">
                  <CalendarDays className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{fmtRange(event.start_at, event.end_at)}
                </p>
                {event.venue && (
                  <p className="mt-1 flex items-start gap-1.5 text-sm text-fg-muted">
                    <MapPin className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" /><span className="truncate">{event.venue}</span>
                  </p>
                )}

                <div className="mt-4 grid grid-cols-3 gap-1.5 rounded-xl bg-surface-muted p-2.5 text-center sm:gap-2 sm:p-3">
                  <div className="min-w-0"><p className="font-display text-base font-bold text-fg tabular sm:text-lg">{stats.registrations || 0}</p><p className="truncate text-[0.7857rem] text-fg-subtle sm:text-xs">Registrations</p></div>
                  <div className="min-w-0"><p className="font-display text-base font-bold text-fg tabular sm:text-lg">{stats.participants || 0}</p><p className="truncate text-[0.7857rem] text-fg-subtle sm:text-xs">People</p></div>
                  <div className="min-w-0"><p className="font-display text-base font-bold text-fg tabular sm:text-lg">{stats.checked_in || 0}</p><p className="truncate text-[0.7857rem] text-fg-subtle sm:text-xs">Arrived</p></div>
                </div>
                {pct !== null && (
                  <div className="mt-3">
                    <div className="h-1.5 overflow-hidden rounded-full bg-surface-muted">
                      <div className={`h-full rounded-full ${pct >= 100 ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${pct}%` }} />
                    </div>
                    <p className="mt-1 text-xs text-fg-subtle">{stats.participants} of {capacity} places taken</p>
                  </div>
                )}
                {(toVerify > 0 || due > 0 || awaitingApproval > 0) && (
                  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs font-semibold">
                    {toVerify > 0 && (
                      <span className="text-blue-700">
                        {toVerify} payment{toVerify === 1 ? '' : 's'} to check
                      </span>
                    )}
                    {due > 0 && (
                      <span className="text-fg-muted">{due} unpaid</span>
                    )}
                    {awaitingApproval > 0 && (
                      <span className="text-amber-700">
                        {awaitingApproval} {hasPayBreakdown || !hasPaidTypes ? 'waiting for approval' : 'pending'}
                      </span>
                    )}
                  </div>
                )}

                <div className="mt-auto flex flex-wrap gap-2 pt-4">
                  {live && (
                    <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary" onClick={(e) => { e.stopPropagation(); onCheckIn(event.id); }}>
                      <ScanLine className="h-4 w-4" aria-hidden="true" /> Check-in
                    </button>
                  )}
                  {event.status === 'PUBLISHED' && (
                    <button type="button" className="ah-btn ah-btn-sm ah-btn-ghost" onClick={(e) => copyLink(e, event)}>
                      <Link2 className="h-4 w-4" aria-hidden="true" /> Copy link
                    </button>
                  )}
                  {!live && event.status !== 'PUBLISHED' && (
                    <span className="inline-flex items-center gap-1.5 text-xs text-fg-subtle"><Users className="h-3.5 w-3.5" aria-hidden="true" />
                      {event.status === 'DRAFT' ? 'Publish to open registration' : 'Closed'}
                    </span>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default EventList;
