/**
 * Registration form shared by the public event page and the organiser's
 * "Add registration" window, so both collect exactly the same details.
 *
 * Individual: one person. Group / Company: a name, a coordinator, and every
 * participant's details. Which fields show (and which are required) follows
 * the event's form settings.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, Building2, Check, Plus, Trash2, User, Users } from 'lucide-react';
import { fmtMoney, ID_TYPES, KIND, priceLabel, quote } from './eventUtils';

const blankPerson = () => ({
  full_name: '', email: '', phone: '', designation: '', organization: '', city: '', id_type: '', id_last4: '',
});

const KIND_ICON = { INDIVIDUAL: User, GROUP: Users, COMPANY: Building2 };

/** How an organiser-added registration of a paid type is paid. */
const paymentModes = (isRazorpay) => [
  { id: 'paid', label: 'Already paid', hint: 'Cash, bank transfer or cheque. Confirmed straight away.' },
  isRazorpay
    ? {
      id: 'upi',
      label: 'Attendee pays online (Razorpay)',
      hint: 'Send them the pass link: they pay via UPI QR, card, or netbanking and get confirmed automatically.',
    }
    : {
      id: 'upi',
      label: 'Attendee pays by UPI',
      hint: 'Send them the pass link: they pay there and you confirm it.',
    },
  { id: 'waived', label: 'Free of charge', hint: 'Guest, sponsor or staff. Confirmed straight away.' },
];

const placesText = (t) => {
  if (t.available === null || t.available === undefined) return 'Places available';
  if (t.available === 0) return 'Full';
  return `${t.available} place${t.available === 1 ? '' : 's'} left`;
};

const FieldError = ({ text }) =>
  text ? (
    <p className="ah-error flex items-center gap-1" role="alert">
      <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {text}
    </p>
  ) : null;

