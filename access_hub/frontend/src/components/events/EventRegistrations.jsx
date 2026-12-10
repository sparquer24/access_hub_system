/**
 * Registrations for one event: filter and search, add a registration for
 * someone (same form as the public page), approve / reject / cancel, edit
 * participants, and hand out the pass (download or link).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Drawer, Dropdown, Modal, message } from 'antd';
import {
  AlertTriangle, Ban, Check, ChevronDown, ChevronLeft, ChevronRight, Copy, Pencil, Printer, QrCode, RefreshCw, Search,
  UserPlus, X,
} from 'lucide-react';
import { eventsService, apiFieldErrors, apiMessage, passUrl } from '../../services/eventsService';
import RegistrationForm from './RegistrationForm';
import PassCard from './PassCard';
import { usePassDownload } from './PassPreviewModal';
import { Badge, copyText, fmtUtc, KIND, REG_STATUS } from './eventUtils';

const PER_PAGE = 25;

/** The pass as the attendee sees it: the server sends it with the registration
 * detail; the fallback builds it for an older backend. */
const toPass = (reg, event) => reg.pass || ({
  registration_number: reg.registration_number,
  status: reg.status,
  qr: reg.qr,
  registration_type: reg.registration_type,
  company_name: reg.company_name,
  contact_name: reg.contact_name,
  participant_count: reg.participant_count,
  participants: reg.participants.map((p) => p.full_name),
  event: {
    title: event.title, venue: event.venue, start_at: event.start_at, end_at: event.end_at, status: event.status,
    organization_name: event.organization_name,
  },
});

/**
 * Submit, and if the server warns about duplicates or a full type, ask the
 * organiser and resubmit with their answer.
 */
const submitWithPrompts = async (send, body, setErrors) => {
  try {
    return await send(body);
  } catch (err) {
    const data = err?.response?.data || {};
    if (data.error_code === 'DUPLICATE_WARNING') {
      const go = await new Promise((resolve) => Modal.confirm({
        title: 'These people may already be registered',
        width: 390,
        content: (
          <ul className="mt-2 space-y-1.5 text-sm">
            {data.duplicates.map((d, i) => (
              <li key={i}>
                <span className="font-semibold">{d.participant_name}</span>{' '}
                <span className="text-fg-subtle">({d.matched_on}: {d.value})</span> is on{' '}
                <span className="font-mono">{d.registration_number}</span>{d.company_name ? ` · ${d.company_name}` : ''} · {REG_STATUS[d.status]?.short}
              </li>
            ))}
          </ul>
        ),
        okText: 'Save anyway',
        cancelText: 'Go back',
        onOk: () => resolve(true),
        onCancel: () => resolve(false),
      }));
      return go ? submitWithPrompts(send, { ...body, confirm_duplicates: true }, setErrors) : null;
    }
    if (data.error_code === 'CAPACITY_FULL') {
      const go = await new Promise((resolve) => Modal.confirm({
        title: 'Not enough places',
        content: `${data.message} Add this registration anyway, over the limit?`,
        okText: 'Add over the limit',
        okButtonProps: { danger: true },
        cancelText: 'Go back',
        onOk: () => resolve(true),
        onCancel: () => resolve(false),
      }));
      return go ? submitWithPrompts(send, { ...body, allow_over_capacity: true }, setErrors) : null;
    }
    const fieldErrors = apiFieldErrors(err);
    setErrors(fieldErrors);
    message.error(Object.keys(fieldErrors).length ? 'Please fix the highlighted fields' : apiMessage(err, 'Could not save'));
    return null;
  }
};

