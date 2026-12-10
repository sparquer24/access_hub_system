/**
 * Event check-in for gate staff (security role; org admins can use it too):
 * pick an event that is on now or coming up, then scan passes.
 */
import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { message } from 'antd';
import { CalendarDays, ChevronRight, MapPin, ScanLine } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { eventsService, apiMessage } from '../services/eventsService';
import EventCheckIn from '../components/events/EventCheckIn';
import { fmtRange } from '../components/events/eventUtils';

const SecurityEventCheckIn = () => {
  const { eventId } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const orgId = user?.organization_id;
  const [events, setEvents] = useState(null);

  useEffect(() => {
    if (eventId || !orgId) return;
    eventsService.checkinEvents(orgId)
      .then((res) => setEvents(res.data))
      .catch((e) => { setEvents([]); message.error(apiMessage(e, 'Could not load events')); });
  }, [eventId, orgId]);

  return (
    <div className="flex-1 min-h-0 overflow-y-auto bg-canvas">
      <div className="mx-auto max-w-6xl px-4 py-6 lg:px-8">
        {!orgId && <p className="ah-callout">Your account isn’t linked to an organisation.</p>}
        {orgId && eventId && <EventCheckIn orgId={orgId} eventId={eventId} onBack={() => navigate('/security/events')} />}
        {orgId && !eventId && (
          <div className="space-y-5">
            <div>
              <p className="ah-eyebrow"><ScanLine className="h-3.5 w-3.5" aria-hidden="true" /> Event check-in</p>
              <h1 className="mt-1 font-display text-2xl font-bold text-fg">Choose an event</h1>
              <p className="text-sm text-fg-muted">Published events that are on now or coming up.</p>
            </div>
            {events === null && <div className="space-y-3">{[1, 2].map((i) => <div key={i} className="ah-skeleton h-20" />)}</div>}
            {events?.length === 0 && <p className="ah-card p-8 text-center text-fg-muted">No events to check in right now.</p>}
            <ul className="space-y-3">
              {events?.map((e) => (
                <li key={e.id}>
                  <button type="button" onClick={() => navigate(`/security/events/${e.id}`)}
                    className="ah-card ah-card-hover flex w-full items-center gap-3 p-4 text-left sm:gap-4 sm:p-5">
                    <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${e.checkin_open ? 'bg-green-50 text-green-700' : 'bg-surface-muted text-fg-subtle'}`}>
                      <ScanLine className="h-5 w-5" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block font-display text-base font-bold text-fg sm:text-lg">{e.title}</span>
                      <span className="mt-0.5 flex flex-wrap gap-x-4 text-sm text-fg-muted">
                        <span className="inline-flex items-center gap-1.5"><CalendarDays className="h-4 w-4" aria-hidden="true" />{fmtRange(e.start_at, e.end_at)}</span>
                        {e.venue && <span className="inline-flex items-center gap-1.5"><MapPin className="h-4 w-4" aria-hidden="true" />{e.venue}</span>}
                      </span>
                      <span className={`mt-1 block text-xs font-semibold ${e.checkin_open ? 'text-green-700' : 'text-fg-subtle'}`}>
                        {e.checkin_open ? 'Check-in open' : e.checkin_message}
                      </span>
                    </span>
                    <ChevronRight className="h-5 w-5 text-fg-subtle" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
};

export default SecurityEventCheckIn;