const RegistrationForm = ({
  event,
  errors = {},
  submitting = false,
  submitLabel = 'Register',
  onSubmit,
  onCancel,
  allowFullTypes = false,
  initial = null,
  lockType = false,
  publicForm = false,
}) => {
  // An edited registration keeps its type even if that type was switched off since
  const types = useMemo(
    () => (event.registration_types || []).filter((t) => t.is_active !== false || t.id === initial?.registration_type_id),
    [event, initial],
  );
  const fields = event.form_fields || {};
  const firstOpen = types.find((t) => allowFullTypes || !t.is_full) || types[0];

  const [typeId, setTypeId] = useState(initial?.registration_type_id || firstOpen?.id || '');
  const [company, setCompany] = useState({
    company_name: initial?.company_name || '',
    contact_name: initial?.contact_name || '',
    contact_phone: initial?.contact_phone || '',
    contact_email: initial?.contact_email || '',
  });
  const [people, setPeople] = useState(
    initial?.participants?.length ? initial.participants.map((p) => ({ ...blankPerson(), ...p })) : [blankPerson()],
  );
  const [honeypot, setHoneypot] = useState('');
  const [payMode, setPayMode] = useState('paid');
  const [payRef, setPayRef] = useState('');

  const type = types.find((t) => t.id === typeId) || null;
  const isGroup = type && type.kind !== 'INDIVIDUAL';
  const minP = type?.min_participants || 1;
  const maxP = type?.max_participants_per_registration || 1;
  const gstRate = event.payment?.gst_rate ?? 0;
  const isRazorpay = event.payment?.provider === 'RAZORPAY';
  const paid = Number(type?.price) > 0;
  const paymentReady = Boolean(event.payment?.ready);
  const paymentNotReady = publicForm && paid && event.payment?.ready === false;
  const askPayMode = paid && !publicForm && !initial; // organiser adding someone to a paid type
  const totals = paid ? quote(type.price, people.length, gstRate) : null;

  // Keep the participant rows within the selected type's limits
  useEffect(() => {
    if (!type) return;
    setPeople((rows) => {
      if (type.kind === 'INDIVIDUAL') return rows.slice(0, 1);
      if (rows.length < minP) return [...rows, ...Array.from({ length: minP - rows.length }, blankPerson)];
      if (rows.length > maxP) return rows.slice(0, maxP);
      return rows;
    });
  }, [typeId]); // eslint-disable-line react-hooks/exhaustive-deps

  const setPerson = (index, key, value) =>
    setPeople((rows) => rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)));

  const handleSubmit = (e) => {
    e.preventDefault();
    if (paymentNotReady) return;
    const participants = people.map((p) => {
      const out = { full_name: p.full_name.trim() };
      if (p.id) out.id = p.id;
      ['email', 'phone', 'designation', 'organization', 'city'].forEach((k) => {
        if (fields[k]?.enabled) out[k] = (p[k] || '').trim();
      });
      if (fields.id_number?.enabled) {
        out.id_type = p.id_type;
        out.id_last4 = (p.id_last4 || '').trim();
      }
      return out;
    });
    const payload = { registration_type_id: typeId, participants };
    if (isGroup) Object.assign(payload, Object.fromEntries(Object.entries(company).map(([k, v]) => [k, v.trim()])));
    if (publicForm) payload.website = honeypot;
    if (askPayMode) {
      payload.payment_mode = payMode;
      payload.payment_reference = payMode === 'upi' ? '' : payRef.trim();
    }
    onSubmit(payload);
  };

  const err = (key) => errors[key];
  const input = (props) => <input className="ah-input" {...props} />;

  const personFields = (p, i) => {
    const key = (k) => `participants.${i}.${k}`;
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="ah-label" htmlFor={`p${i}-name`}>Full name<span className="ml-0.5 text-red-500">*</span></label>
          {input({ id: `p${i}-name`, value: p.full_name, onChange: (e) => setPerson(i, 'full_name', e.target.value),
            'aria-invalid': err(key('full_name')) ? 'true' : 'false', maxLength: 150, autoComplete: i === 0 && !isGroup ? 'name' : 'off' })}
          <FieldError text={err(key('full_name'))} />
        </div>
        {fields.phone?.enabled && (
          <div>
            <label className="ah-label" htmlFor={`p${i}-phone`}>
              Phone{fields.phone.required && <span className="ml-0.5 text-red-500">*</span>}
            </label>
            {input({ id: `p${i}-phone`, type: 'tel', value: p.phone, onChange: (e) => setPerson(i, 'phone', e.target.value),
              'aria-invalid': err(key('phone')) ? 'true' : 'false', maxLength: 32, placeholder: '+91 98765 43210' })}
            <FieldError text={err(key('phone'))} />
          </div>
        )}
        {fields.email?.enabled && (
          <div>
            <label className="ah-label" htmlFor={`p${i}-email`}>
              Email{fields.email.required && <span className="ml-0.5 text-red-500">*</span>}
            </label>
            {input({ id: `p${i}-email`, type: 'email', value: p.email, onChange: (e) => setPerson(i, 'email', e.target.value),
              'aria-invalid': err(key('email')) ? 'true' : 'false', maxLength: 255 })}
            <FieldError text={err(key('email'))} />
          </div>
        )}
        {[['designation', 'Designation', 150], ['organization', 'Organisation', 200], ['city', 'City', 100]].map(([k, label, max]) =>
          fields[k]?.enabled ? (
            <div key={k}>
              <label className="ah-label" htmlFor={`p${i}-${k}`}>
                {label}{fields[k].required && <span className="ml-0.5 text-red-500">*</span>}
              </label>
              {input({ id: `p${i}-${k}`, value: p[k], onChange: (e) => setPerson(i, k, e.target.value),
                'aria-invalid': err(key(k)) ? 'true' : 'false', maxLength: max })}
              <FieldError text={err(key(k))} />
            </div>
          ) : null,
        )}
        {fields.id_number?.enabled && (
          <div className="sm:col-span-2">
            <span className="ah-label">
              ID proof{fields.id_number.required && <span className="ml-0.5 text-red-500">*</span>}
            </span>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-[minmax(0,1fr)_8rem] sm:gap-3">
              <select className="ah-input" value={p.id_type} onChange={(e) => setPerson(i, 'id_type', e.target.value)}
                aria-label="ID type" aria-invalid={err(key('id_number')) ? 'true' : 'false'}>
                <option value="">Choose ID type</option>
                {ID_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              {input({ value: p.id_last4, onChange: (e) => setPerson(i, 'id_last4', e.target.value.replace(/[^A-Za-z0-9]/g, '').slice(0, 4)),
                placeholder: 'Last 4', 'aria-label': 'Last 4 characters of the ID', maxLength: 4, inputMode: 'text' })}
            </div>
            <p className="ah-help">Only the last 4 characters are stored, never the full number.</p>
            <FieldError text={err(key('id_number'))} />
          </div>
        )}
      </div>
    );
  };

  if (!types.length) {
    return <p className="ah-callout text-sm">There are no registration types open for this event.</p>;
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-7">
      {/* Type */}
      {!lockType && (
        <fieldset>
          <legend className="text-[1.0714rem] font-semibold text-fg mb-3">Registration type</legend>
          <div role="radiogroup" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {types.map((t) => {
              const Icon = KIND_ICON[t.kind] || User;
              const selected = t.id === typeId;
              const disabled = t.is_full && !allowFullTypes;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={disabled}
                  onClick={() => setTypeId(t.id)}
                  className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-all focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 disabled:cursor-not-allowed disabled:opacity-50 ${
                    selected ? 'border-brand-500 bg-brand-50 ring-4 ring-brand-500/10' : 'border-line bg-surface hover:border-line-strong'
                  }`}
                >
                  <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${selected ? 'bg-brand-600 text-white' : 'bg-surface-muted text-fg-muted'}`}>
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between gap-2">
                      <span className={`font-semibold ${selected ? 'text-brand-700' : 'text-fg'}`}>{t.name}</span>
                      {selected && <Check className="h-4 w-4 text-brand-600" aria-hidden="true" />}
                    </span>
                    {(Number(t.price) > 0 || types.some((x) => Number(x.price) > 0)) && (
                      <span className="mt-0.5 block text-sm font-semibold text-fg">
                        {priceLabel(t.price, gstRate)}{Number(t.price) > 0 && t.kind !== 'INDIVIDUAL' ? ' per person' : ''}
                      </span>
                    )}
                    <span className="mt-0.5 block text-xs text-fg-subtle">
                      {[
                        KIND[t.kind]?.label !== t.name && KIND[t.kind]?.label,
                        t.kind !== 'INDIVIDUAL' && (t.min_participants === t.max_participants_per_registration
                          ? `${t.min_participants} people` : `${t.min_participants}–${t.max_participants_per_registration} people`),
                        placesText(t),
                      ].filter(Boolean).join(' · ')}
                    </span>
                    {t.description && <span className="mt-1 block text-sm text-fg-muted">{t.description}</span>}
                    {t.requires_approval && !allowFullTypes && (
                      <span className="mt-1.5 inline-block text-xs font-medium text-amber-700">Needs organiser approval</span>
                    )}
                  </span>
                </button>
              );
            })}
          </div>
          <FieldError text={err('registration_type_id')} />
        </fieldset>
      )}

      {/* Company / group */}
      {isGroup && (
        <fieldset className="space-y-4">
          <legend className="text-[1.0714rem] font-semibold text-fg mb-3">{type.kind === 'COMPANY' ? 'Company details' : 'Group details'}</legend>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className="ah-label" htmlFor="company_name">
                {type.kind === 'COMPANY' ? 'Company name' : 'Group name'}<span className="ml-0.5 text-red-500">*</span>
              </label>
              {input({ id: 'company_name', value: company.company_name, maxLength: 200,
                onChange: (e) => setCompany({ ...company, company_name: e.target.value }),
                'aria-invalid': err('company_name') ? 'true' : 'false' })}
              <FieldError text={err('company_name')} />
            </div>
            <div>
              <label className="ah-label" htmlFor="contact_name">Coordinator name<span className="ml-0.5 text-red-500">*</span></label>
              {input({ id: 'contact_name', value: company.contact_name, maxLength: 150,
                onChange: (e) => setCompany({ ...company, contact_name: e.target.value }),
                'aria-invalid': err('contact_name') ? 'true' : 'false' })}
              <FieldError text={err('contact_name')} />
            </div>
            <div>
              <label className="ah-label" htmlFor="contact_phone">Coordinator phone<span className="ml-0.5 text-red-500">*</span></label>
              {input({ id: 'contact_phone', type: 'tel', value: company.contact_phone, maxLength: 32,
                onChange: (e) => setCompany({ ...company, contact_phone: e.target.value }),
                'aria-invalid': err('contact_phone') ? 'true' : 'false' })}
              <FieldError text={err('contact_phone')} />
            </div>
            <div className="sm:col-span-2">
              <label className="ah-label" htmlFor="contact_email">
                Coordinator email<span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>
              </label>
              {input({ id: 'contact_email', type: 'email', value: company.contact_email, maxLength: 255,
                onChange: (e) => setCompany({ ...company, contact_email: e.target.value }),
                'aria-invalid': err('contact_email') ? 'true' : 'false' })}
              <FieldError text={err('contact_email')} />
            </div>
          </div>
        </fieldset>
      )}

      {/* People */}
      <fieldset>
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
          <legend className="text-[1.0714rem] font-semibold text-fg">
            {isGroup ? `Participants (${people.length})` : publicForm ? 'Your details' : 'Attendee details'}
          </legend>
          {isGroup && (
            <span className="text-xs text-fg-subtle">
              {minP === maxP ? `Exactly ${minP} people` : `${minP} to ${maxP} people`}
            </span>
          )}
        </div>
        <FieldError text={err('participants')} />
        <div className="space-y-3">
          {people.map((p, i) => (
            <div key={i} className={isGroup ? 'rounded-xl border border-line bg-surface-muted/40 p-3.5 sm:p-4' : ''}>
              {isGroup && (
                <div className="mb-3 flex items-center justify-between">
                  <span className="text-sm font-semibold text-fg">Person {i + 1}</span>
                  {people.length > minP && (
                    <button type="button" onClick={() => setPeople(people.filter((_, j) => j !== i))}
                      className="ah-btn ah-btn-sm ah-btn-ghost text-red-600" aria-label={`Remove person ${i + 1}`}>
                      <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove
                    </button>
                  )}
                </div>
              )}
              {personFields(p, i)}
            </div>
          ))}
        </div>
        {isGroup && people.length < maxP && (
          <button type="button" onClick={() => setPeople([...people, blankPerson()])} className="ah-btn ah-btn-md ah-btn-secondary mt-3 w-full sm:w-auto">
            <Plus className="h-4 w-4" aria-hidden="true" /> Add person
          </button>
        )}
      </fieldset>

      {publicForm && (
        // Honeypot: hidden from people, filled by bots. The id, name and label avoid words like
        // "website"/"email", and autocomplete uses an unknown token, because browsers ignore
        // autocomplete="off" and autofill used to put the visitor's email here, which blocked
        // real registrations. The payload key stays `website` (the backend checks it).
        <div aria-hidden="true" style={{ position: 'absolute', left: '-10000px', width: 1, height: 1, overflow: 'hidden' }}>
          <label htmlFor="ah-hp-field">Leave this empty</label>
          <input
            id="ah-hp-field"
            name="ah_hp_field"
            type="text"
            tabIndex={-1}
            autoComplete="ah-hp-ignore"
            data-lpignore="true"
            data-1p-ignore="true"
            data-bwignore="true"
            data-form-type="other"
            value={honeypot}
            onChange={(e) => setHoneypot(e.target.value)}
          />
        </div>
      )}

      {totals && (
        <div className="rounded-xl border border-line bg-surface-muted/50 p-4 text-sm" aria-live="polite">
          <dl className="space-y-1.5">
            <div className="flex justify-between gap-3 text-fg-muted">
              <dt>{fmtMoney(type.price)} × {people.length} {people.length === 1 ? 'person' : 'people'}</dt>
              <dd className="tabular">{fmtMoney(totals.fee)}</dd>
            </div>
            {gstRate > 0 && (
              <div className="flex justify-between gap-3 text-fg-muted">
                <dt>GST {gstRate}%</dt>
                <dd className="tabular">{fmtMoney(totals.tax)}</dd>
              </div>
            )}
            <div className="flex justify-between gap-3 border-t border-line pt-1.5 text-base font-semibold text-fg">
              <dt>Total</dt>
              <dd className="tabular">{fmtMoney(totals.total)}</dd>
            </div>
          </dl>
          {publicForm && (
            <p className="mt-2 text-xs text-fg-subtle">
              {isRazorpay
                ? 'You pay online on the next step (UPI QR, cards, or netbanking). Your QR pass is issued automatically once payment succeeds.'
                : 'You pay by UPI on the next step. Your QR pass is issued once the organiser confirms the payment.'}
            </p>
          )}
        </div>
      )}

      {paymentNotReady && (
        <div role="alert" className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <span>
            {isRazorpay
              ? 'Online payment is not configured for this event yet. Please contact the organiser.'
              : 'Online UPI payment is not configured for this event yet. Please contact the organiser.'}
          </span>
        </div>
      )}

      {askPayMode && (
        <fieldset>
          <legend className="text-[1.0714rem] font-semibold text-fg mb-3">Payment</legend>
          <div role="radiogroup" className="space-y-2">
            {paymentModes(isRazorpay).map((m) => {
              const modeDisabled = m.id === 'upi' && !paymentReady;
              return (
                <label
                  key={m.id}
                  className={`flex items-start gap-3 rounded-xl border p-3 ${
                    modeDisabled
                      ? 'cursor-not-allowed border-line bg-surface-muted/50 opacity-60'
                      : payMode === m.id
                        ? 'cursor-pointer border-brand-500 bg-brand-50'
                        : 'cursor-pointer border-line'
                  }`}
                >
                  <input
                    type="radio"
                    name="payment_mode"
                    className="mt-1 accent-brand-600"
                    disabled={modeDisabled}
                    checked={payMode === m.id}
                    onChange={() => setPayMode(m.id)}
                  />
                  <span>
                    <span className="block text-sm font-semibold text-fg">{m.label}</span>
                    <span className="block text-xs text-fg-subtle">
                      {modeDisabled
                        ? (isRazorpay
                          ? 'Set up Razorpay under Payments before sending online payment links.'
                          : 'Set up your UPI ID under Payments before sending UPI payment links.')
                        : m.hint}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          {payMode !== 'upi' && (
            <div className="mt-3">
              <label className="ah-label" htmlFor="payment_reference">
                {payMode === 'paid' ? 'Receipt or transfer reference' : 'Reason'}
                <span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>
              </label>
              {input({ id: 'payment_reference', value: payRef, maxLength: 64, onChange: (e) => setPayRef(e.target.value),
                placeholder: payMode === 'paid' ? 'e.g. NEFT 778812 or receipt 15' : 'e.g. Sponsor guest' })}
            </div>
          )}
          <FieldError text={err('payment_mode')} />
        </fieldset>
      )}

      <div className="flex flex-col-reverse gap-2 border-t border-line pt-5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-end">
        {onCancel && (
          <button type="button" onClick={onCancel} className="ah-btn ah-btn-md ah-btn-ghost w-full sm:w-auto" disabled={submitting}>Cancel</button>
        )}
        <button type="submit" className={`ah-btn ah-btn-primary px-6 ${publicForm ? 'ah-btn-lg w-full sm:w-auto' : 'ah-btn-md w-full sm:w-auto'}`} disabled={submitting || !type || paymentNotReady}>
          {submitting && <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" />}
          {publicForm && paid ? 'Continue to payment' : submitLabel}
        </button>
      </div>
    </form>
  );
};

export default RegistrationForm;