const RegistrationDrawer = ({ orgId, event, registrationId, onClose, onChanged }) => {
  const [reg, setReg] = useState(null);
  const [token, setToken] = useState(null);
  const [editing, setEditing] = useState(false);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setReg((await eventsService.registration(orgId, event.id, registrationId)).data);
    } catch (e) {
      message.error(apiMessage(e, 'Could not load the registration'));
      onClose();
    }
  }, [orgId, event.id, registrationId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { setReg(null); setToken(null); setEditing(false); load(); }, [load]);

  const act = async (action, confirm, payload = {}) => {
    const run = async (extra = {}) => {
      try {
        const data = (await eventsService.registrationAction(orgId, event.id, registrationId, action, { ...payload, ...extra })).data;
        setReg(data);
        if (data.pass_token) setToken(data.pass_token);
        onChanged();
        message.success({ approve: 'Approved', reject: 'Rejected', cancel: 'Registration cancelled',
          'new-pass-link': 'New pass link created', 'reissue-qr': 'New QR code issued' }[action]);
      } catch (e) {
        message.error(apiMessage(e, 'That didn’t work'));
      }
    };
    if (!confirm) return run();
    let reason = '';
    Modal.confirm({
      title: confirm.title,
      content: (
        <div className="space-y-3">
          <p>{confirm.text}</p>
          {confirm.reason && (
            <input className="ah-input" placeholder="Reason (optional)" onChange={(e) => { reason = e.target.value; }} maxLength={500} />
          )}
        </div>
      ),
      okText: confirm.ok,
      okButtonProps: { danger: confirm.danger },
      onOk: () => run(confirm.reason ? { reason } : {}),
    });
  };

  const saveEdit = async (body) => {
    setSaving(true);
    const data = await submitWithPrompts((b) => eventsService.updateRegistration(orgId, event.id, registrationId, b), body, setErrors);
    setSaving(false);
    if (data) {
      setReg(data.data);
      setEditing(false);
      onChanged();
      message.success('Registration saved');
    }
  };

  const status = reg ? REG_STATUS[reg.status] : null;
  const active = reg && ['PENDING', 'CONFIRMED'].includes(reg.status);

  return (
    <Drawer open onClose={onClose} width={Math.min(480, window.innerWidth)} title={reg ? `Registration ${reg.registration_number}` : 'Registration'}>
      {!reg && <div className="space-y-3">{[1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-24" />)}</div>}
      {reg && editing && (
        <RegistrationForm event={event} errors={errors} submitting={saving} submitLabel="Save changes" lockType allowFullTypes
          initial={reg} onSubmit={saveEdit} onCancel={() => { setEditing(false); setErrors({}); }} />
      )}
      {reg && !editing && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="font-display text-lg font-bold text-fg">{reg.company_name || reg.contact_name}</p>
              <p className="text-sm text-fg-muted">
                {reg.registration_type}{KIND[reg.kind]?.label !== reg.registration_type && ` · ${KIND[reg.kind]?.label}`}
                {' · '}{reg.participant_count} {reg.participant_count === 1 ? 'person' : 'people'}
              </p>
            </div>
            <Badge className={status.className}>{status.label}</Badge>
          </div>

          {(reg.possible_duplicate || reg.over_capacity) && (
            <div className="space-y-2">
              {reg.over_capacity && (
                <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">Added over the place limit by an organiser.</p>
              )}
              {reg.possible_duplicate && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                  <p className="flex items-center gap-1.5 font-semibold"><AlertTriangle className="h-4 w-4" aria-hidden="true" /> Possible duplicate</p>
                  {reg.duplicates.length ? (
                    <ul className="mt-1 list-disc pl-5">
                      {reg.duplicates.map((d, i) => (
                        <li key={i}>{d.participant_name} ({d.matched_on}) is also on <span className="font-mono">{d.registration_number}</span></li>
                      ))}
                    </ul>
                  ) : <p className="mt-1">The matching registration is no longer active.</p>}
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {reg.status === 'PENDING' && (
              <>
                <button type="button" className="ah-btn ah-btn-md ah-btn-primary" onClick={() => act('approve')}>
                  <Check className="h-4 w-4" aria-hidden="true" /> Approve
                </button>
                <button type="button" className="ah-btn ah-btn-md ah-btn-secondary"
                  onClick={() => act('reject', { title: 'Reject this registration?', text: 'Their places are freed. The attendee sees “Not approved” on their pass.', ok: 'Reject', danger: true, reason: true })}>
                  <X className="h-4 w-4" aria-hidden="true" /> Reject
                </button>
              </>
            )}
            {active && (
              <>
                <button type="button" className="ah-btn ah-btn-md ah-btn-secondary" onClick={() => setEditing(true)}>
                  <Pencil className="h-4 w-4" aria-hidden="true" /> Edit
                </button>
                <button type="button" className="ah-btn ah-btn-md ah-btn-ghost text-red-600"
                  onClick={() => act('cancel', { title: 'Cancel this registration?', text: 'Their places are freed and the QR code stops working.', ok: 'Cancel registration', danger: true, reason: true })}>
                  <Ban className="h-4 w-4" aria-hidden="true" /> Cancel
                </button>
              </>
            )}
          </div>

          <section>
            <h4 className="ah-field-label">Contact</h4>
            <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
              <div><dt className="inline text-fg-subtle">Name: </dt><dd className="inline text-fg">{reg.contact_name}</dd></div>
              {reg.contact_phone && <div><dt className="inline text-fg-subtle">Phone: </dt><dd className="inline text-fg">{reg.contact_phone}</dd></div>}
              {reg.contact_email && <div><dt className="inline text-fg-subtle">Email: </dt><dd className="inline text-fg">{reg.contact_email}</dd></div>}
              <div><dt className="inline text-fg-subtle">Registered: </dt><dd className="inline text-fg">{fmtUtc(reg.created_at)} · {reg.registration_source === 'ORGANIZER' ? 'by organiser' : 'online'}</dd></div>
              {reg.rejected_reason && <div className="sm:col-span-2"><dt className="inline text-fg-subtle">Reason: </dt><dd className="inline text-fg">{reg.rejected_reason}</dd></div>}
              {reg.cancel_reason && <div className="sm:col-span-2"><dt className="inline text-fg-subtle">Cancelled: </dt><dd className="inline text-fg">{reg.cancel_reason}</dd></div>}
            </dl>
          </section>

          <section>
            <h4 className="ah-field-label">Participants · {reg.checked_in_count} of {reg.participant_count} arrived</h4>
            <ul className="divide-y divide-line rounded-xl border border-line">
              {reg.participants.map((p) => (
                <li key={p.id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2.5 text-sm">
                  <div className="min-w-0">
                    <p className="font-medium text-fg">{p.full_name}</p>
                    <p className="text-xs text-fg-subtle">
                      {[p.designation, p.organization, p.phone, p.email, p.city, p.id_type && `${p.id_type} ••${p.id_last4 || ''}`].filter(Boolean).join(' · ')}
                    </p>
                  </div>
                  {p.checkins.length > 0 && (
                    <span className="text-xs text-green-700">
                      Arrived {p.checkins.map((c) => c.time.replace('T', ' ')).join(', ')}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>

          <section className="space-y-3">
            <h4 className="ah-field-label">Pass</h4>
            {token && (
              <div className="rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-800">
                <p className="font-semibold">New pass link. Copy it now: it can’t be shown again.</p>
                <p className="mt-1 break-all font-mono text-xs">{passUrl(token)}</p>
              </div>
            )}
            <PassCard pass={toPass(reg, event)} link={token ? passUrl(token) : null} compact
              pdf={(format, o = {}) => eventsService.passPdf(orgId, event.id, reg.id, { format, per_attendee: o.perAttendee ? 1 : undefined })} />
            {active && (
              <div className="flex flex-wrap gap-2">
                <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary"
                  onClick={() => act('new-pass-link', { title: 'Create a new pass link?', text: 'The old link stops working. Use this when the attendee lost their link.', ok: 'Create link' })}>
                  <RefreshCw className="h-4 w-4" aria-hidden="true" /> New pass link
                </button>
                <button type="button" className="ah-btn ah-btn-sm ah-btn-ghost"
                  onClick={() => act('reissue-qr', { title: 'Issue a new QR code?', text: 'The current QR code stops working at the gate. The pass link shows the new one.', ok: 'Issue new QR' })}>
                  <QrCode className="h-4 w-4" aria-hidden="true" /> New QR code
                </button>
              </div>
            )}
          </section>
        </div>
      )}
    </Drawer>
  );
};

const EventRegistrations = ({ orgId, event, onChanged }) => {
  const [rows, setRows] = useState(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({ status: 'ACTIVE', type_id: '', checkin: '', duplicate: false, search: '' });
  const [openId, setOpenId] = useState(null);
  const [adding, setAdding] = useState(false);
  const [addErrors, setAddErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [created, setCreated] = useState(null);

  const load = useCallback(async () => {
    try {
      const res = await eventsService.registrations(orgId, event.id, {
        page, per_page: PER_PAGE,
        status: filters.status === 'ALL' ? undefined : filters.status,
        type_id: filters.type_id || undefined,
        checkin: filters.checkin || undefined,
        duplicate: filters.duplicate ? 1 : undefined,
        search: filters.search || undefined,
      });
      setRows(res.data);
      setTotal(res.pagination?.total || 0);
    } catch (e) {
      setRows([]);
      message.error(apiMessage(e, 'Could not load registrations'));
    }
  }, [orgId, event.id, page, filters]);

  useEffect(() => {
    const t = setTimeout(load, filters.search ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, filters.search]);

  const setFilter = (key, value) => { setPage(1); setFilters((f) => ({ ...f, [key]: value })); };
  const refresh = () => { load(); onChanged(); };

  const add = async (body) => {
    setSaving(true);
    setAddErrors({});
    const res = await submitWithPrompts((b) => eventsService.register(orgId, event.id, b), body, setAddErrors);
    setSaving(false);
    if (res) {
      setAdding(false);
      setCreated(res.data);
      refresh();
    }
  };

  const canAdd = event.status !== 'CANCELLED' && event.state !== 'ended';
  const { busy: printing, download } = usePassDownload();
  const typeName = event.registration_types.find((t) => t.id === filters.type_id)?.name;
  const printPasses = ({ key }) => {
    const [format, each] = key.split(':');
    const params = { format, per_attendee: each ? 1 : undefined, type_id: filters.type_id || undefined };
    download(key, () => eventsService.passesPdf(orgId, event.id, params), `passes-${format}.pdf`);
  };
  const printMenu = {
    onClick: printPasses,
    items: [
      { type: 'group', label: `Confirmed passes${typeName ? ` · ${typeName}` : ''}`, children: [
        { key: 'a4', label: 'A4 pages, one per registration' },
        { key: 'ticket', label: 'Tickets, one per registration' },
        { key: 'ticket:each', label: 'Tickets, one per person (own QR each)' },
      ] },
    ],
  };
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-subtle" aria-hidden="true" />
          <input className="ah-input pl-9" placeholder="Name, company, phone, number…" value={filters.search}
            onChange={(e) => setFilter('search', e.target.value)} aria-label="Search registrations" />
        </div>
        <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
          <Dropdown menu={printMenu} trigger={['click']} disabled={Boolean(printing)}>
            <button type="button" className="ah-btn ah-btn-md ah-btn-secondary w-full sm:w-auto">
              <Printer className="h-4 w-4" aria-hidden="true" /> {printing ? 'Preparing…' : 'Print passes'}
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            </button>
          </Dropdown>
          {canAdd && (
            <button type="button" className="ah-btn ah-btn-md ah-btn-primary w-full sm:w-auto" onClick={() => { setAddErrors({}); setAdding(true); }}>
              <UserPlus className="h-4 w-4" aria-hidden="true" /> Add registration
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center">
        <select className="ah-input h-9 w-full sm:w-auto text-sm" value={filters.status} onChange={(e) => setFilter('status', e.target.value)} aria-label="Status">
          <option value="ACTIVE">Pending + confirmed</option>
          <option value="PENDING">Waiting for approval</option>
          <option value="CONFIRMED">Confirmed</option>
          <option value="REJECTED">Rejected</option>
          <option value="CANCELLED">Cancelled</option>
          <option value="ALL">All</option>
        </select>
        <select className="ah-input h-9 w-full sm:w-auto text-sm" value={filters.type_id} onChange={(e) => setFilter('type_id', e.target.value)} aria-label="Registration type">
          <option value="">All types</option>
          {event.registration_types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <select className="ah-input h-9 w-full sm:w-auto text-sm" value={filters.checkin} onChange={(e) => setFilter('checkin', e.target.value)} aria-label="Arrival">
          <option value="">Any arrival</option>
          <option value="none">Nobody arrived</option>
          <option value="partial">Some arrived</option>
          <option value="all">Everyone arrived</option>
        </select>
        <label className="inline-flex h-9 items-center gap-2 rounded-xl border border-line px-3 text-sm text-fg-muted">
          <input type="checkbox" className="accent-brand-600" checked={filters.duplicate} onChange={(e) => setFilter('duplicate', e.target.checked)} />
          <span className="truncate">Duplicates</span>
        </label>
        <span className="col-span-2 text-sm text-fg-subtle sm:col-span-1 sm:ml-auto">{total} registration{total === 1 ? '' : 's'}</span>
      </div>

      {/* Mobile card list */}
      <div className="space-y-2.5 md:hidden">
        {rows === null && [1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-24 rounded-xl" />)}
        {rows?.length === 0 && (
          <div className="ah-card px-4 py-10 text-center text-sm text-fg-subtle">No registrations here yet.</div>
        )}
        {rows?.map((r) => {
          const s = REG_STATUS[r.status];
          return (
            <button key={r.id} type="button" onClick={() => setOpenId(r.id)}
              className="ah-card ah-card-hover block w-full p-3.5 text-left">
              <div className="flex items-start justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-fg-muted">{r.registration_number}</span>
                <Badge className={s.className}>{s.short}</Badge>
              </div>
              <p className="mt-1.5 font-semibold text-fg">{r.company_name || r.contact_name}</p>
              {r.company_name && <p className="text-xs text-fg-subtle">{r.contact_name}</p>}
              {(r.possible_duplicate || r.over_capacity) && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {r.possible_duplicate && <Badge className="bg-amber-50 text-amber-700 ring-amber-200">Possible duplicate</Badge>}
                  {r.over_capacity && <Badge className="bg-amber-50 text-amber-700 ring-amber-200">Over limit</Badge>}
                </div>
              )}
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line pt-2 text-xs text-fg-muted">
                <span>{r.registration_type} · <strong className="tabular text-fg">{r.checked_in_count}/{r.participant_count}</strong> arrived</span>
                <span className="text-fg-subtle">{fmtUtc(r.created_at)}</span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Desktop table */}
      <div className="hidden overflow-x-auto rounded-xl border border-line md:block">
        <table className="w-full min-w-[51.4286rem] text-sm">
          <thead className="bg-surface-muted text-left text-xs font-semibold uppercase tracking-wide text-fg-subtle">
            <tr>
              <th className="px-3 py-2.5">Number</th>
              <th className="px-3 py-2.5">Name / company</th>
              <th className="px-3 py-2.5">Type</th>
              <th className="px-3 py-2.5 text-right">People</th>
              <th className="px-3 py-2.5 text-right">Arrived</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Registered</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows === null && (
              <tr><td colSpan={7} className="px-3 py-6"><div className="ah-skeleton h-6" /></td></tr>
            )}
            {rows?.length === 0 && (
              <tr><td colSpan={7} className="px-3 py-10 text-center text-fg-subtle">No registrations here yet.</td></tr>
            )}
            {rows?.map((r) => {
              const s = REG_STATUS[r.status];
              return (
                <tr key={r.id} className="cursor-pointer hover:bg-surface-muted/60" onClick={() => setOpenId(r.id)}>
                  <td className="px-3 py-2.5 font-mono text-xs text-fg">{r.registration_number}</td>
                  <td className="px-3 py-2.5">
                    <p className="font-medium text-fg">{r.company_name || r.contact_name}</p>
                    {r.company_name && <p className="text-xs text-fg-subtle">{r.contact_name}</p>}
                    <div className="mt-0.5 flex gap-1">
                      {r.possible_duplicate && <Badge className="bg-amber-50 text-amber-700 ring-amber-200">Possible duplicate</Badge>}
                      {r.over_capacity && <Badge className="bg-amber-50 text-amber-700 ring-amber-200">Over limit</Badge>}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-fg-muted">{r.registration_type}</td>
                  <td className="px-3 py-2.5 text-right tabular text-fg">{r.participant_count}</td>
                  <td className="px-3 py-2.5 text-right tabular text-fg">{r.checked_in_count}</td>
                  <td className="px-3 py-2.5"><Badge className={s.className}>{s.short}</Badge></td>
                  <td className="px-3 py-2.5 text-fg-muted">{fmtUtc(r.created_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {pages > 1 && (
        <div className="flex items-center justify-between gap-2 text-sm sm:justify-end">
          <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            <ChevronLeft className="h-4 w-4" aria-hidden="true" /> Previous
          </button>
          <span className="text-fg-muted">Page {page} of {pages}</span>
          <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Next <ChevronRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      <Modal title="Add registration" open={adding} onCancel={() => setAdding(false)} footer={null} width={570} destroyOnHidden>
        <p className="mb-4 text-sm text-fg-muted">Registrations you add are confirmed straight away. A full type can still be chosen; you’ll be asked to confirm.</p>
        <RegistrationForm event={event} errors={addErrors} submitting={saving} submitLabel="Save registration" allowFullTypes
          onSubmit={add} onCancel={() => setAdding(false)} />
      </Modal>

      <Modal title="Registration saved" open={Boolean(created)} onCancel={() => setCreated(null)} width={465}
        footer={<button type="button" className="ah-btn ah-btn-md ah-btn-secondary" onClick={() => setCreated(null)}>Done</button>}>
        {created && (
          <div className="space-y-3">
            <p className="text-sm text-fg-muted">Give the attendee their pass: download it, or copy the link and send it to them.</p>
            <div className="flex items-center gap-2 rounded-xl bg-surface-muted px-3 py-2">
              <span className="min-w-0 flex-1 truncate font-mono text-xs text-fg">{passUrl(created.pass_token)}</span>
              <button type="button" className="ah-btn ah-btn-sm ah-btn-ghost" onClick={async () => { if (await copyText(passUrl(created.pass_token))) message.success('Pass link copied'); }}>
                <Copy className="h-4 w-4" aria-hidden="true" /> Copy
              </button>
            </div>
            <PassCard pass={toPass(created, event)} link={passUrl(created.pass_token)} compact
              pdf={(format, o = {}) => eventsService.passPdf(orgId, event.id, created.id, { format, per_attendee: o.perAttendee ? 1 : undefined })} />
          </div>
        )}
      </Modal>

      {openId && (
        <RegistrationDrawer orgId={orgId} event={event} registrationId={openId} onClose={() => setOpenId(null)} onChanged={refresh} />
      )}
    </div>
  );
};

export default EventRegistrations;
