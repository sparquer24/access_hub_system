/**
 * Event card for public lists (events page, landing page): a date tile, the
 * essentials, and whether places are left.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Building2, Clock, MapPin } from 'lucide-react';
import { dateParts, fmtDate, fmtTime } from './eventUtils';

export const DateTile = ({ value, size = 'md' }) => {
  const { day, month, weekday } = dateParts(value);
  const big = size === 'lg';
  return (
    <span className={`flex shrink-0 flex-col items-center justify-center rounded-2xl bg-brand-50 text-center ring-1 ring-inset ring-brand-100 ${big ? 'h-20 w-20' : 'h-16 w-16'}`}>
      <span className="text-[0.7857rem] font-semibold uppercase tracking-wider text-brand-700">{month}</span>
      <span className={`font-display font-bold leading-none text-fg ${big ? 'text-3xl' : 'text-2xl'}`}>{day}</span>
      <span className="text-[0.7857rem] font-medium text-fg-subtle">{weekday}</span>
    </span>
  );
};

const status = (e) => {
  if (e.state === 'ongoing') return { text: 'Happening now', className: 'bg-green-50 text-green-700 ring-green-200' };
  if (e.registration_state === 'full') return { text: 'Full', className: 'bg-red-50 text-red-700 ring-red-200' };
  if (e.registration_state !== 'open') return { text: 'Registration closed', className: 'bg-surface-muted text-fg-muted ring-line' };
  if (e.places_left !== null && e.places_left !== undefined && e.places_left <= 20) {
    return { text: `${e.places_left} place${e.places_left === 1 ? '' : 's'} left`, className: 'bg-amber-50 text-amber-700 ring-amber-200' };
  }
  return null;
};

const PublicEventCard = ({ event }) => {
  const badge = status(event);
  const multiDay = event.end_at && event.start_at.slice(0, 10) !== event.end_at.slice(0, 10);
  const open = event.registration_state === 'open';
  return (
    <Link to={`/e/${event.slug}`}
      className="group flex h-full flex-col rounded-2xl border border-line bg-surface p-4 shadow-sm transition-all hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-lg focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 sm:p-5">
      <div className="flex items-start gap-4">
        <DateTile value={event.start_at} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold text-brand-700">{event.category_name || 'Event'}</span>
            {badge && <span className={`ah-badge h-5 px-2 text-[0.7857rem] ${badge.className}`}>{badge.text}</span>}
          </div>
          <h3 className="mt-1 line-clamp-2 font-display text-[1.2143rem] font-bold leading-snug text-fg group-hover:text-brand-700">{event.title}</h3>
        </div>
      </div>
      <ul className="mt-4 space-y-1.5 text-sm text-fg-muted">
        <li className="flex items-start gap-2">
          <Clock className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />
          <span>{multiDay ? `${fmtTime(event.start_at)} · until ${fmtDate(event.end_at)}` : `${fmtTime(event.start_at)} – ${fmtTime(event.end_at)}`}</span>
        </li>
        {event.venue && (
          <li className="flex items-start gap-2"><MapPin className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" /><span className="line-clamp-1">{event.venue}</span></li>
        )}
        {event.organization_name && (
          <li className="flex items-start gap-2"><Building2 className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" /><span className="line-clamp-1">{event.organization_name}</span></li>
        )}
      </ul>
      <span className={`mt-auto inline-flex items-center gap-1.5 pt-4 text-sm font-semibold ${open ? 'text-brand-700' : 'text-fg-subtle'}`}>
        {open ? 'Register' : 'View details'}
        <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
      </span>
    </Link>
  );
};

export default PublicEventCard;
