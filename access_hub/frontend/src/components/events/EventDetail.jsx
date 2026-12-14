/**
 * One event: its status and link, the numbers (registrations, people,
 * arrivals, places per type), exports, and the registrations list.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Dropdown, Modal, message } from 'antd';
import {
  ArrowLeft, CalendarDays, Copy, Download, ExternalLink, IndianRupee, MapPin, MoreHorizontal, Pencil, Rocket, ScanLine, Users,
} from 'lucide-react';
import { eventsService, apiMessage, apiFieldErrors, eventPageUrl } from '../../services/eventsService';
import EventRegistrations from './EventRegistrations';
import EventPaymentsDrawer from './EventPaymentsDrawer';
import { Badge, copyText, EVENT_STATE, fmtMoney, fmtRange, KIND, saveBlob } from './eventUtils';

const Stat = ({ label, value, hint, tone, className = '', onClick }) => {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`ah-card p-3.5 text-left sm:p-4 ${onClick ? 'ah-card-hover w-full cursor-pointer' : ''} ${className}`}
    >
      <p className="ah-kpi-label">{label}</p>
      <p className={`mt-1 font-display text-xl font-bold tabular sm:text-2xl ${tone || 'text-fg'}`}>{value}</p>
      {hint && <p className="text-xs text-fg-subtle">{hint}</p>}
    </Tag>
  );
};

const EventDetail = ({ orgId, organization, eventId, view, onView, onBack, onEdit, onCheckIn }) => {
  const [event, setEvent] = useState(null);
  const [summary, setSummary] = useState(null);
  const [payments, setPayments] = useState(null);
  const [paymentsOpen, setPaymentsOpen] = useState(false);
  const [paymentFilterPreset, setPaymentFilterPreset] = useState(null);
  const [exporting, setExporting] = useState('');

  const load = useCallback(async () => {
    try {
      const [e, s] = await Promise.all([eventsService.get(orgId, eventId), eventsService.summary(orgId, eventId)]);
      setEvent({ ...e.data, organization_name: organization?.name });
      setSummary(s.data);
      eventsService.paymentSettings(orgId).then((res) => setPayments(res.data)).catch(() => {});
    } catch (err) {
      message.error(apiMessage(err, 'Could not load the event'));
      onBack();
    }
  }, [orgId, eventId, organization?.name]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  const setStatus = async (action) => {
    try {
      await eventsService.setStatus(orgId, eventId, action);
      message.success({ publish: 'Event published: registration is open', unpublish: 'Moved back to draft', cancel: 'Event cancelled' }[action]);
      load();
    } catch (err) {
      // This page has no form to highlight fields on: show the reason itself (e.g. paid types
      // without UPI details) instead of "Please fix the highlighted fields"
      const reasons = Object.values(apiFieldErrors(err)).filter((v) => typeof v === 'string' && v);
      message.error(reasons.length ? reasons.join(' ') : apiMessage(err, 'That didn’t work'), reasons.length ? 8 : 3);
    }
  };

  const confirmCancel = () => Modal.confirm({
    title: 'Cancel this event?',
    content: 'Registration closes, every QR pass stops working, and pass pages show the event as cancelled. This can’t be undone.',
    okText: 'Cancel event',
    okButtonProps: { danger: true },
    cancelText: 'Keep event',
    onOk: () => setStatus('cancel'),
  });

  const confirmDelete = () => Modal.confirm({
    title: 'Delete this event?',
    content: 'It is removed completely. Only events nobody has registered for can be deleted.',
    okText: 'Delete',
    okButtonProps: { danger: true },
    onOk: async () => {
      try {
        await eventsService.remove(orgId, eventId);
        message.success('Event deleted');
        onBack();
      } catch (err) {
        message.error(apiMessage(err, 'Could not delete the event'));
      }
    },
  });

  const exportFile = async (level) => {
    setExporting(level);
    try {
      saveBlob(await eventsService.exportFile(orgId, eventId, level), `${event.slug}-${level}.xlsx`);
    } catch (err) {
      let text = 'Export failed';
      try { text = JSON.parse(await err.response.data.text()).message || text; } catch { /* keep default */ }
      message.error(text);
    } finally {
      setExporting('');
    }
  };

  if (!event) {
    return <div className="space-y-4"><div className="ah-skeleton h-24" /><div className="ah-skeleton h-64" /></div>;
  }

  const state = EVENT_STATE[event.state] || EVENT_STATE.draft;
  const live = event.status === 'PUBLISHED' && event.state !== 'ended';
  const t = summary?.totals || {};
  const pay = summary?.payments;
  const paidEvent = event.registration_types.some((type) => Number(type.price) > 0) || Boolean(pay?.paid || pay?.due || pay?.to_verify);
  const hasActivePaidTypes = event.registration_types.some((type) => type.is_active && Number(type.price) > 0);
  const awaitingPay = (pay?.due || 0) + (pay?.to_verify || 0);
  const awaitingApproval = summary ? Math.max(summary.by_status.PENDING.registrations - awaitingPay, 0) : 0;
  const menuItems = [
    event.status === 'PUBLISHED' && { key: 'unpublish', label: 'Move back to draft' },
    event.status !== 'CANCELLED' && event.status !== 'DRAFT' && { key: 'cancel', label: 'Cancel event', danger: true },
    { key: 'delete', label: 'Delete event', danger: true },
  ].filter(Boolean);

  return (
    <div className="space-y-5">
      {/* Header */}
      <div>
        <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 text-sm font-medium text-fg-muted hover:text-brand-700">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Events
        </button>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge className={state.className}>{state.label}</Badge>
              {event.visibility === 'UNLISTED' && <Badge className="bg-surface-muted text-fg-muted ring-line">Unlisted</Badge>}
              {event.category_name && <span className="text-xs font-medium text-fg-subtle">{event.category_name}</span>}
            </div>
            <h2 className="mt-2 break-words font-display text-xl font-bold text-fg sm:text-2xl">{event.title}</h2>
            <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-fg-muted">
              <span className="inline-flex items-center gap-1.5"><CalendarDays className="h-4 w-4 shrink-0" aria-hidden="true" />{fmtRange(event.start_at, event.end_at)}</span>
              {event.venue && <span className="inline-flex items-center gap-1.5"><MapPin className="h-4 w-4 shrink-0" aria-hidden="true" />{event.venue}</span>}
            </p>
          </div>
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            {event.status !== 'CANCELLED' && (
              <button type="button" className="ah-btn ah-btn-md ah-btn-secondary" onClick={onEdit}>
                <Pencil className="h-4 w-4" aria-hidden="true" /> Edit
              </button>
            )}
            {paidEvent && (
              <button type="button" className="ah-btn ah-btn-md ah-btn-secondary" onClick={() => setPaymentsOpen(true)}>
                <IndianRupee className="h-4 w-4" aria-hidden="true" /> {payments?.ready ? (payments?.payment_provider === 'RAZORPAY' ? 'Payment settings' : 'UPI settings') : 'Set up payments'}
              </button>
            )}
            {event.status === 'DRAFT' && (
              <button type="button" className="ah-btn ah-btn-md ah-btn-primary" onClick={() => setStatus('publish')}>
                <Rocket className="h-4 w-4" aria-hidden="true" /> Publish
              </button>
            )}
            {live && (
              <button type="button" className="ah-btn ah-btn-md ah-btn-primary flex-1 sm:flex-none" onClick={onCheckIn}>
                <ScanLine className="h-4 w-4" aria-hidden="true" /> Open check-in
              </button>
            )}
            <Dropdown trigger={['click']} menu={{
              items: menuItems,
              onClick: ({ key }) => (key === 'cancel' ? confirmCancel() : key === 'delete' ? confirmDelete() : setStatus(key)),
            }}>
              <button type="button" className="ah-btn ah-btn-md ah-btn-ghost ml-auto sm:ml-0" aria-label="More actions">
                <MoreHorizontal className="h-5 w-5" aria-hidden="true" />
              </button>
            </Dropdown>
          </div>
        </div>
      </div>

      {/* Registration link */}
      {event.status === 'PUBLISHED' && (
        <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface-muted px-4 py-3 sm:flex-row sm:items-center">
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold text-fg-subtle">
              Registration link{event.visibility === 'UNLISTED' ? ' (only people with this link can find the event)' : ''}
            </p>
            <p className="truncate font-mono text-sm text-fg">{eventPageUrl(event.slug)}</p>
            {event.registration_state !== 'open' && event.registration_message && (
              <p className="text-xs text-amber-700">{event.registration_message}</p>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary flex-1 sm:flex-none"
              onClick={async () => { if (await copyText(eventPageUrl(event.slug))) message.success('Link copied'); }}>
              <Copy className="h-4 w-4" aria-hidden="true" /> Copy
            </button>
            <a className="ah-btn ah-btn-sm ah-btn-ghost flex-1 sm:flex-none" href={eventPageUrl(event.slug)} target="_blank" rel="noreferrer">
              <ExternalLink className="h-4 w-4" aria-hidden="true" /> Open
            </a>
          </div>
        </div>
      )}
      {hasActivePaidTypes && payments && !payments.ready && (
        <div className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 sm:flex-row sm:items-center sm:justify-between">
          <p className="flex items-start gap-2">
            <IndianRupee className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
            <span>This event has paid registration types, but payments are not configured yet.</span>
          </p>
          <button type="button" onClick={() => setPaymentsOpen(true)} className="ah-btn ah-btn-sm ah-btn-secondary shrink-0 self-start sm:self-auto">
            <IndianRupee className="h-4 w-4" aria-hidden="true" /> Set up payments
          </button>
        </div>
      )}
      {event.status === 'DRAFT' && (
        <p className="ah-callout text-sm">This event is a draft. Publish it to open registration and get its link.</p>
      )}

      <div className="ah-segmented" role="tablist">
        {[['overview', 'Overview'], ['registrations', 'Registrations']].map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => onView(id)}
            className={`ah-segment ${view === id ? 'ah-segment-active' : 'ah-segment-idle'}`}>
            {id === 'registrations' && <Users className="h-4 w-4" aria-hidden="true" />}{label}
          </button>
        ))}
      </div>

      {view === 'overview' && summary && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Stat label="Registrations" value={t.active_registrations} hint={`${summary.by_status.CANCELLED.registrations} cancelled`} />
            <Stat label="People" value={t.participants}
              hint={t.pending_participants ? `${t.pending_participants} waiting for ${paidEvent ? 'approval or payment' : 'approval'}` : 'All confirmed'} />
            <Stat label="Arrived" value={t.checked_in} hint={`${t.checked_in_today} today`} tone="text-green-700" />
            <Stat label="Not arrived yet" value={t.not_arrived} hint="Confirmed, never checked in" />
            <Stat label="Waiting for approval" value={awaitingApproval}
              tone={awaitingApproval ? 'text-amber-700' : 'text-fg'} hint="registrations" className="col-span-2 lg:col-span-1" />
          </div>

          {paidEvent && pay && (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Collected" value={fmtMoney(pay.collected)} tone="text-green-700"
                hint={pay.gst_collected ? `incl. ${fmtMoney(pay.gst_collected)} GST` : 'confirmed payments'} />
              <Stat label="Paid registrations" value={pay.paid} hint="payment confirmed" />
              <Stat
                label="Payments to check"
                value={pay.to_verify}
                tone={pay.to_verify ? 'text-blue-700' : 'text-fg'}
                hint="Registrations → Payment to check"
                onClick={() => {
                  setPaymentFilterPreset({ value: 'to_verify', id: Date.now() });
                  onView('registrations');
                }}
              />
              <Stat label="Unpaid" value={pay.due} hint="places held for 24 hours" />
            </div>
          )}

          <div className="ah-card">
            <div className="ah-card-header"><h3 className="ah-section-title">Places by registration type</h3></div>
            <div className="divide-y divide-line">
              {summary.types.map((type) => {
                const pct = type.capacity ? Math.min(100, Math.round((type.reserved / type.capacity) * 100)) : null;
                return (
                  <div key={type.id} className="grid grid-cols-1 gap-2 px-5 py-3 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_auto] sm:items-center">
                    <div>
                      <p className="font-medium text-fg">{type.name}{!type.is_active && <span className="ml-2 text-xs text-fg-subtle">(closed)</span>}</p>
                      <p className="text-xs text-fg-subtle">{KIND[type.kind]?.label} · {type.registrations} registration{type.registrations === 1 ? '' : 's'}</p>
                    </div>
                    <div>
                      <div className="h-2 overflow-hidden rounded-full bg-surface-muted">
                        <div className={`h-full rounded-full ${pct !== null && pct >= 100 ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${pct ?? 0}%` }} />
                      </div>
                      <p className="mt-1 text-xs text-fg-subtle">
                        {type.capacity ? `${type.reserved} of ${type.capacity} places taken · ${type.available} left` : `${type.reserved} people · no limit`}
                        {type.pending > 0 && ` · ${type.pending} pending`}
                      </p>
                    </div>
                    <p className="text-sm text-fg-muted sm:text-right"><span className="font-semibold text-fg tabular">{type.checked_in}</span> arrived</p>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <div className="ah-card p-4 sm:p-5">
              <h3 className="ah-section-title mb-3">Individual, group and company</h3>
              <ul className="space-y-2 text-sm">
                {Object.entries(KIND).map(([kind, meta]) => (
                  <li key={kind} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <span className="text-fg-muted">{meta.label}</span>
                    <span className="tabular text-fg">
                      {(n => `${n} registration${n === 1 ? '' : 's'}`)(summary.by_kind[kind]?.registrations || 0)} · {(n => `${n} ${n === 1 ? 'person' : 'people'}`)(summary.by_kind[kind]?.participants || 0)}
                    </span>
                  </li>
                ))}
              </ul>
              {summary.days.length > 0 && (
                <>
                  <h3 className="ah-section-title mb-2 mt-5">Arrivals by day</h3>
                  <ul className="space-y-1 text-sm">
                    {summary.days.map((d) => (
                      <li key={d.date} className="flex justify-between"><span className="text-fg-muted">{d.date}</span><span className="tabular text-fg">{d.checked_in}</span></li>
                    ))}
                  </ul>
                </>
              )}
            </div>
            <div className="ah-card p-4 sm:p-5">
              <h3 className="ah-section-title mb-1">Export to Excel</h3>
              <p className="mb-4 text-sm text-fg-muted">Every registration, including cancelled and rejected ones, with arrival details.</p>
              <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                <button type="button" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto" disabled={Boolean(exporting)} onClick={() => exportFile('participants')}>
                  <Download className="h-4 w-4" aria-hidden="true" /> {exporting === 'participants' ? 'Preparing…' : 'One row per person'}
                </button>
                <button type="button" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto" disabled={Boolean(exporting)} onClick={() => exportFile('registrations')}>
                  <Download className="h-4 w-4" aria-hidden="true" /> {exporting === 'registrations' ? 'Preparing…' : 'One row per registration'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {view === 'registrations' && (
        <EventRegistrations
          orgId={orgId}
          event={event}
          paymentFilterPreset={paymentFilterPreset}
          onChanged={load}
        />
      )}
      <EventPaymentsDrawer
        orgId={orgId}
        open={paymentsOpen}
        onClose={() => setPaymentsOpen(false)}
        onSaved={(updated) => {
          setPayments(updated);
          load();
        }}
      />
    </div>
  );
};

export default EventDetail;
