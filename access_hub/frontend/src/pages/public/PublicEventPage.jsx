/**
 * Public event page and self-registration (/e/:slug). Works for public and
 * unlisted events. After registering, the attendee gets their pass right here:
 * nothing is emailed, so they are asked to save it.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { message } from 'antd';
import {
  AlertTriangle, Building2, CalendarDays, CalendarPlus, CheckCircle2, ChevronDown, Clock, ExternalLink, MapPin, Share2, Ticket,
} from 'lucide-react';
import { publicEventsService, apiFieldErrors, apiMessage, eventPageUrl, passUrl } from '../../services/eventsService';
import RegistrationForm from '../../components/events/RegistrationForm';
import PassCard from '../../components/events/PassCard';
import UpiPayment from '../../components/events/UpiPayment';
import { DateTile } from '../../components/events/PublicEventCard';
import {
  awaitingPayment, copyText, downloadIcs, fmtDate, fmtDateTime, fmtRange, fmtTime, shareLink,
} from '../../components/events/eventUtils';
import PublicShell from './PublicShell';

const Fact = ({ icon: Icon, label, children }) => (
  <div className="flex items-start gap-3 rounded-xl border border-line bg-surface p-3.5">
    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
      <Icon className="h-[1.2857rem] w-[1.2857rem]" aria-hidden="true" />
    </span>
    <span className="min-w-0">
      <span className="block text-xs font-medium text-fg-subtle">{label}</span>
      <span className="block text-sm font-semibold text-fg">{children}</span>
    </span>
  </div>
);

const PublicEventPage = () => {
  const { slug } = useParams();
  const [event, setEvent] = useState(null);
  const [notFound, setNotFound] = useState(false);
  const [errors, setErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(null);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [formInView, setFormInView] = useState(false);
  const formRef = useRef(null);

  const load = async () => {
    try {
      const data = (await publicEventsService.get(slug)).data;
      setEvent(data);
      document.title = `${data.title} · AccessHub`;
    } catch {
      setNotFound(true);
    }
  };

  useEffect(() => { load(); }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  // Hide the phone "Register" bar while the form itself is on screen
  useEffect(() => {
    const el = formRef.current;
    if (!el || !('IntersectionObserver' in window)) return undefined;
    const io = new IntersectionObserver(([entry]) => setFormInView(entry.isIntersecting), { threshold: 0.05 });
    io.observe(el);
    return () => io.disconnect();
  }, [event]);

  const scrollToForm = () => formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });

  const register = async (payload) => {
    setSubmitting(true);
    setErrors({});
    try {
      const data = (await publicEventsService.register(slug, payload)).data;
      setDone(data);
      setTimeout(scrollToForm, 50);
    } catch (err) {
      const fieldErrors = apiFieldErrors(err);
      setErrors(fieldErrors);
      const code = err?.response?.data?.error_code;
      message.error(Object.keys(fieldErrors).length ? 'Please check the highlighted fields' : apiMessage(err, 'Registration failed. Please try again.'));
      if (code === 'CAPACITY_FULL' || code === 'REGISTRATION_CLOSED') load();
    } finally {
      setSubmitting(false);
    }
  };

  const share = async () => {
    const result = await shareLink(event.title, eventPageUrl(slug));
    if (result === 'copied') message.success('Event link copied');
  };

  if (notFound) {
    return (
      <PublicShell narrow>
        <div className="ah-card px-6 py-14 text-center">
          <Ticket className="mx-auto h-9 w-9 text-fg-subtle" aria-hidden="true" />
          <p className="mt-3 font-display text-xl font-bold text-fg">Event not found</p>
          <p className="mt-2 text-fg-muted">The link may be wrong, or the event is no longer available.</p>
          <Link to="/events" className="ah-btn ah-btn-md ah-btn-primary mt-5 inline-flex">See upcoming events</Link>
        </div>
      </PublicShell>
    );
  }
  if (!event) {
    return (
      <PublicShell>
        <div className="ah-skeleton h-44 rounded-3xl" />
        <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"><div className="ah-skeleton h-64" /><div className="ah-skeleton h-96" /></div>
      </PublicShell>
    );
  }

  const open = event.registration_state === 'open';
  const types = event.registration_types || [];
  const placesLeft = types.some((t) => t.available === null) ? null : types.reduce((n, t) => n + (t.available || 0), 0);
  const multiDay = event.end_at && event.start_at.slice(0, 10) !== event.end_at.slice(0, 10);
  const longAbout = (event.description || '').length > 280;

  const bottomBar = open && !done && !formInView ? (
    <div className="ah-glass fixed inset-x-0 bottom-0 z-30 border-t border-line px-4 py-3 lg:hidden" style={{ paddingBottom: 'max(0.75rem, env(safe-area-inset-bottom))' }}>
      <div className="mx-auto flex max-w-3xl items-center gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-fg">{event.title}</p>
          <p className="text-xs text-fg-subtle">{placesLeft === null ? fmtDate(event.start_at) : `${placesLeft} place${placesLeft === 1 ? '' : 's'} left`}</p>
        </div>
        <button type="button" onClick={scrollToForm} className="ah-btn ah-btn-md ah-btn-primary shrink-0 px-6">Register</button>
      </div>
    </div>
  ) : null;

  return (
    <PublicShell bottomBar={bottomBar}>
      {/* Header */}
      <section className="ah-band relative overflow-hidden rounded-3xl px-4 py-5 sm:px-8 sm:py-8">
        <div className="flex items-start gap-4 sm:gap-5">
          <span className="hidden sm:block"><DateTile value={event.start_at} size="lg" /></span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
              {event.category_name && <span className="uppercase tracking-[0.14em] text-white/80">{event.category_name}</span>}
              {event.state === 'ongoing' && <span className="rounded-full bg-green-400/20 px-2 py-0.5 text-green-100 ring-1 ring-inset ring-green-300/40">Happening now</span>}
            </div>
            <h1 className="mt-1.5 font-display text-2xl font-bold leading-tight text-white sm:text-4xl">{event.title}</h1>
            {event.organization_name && (
              <p className="mt-2 flex items-center gap-1.5 text-sm text-white/85"><Building2 className="h-4 w-4" aria-hidden="true" />by {event.organization_name}</p>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              {open && !done && (
                <button type="button" onClick={scrollToForm} className="ah-btn ah-btn-sm bg-white text-ink-900 shadow-lg hover:bg-white lg:hidden">Register now</button>
              )}
              <button type="button" onClick={share} className="ah-btn ah-btn-sm ah-btn-outline-light">
                <Share2 className="h-4 w-4" aria-hidden="true" /> Share
              </button>
              {event.status !== 'CANCELLED' && (
                <button type="button" onClick={() => downloadIcs({ ...event, url: eventPageUrl(slug) })} className="ah-btn ah-btn-sm ah-btn-outline-light">
                  <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Add to calendar
                </button>
              )}
            </div>
          </div>
        </div>
      </section>

      {event.status === 'CANCELLED' && (
        <p className="mt-4 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 font-semibold text-red-700">
          <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" /> This event has been cancelled.
        </p>
      )}

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* Details */}
        <aside className="space-y-4 lg:sticky lg:top-24">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-1">
            <Fact icon={CalendarDays} label={multiDay ? 'Dates' : 'Date'}>
              {multiDay ? `${fmtDate(event.start_at)} – ${fmtDate(event.end_at)}` : fmtDate(event.start_at)}
            </Fact>
            <Fact icon={Clock} label="Time">
              {multiDay ? `Starts ${fmtTime(event.start_at)}, ends ${fmtTime(event.end_at)}` : `${fmtTime(event.start_at)} – ${fmtTime(event.end_at)}`}
              <span className="block text-xs font-normal text-fg-subtle">{event.timezone.replace('_', ' ')} time</span>
            </Fact>
            {event.venue && <Fact icon={MapPin} label="Venue">{event.venue}</Fact>}
            {open && (
              <Fact icon={Ticket} label="Registration">
                {placesLeft === null ? 'Open' : `${placesLeft} place${placesLeft === 1 ? '' : 's'} left`}
                {event.registration_end && <span className="block text-xs font-normal text-fg-subtle">Closes {fmtDateTime(event.registration_end)}</span>}
              </Fact>
            )}
          </div>
          {event.description && (
            <div className="ah-card p-5">
              <h2 className="font-semibold text-fg">About this event</h2>
              <div className={`relative mt-2 whitespace-pre-line text-sm leading-relaxed text-fg-muted ${longAbout && !aboutOpen ? 'max-h-36 overflow-hidden' : ''}`}>
                {event.description}
                {longAbout && !aboutOpen && <span className="absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-[rgb(var(--ah-surface))] to-transparent" />}
              </div>
              {longAbout && (
                <button type="button" onClick={() => setAboutOpen(!aboutOpen)} className="mt-2 inline-flex items-center gap-1 text-sm font-semibold text-brand-700">
                  {aboutOpen ? 'Show less' : 'Read more'}
                  <ChevronDown className={`h-4 w-4 transition-transform ${aboutOpen ? 'rotate-180' : ''}`} aria-hidden="true" />
                </button>
              )}
            </div>
          )}
        </aside>

        {/* Registration */}
        <section ref={formRef} id="registration" className="ah-card scroll-mt-20 p-4 sm:p-7 lg:p-8">
          {done && awaitingPayment(done.status, done.payment?.status) ? (
            <div className="space-y-5">
              <div className="flex items-start gap-3">
                <CheckCircle2 className="mt-0.5 h-7 w-7 shrink-0 text-green-600" aria-hidden="true" />
                <div>
                  <h2 className="font-display text-xl font-bold text-fg">Registration saved: now pay</h2>
                  <p className="text-sm text-fg-muted">
                    Registration <span className="font-mono font-semibold text-fg">{done.registration_number}</span>.
                    Your QR pass is issued once the organiser confirms your payment.
                  </p>
                </div>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                <p className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span><strong>Save your pass link now.</strong> Nothing is emailed to you. Your QR pass appears there once your payment is confirmed.</span>
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg bg-white/70 px-3 py-1.5">
                  <a href={passUrl(done.pass_token)} className="min-w-0 flex-1 break-all font-mono text-xs text-amber-900 underline">{passUrl(done.pass_token)}</a>
                  <button type="button" className="ah-btn ah-btn-sm ah-btn-ghost shrink-0"
                    onClick={async () => { if (await copyText(passUrl(done.pass_token))) message.success('Pass link copied'); }}>Copy</button>
                </div>
              </div>
              <UpiPayment token={done.pass_token} pass={done} onUpdated={(p) => setDone({ ...p, pass_token: done.pass_token })} />
            </div>
          ) : done ? (
            <div className="space-y-5">
              <div className="flex items-start gap-3">
                <CheckCircle2 className="mt-0.5 h-7 w-7 shrink-0 text-green-600" aria-hidden="true" />
                <div>
                  <h2 className="font-display text-xl font-bold text-fg">
                    {done.status === 'PENDING' ? 'Registration received' : 'You’re registered'}
                  </h2>
                  <p className="text-sm text-fg-muted">
                    {done.status === 'PENDING'
                      ? 'The organiser will review it. Open your pass link later: the QR code appears there once approved.'
                      : 'Show this QR code at the entrance.'}
                  </p>
                </div>
              </div>
              <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span><strong>Save your pass now.</strong> Nothing is emailed to you. Download it, or copy the link and keep it safe. You need it at the entrance, and to cancel if your plans change.</span>
              </p>
              <PassCard pass={done} link={passUrl(done.pass_token)}
                pdf={(format, o = {}) => publicEventsService.passPdf(done.pass_token, { format, per_attendee: o.perAttendee ? 1 : undefined })} />
              <div className="flex flex-wrap gap-x-5 gap-y-2">
                <a href={passUrl(done.pass_token)} className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-700 hover:underline">
                  Open your pass page <ExternalLink className="h-4 w-4" aria-hidden="true" />
                </a>
                <button type="button" onClick={() => downloadIcs({ ...event, url: passUrl(done.pass_token) })}
                  className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-700 hover:underline">
                  Add to calendar <CalendarPlus className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          ) : open ? (
            <>
              <h2 className="font-display text-xl font-bold text-fg">Register</h2>
              <p className="mb-6 text-sm text-fg-muted">It takes a minute. You get one QR pass for everyone on the registration.</p>
              <RegistrationForm event={event} errors={errors} submitting={submitting} onSubmit={register} publicForm submitLabel="Register" />
            </>
          ) : (
            <div className="py-8 text-center sm:py-10">
              <Ticket className="mx-auto h-9 w-9 text-fg-subtle" aria-hidden="true" />
              <p className="mt-3 font-display text-xl font-bold text-fg">
                {event.registration_state === 'full' ? 'This event is full' : 'Registration isn’t open'}
              </p>
              <p className="mt-2 text-fg-muted">{event.registration_message}</p>
              <p className="mt-1 text-sm text-fg-subtle">{fmtRange(event.start_at, event.end_at)}</p>
              <Link to="/events" className="ah-btn ah-btn-md ah-btn-secondary mt-5 inline-flex">See other events</Link>
            </div>
          )}
        </section>
      </div>
    </PublicShell>
  );
};

export default PublicEventPage;
