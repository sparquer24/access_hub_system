/**
 * Create / edit an event: details, dates, registration types (each with its
 * own capacity, approval rule, pass category and access areas), which form
 * fields to ask for, the pass design (banner, entry instructions, support
 * contacts) and whether the event is listed publicly.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Modal, message } from 'antd';
import {
  AlertCircle, ArrowLeft, Building2, CalendarDays, Eye, EyeOff, FileText, ImagePlus, IndianRupee, Layers, Plus, Settings2,
  Ticket, Trash2, User, Users,
} from 'lucide-react';
import { eventsService, apiFieldErrors, apiMessage, assetUrl } from '../../services/eventsService';
import { getTimezoneOptionsWith, getBrowserTimezone } from '../../utils/timezones';
import { fmtMoney, FORM_FIELDS, KIND, quote } from './eventUtils';
import { defaultCategory, PASS_CATEGORIES, readImageFile } from './passDesign';
import PassPreviewModal from './PassPreviewModal';
import EventPaymentsDrawer from './EventPaymentsDrawer';

const KIND_ICON = { INDIVIDUAL: User, GROUP: Users, COMPANY: Building2 };

const pad = (n) => String(n).padStart(2, '0');
const localInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const tomorrowAt = (h) => {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(h, 0, 0, 0);
  return localInput(d);
};

const newType = (kind = 'INDIVIDUAL') => ({
  key: Math.random().toString(36).slice(2),
  name: KIND[kind].label,
  kind,
  capacity: '',
  min_participants: kind === 'GROUP' ? 2 : 1,
  max_participants_per_registration: kind === 'INDIVIDUAL' ? 1 : kind === 'GROUP' ? 20 : 50,
  requires_approval: kind !== 'INDIVIDUAL',
  is_active: true,
  description: '',
  pass_category: defaultCategory(kind),
  access_text: '',
  price: '',
});

const EMPTY_PASS_SETTINGS = { entry_instructions: '', support_email: '', support_phone: '', support_website: '' };

const DEFAULT_FIELDS = {
  email: { enabled: true, required: false },
  phone: { enabled: true, required: true },
  designation: { enabled: false, required: false },
  organization: { enabled: false, required: false },
  city: { enabled: false, required: false },
  id_number: { enabled: false, required: false },
};

const Section = ({ icon: Icon, title, hint, action, children }) => (
  <section className="ah-card">
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3.5 sm:px-5 sm:py-4 lg:px-6">
      <div className="flex min-w-0 items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
          <Icon className="h-[1.2857rem] w-[1.2857rem]" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h3 className="font-semibold text-fg">{title}</h3>
          {hint && <p className="text-sm text-fg-muted">{hint}</p>}
        </div>
      </div>
      {action}
    </header>
    <div className="px-4 py-4 sm:px-5 sm:py-5 lg:px-6">{children}</div>
  </section>
);

const Err = ({ text }) => (text ? (
  <p className="ah-error flex items-center gap-1" role="alert"><AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />{text}</p>
) : null);

const Toggle = ({ checked, onChange, label, disabled }) => (
  <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
    className={`relative inline-flex h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-40 ${checked ? 'bg-brand-600' : 'bg-line-strong'}`}>
    <span className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-[#fff] shadow transition-transform ${checked ? 'translate-x-5' : ''}`} />
  </button>
);

const EventEditor = ({ orgId, organization, eventId, onSaved, onCancel }) => {
  const isEdit = Boolean(eventId);
  const [loading, setLoading] = useState(isEdit);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [categories, setCategories] = useState([]);
  const [catModal, setCatModal] = useState(false);
  const [newCat, setNewCat] = useState('');
  const [status, setStatus] = useState('DRAFT');
  const [banner, setBanner] = useState(null); // saved banner URL, or a new data URL
  const [bannerChanged, setBannerChanged] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewCategory, setPreviewCategory] = useState('');
  const [payments, setPayments] = useState(null); // the organisation's UPI / GST settings
  const [paymentsOpen, setPaymentsOpen] = useState(false);
  const createdIdRef = useRef(null);
  const regTypesRef = useRef(null);
  const [form, setForm] = useState({
    title: '',
    category_id: '',
    description: '',
    venue: '',
    timezone: organization?.timezone || getBrowserTimezone(),
    start_at: tomorrowAt(9),
    end_at: tomorrowAt(18),
    registration_start: '',
    registration_end: '',
    visibility: 'PUBLIC',
    allow_attendee_cancellation: true,
    form_fields: DEFAULT_FIELDS,
    pass_settings: EMPTY_PASS_SETTINGS,
    registration_types: [newType('INDIVIDUAL')],
  });

  const loadCategories = async () => {
    try {
      setCategories((await eventsService.categories(orgId)).data);
    } catch {
      /* the select still works without categories */
    }
  };

  useEffect(() => {
    loadCategories();
    eventsService.paymentSettings(orgId).then((res) => setPayments(res.data)).catch(() => {});
    if (!isEdit) return;
    (async () => {
      try {
        const e = (await eventsService.get(orgId, eventId)).data;
        setStatus(e.status);
        setForm({
          title: e.title,
          category_id: e.category_id || '',
          description: e.description || '',
          venue: e.venue || '',
          timezone: e.timezone,
          start_at: e.start_at,
          end_at: e.end_at,
          registration_start: e.registration_start || '',
          registration_end: e.registration_end || '',
          visibility: e.visibility,
          allow_attendee_cancellation: e.allow_attendee_cancellation,
          form_fields: e.form_fields,
          pass_settings: { ...EMPTY_PASS_SETTINGS, ...(e.pass_settings || {}) },
          registration_types: e.registration_types.map((t) => ({
            ...t, key: t.id, capacity: t.capacity ?? '', description: t.description || '',
            pass_category: t.pass_category || defaultCategory(t.kind), access_text: (t.access_areas || []).join(', '),
            price: Number(t.price) > 0 ? String(t.price) : '',
          })),
        });
        setBanner(e.banner_url ? assetUrl(e.banner_url) : null);
      } catch (err) {
        message.error(apiMessage(err, 'Could not load the event'));
        onCancel();
      } finally {
        setLoading(false);
      }
    })();
  }, [orgId, eventId]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (key, value) => {
    setForm((f) => ({ ...f, [key]: value }));
    if (errors[key]) setErrors((e) => ({ ...e, [key]: undefined }));
  };
  const setType = (index, key, value) => {
    setForm((f) => ({ ...f, registration_types: f.registration_types.map((t, i) => (i === index ? { ...t, [key]: value } : t)) }));
    const fieldKey = `registration_types.${index}.${key}`;
    if (errors[fieldKey] || errors.registration_types) {
      setErrors((e) => ({ ...e, [fieldKey]: undefined, registration_types: undefined }));
    }
  };
  const setKind = (index, kind) => {
    const fresh = newType(kind);
    setForm((f) => ({
      ...f,
      registration_types: f.registration_types.map((t, i) => (i === index ? {
        ...t, kind,
        name: Object.values(KIND).some((k) => k.label === t.name) ? fresh.name : t.name,
        // follow the kind unless the organiser chose a category themselves
        pass_category: t.pass_category === defaultCategory(t.kind) ? fresh.pass_category : t.pass_category,
        min_participants: fresh.min_participants,
        max_participants_per_registration: fresh.max_participants_per_registration,
      } : t)),
    }));
    if (errors.registration_types) setErrors((e) => ({ ...e, registration_types: undefined }));
  };
  const setField = (key, patch) =>
    setForm((f) => {
      const next = { ...f.form_fields[key], ...patch };
      if (!next.enabled) next.required = false;
      return { ...f, form_fields: { ...f.form_fields, [key]: next } };
    });

  const setPass = (key, value) => {
    setForm((f) => ({ ...f, pass_settings: { ...f.pass_settings, [key]: value } }));
    if (errors[`pass_settings.${key}`]) setErrors((e) => ({ ...e, [`pass_settings.${key}`]: undefined }));
  };
  const pickBanner = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      setBanner(await readImageFile(file, 'banner'));
      setBannerChanged(true);
      setErrors((x) => ({ ...x, banner_image: undefined }));
    } catch (err) {
      setErrors((x) => ({ ...x, banner_image: err.message }));
    }
  };

  const payload = () => ({
    ...form,
    ...(bannerChanged ? { banner_image: banner } : {}),
    category_id: form.category_id || null,
    registration_types: form.registration_types.map(({ key, access_text: accessText, ...t }) => ({
      ...t,
      access_areas: (accessText || '').split(',').map((a) => a.trim()).filter(Boolean),
      capacity: t.capacity === '' || t.capacity === null ? null : Number(t.capacity),
      price: t.price === '' || t.price === null || t.price === undefined ? 0 : t.price,
      min_participants: Number(t.min_participants) || 1,
      max_participants_per_registration: Number(t.max_participants_per_registration) || 1,
    })),
  });

  const save = async (publish = false) => {
    setSaving(true);
    setErrors({});
    try {
      const targetId = eventId || createdIdRef.current;
      let saved = targetId
        ? (await eventsService.update(orgId, targetId, payload())).data
        : (await eventsService.create(orgId, payload())).data;
      createdIdRef.current = saved.id;
      if (publish) saved = (await eventsService.setStatus(orgId, saved.id, 'publish')).data;
      setBannerChanged(false);
      message.success(publish ? 'Event published' : 'Event saved');
      onSaved(saved);
    } catch (err) {
      const fieldErrors = apiFieldErrors(err);
      setErrors(fieldErrors);
      const keys = Object.keys(fieldErrors);
      if (fieldErrors.registration_types) {
        regTypesRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      if (keys.length === 1 && fieldErrors.registration_types) {
        message.error(fieldErrors.registration_types, 6);
      } else {
        message.error(keys.length ? 'Please fix the highlighted fields' : apiMessage(err, 'Could not save the event'));
      }
    } finally {
      setSaving(false);
    }
  };

  const addCategory = async () => {
    if (!newCat.trim()) return;
    try {
      await eventsService.createCategory(orgId, newCat.trim());
      setNewCat('');
      loadCategories();
    } catch (err) {
      message.error(apiFieldErrors(err).name || apiMessage(err, 'Could not add the category'));
    }
  };
  const removeCategory = async (cat) => {
    try {
      await eventsService.deleteCategory(orgId, cat.id);
      if (form.category_id === cat.id) set('category_id', '');
      loadCategories();
    } catch (err) {
      message.error(apiMessage(err, 'Could not remove the category'));
    }
  };

  if (loading) {
    return <div className="space-y-4">{[1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-40" />)}</div>;
  }

  const typeErr = (i, key) => errors[`registration_types.${i}.${key}`];
  const gstRate = payments?.gst_rate ?? 18;
  const hasPaidTypes = form.registration_types.some((t) => Number(t.price) > 0);
  const hasActivePaidTypes = form.registration_types.some((t) => t.is_active && Number(t.price) > 0);
  const removedErrors = Object.entries(errors).filter(([k, v]) => k.startsWith('registration_types.removed') && v);

  return (
    <div className="space-y-5">
      <div>
        <button type="button" onClick={onCancel} className="inline-flex items-center gap-1.5 text-sm font-medium text-fg-muted hover:text-brand-700">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> {isEdit ? 'Back to event' : 'Events'}
        </button>
        <h2 className="mt-2 font-display text-xl font-bold text-fg">{isEdit ? 'Edit event' : 'New event'}</h2>
        <p className="text-sm text-fg-muted">
          {isEdit ? 'Changes apply straight away, including on the public page.' : 'Save as a draft first, or publish now to open registration.'}
        </p>
      </div>

      <Section icon={FileText} title="Event details">
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <div className="md:col-span-2">
            <label htmlFor="ev-title" className="ah-label">Title<span className="ml-0.5 text-red-500">*</span></label>
            <input id="ev-title" className="ah-input" value={form.title} maxLength={200} autoFocus={!isEdit}
              onChange={(e) => set('title', e.target.value)} aria-invalid={errors.title ? 'true' : 'false'} placeholder="e.g. Technology Conference 2027" />
            <Err text={errors.title} />
          </div>
          <div>
            <div className="flex items-baseline justify-between">
              <label htmlFor="ev-category" className="ah-label">Event type</label>
              <button type="button" onClick={() => setCatModal(true)} className="text-xs font-semibold text-brand-700 hover:underline">Manage types</button>
            </div>
            <select id="ev-category" className="ah-input" value={form.category_id} onChange={(e) => set('category_id', e.target.value)}>
              <option value="">No type</option>
              {categories.filter((c) => c.is_active || c.id === form.category_id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <Err text={errors.category_id} />
          </div>
          <div>
            <label htmlFor="ev-venue" className="ah-label">Venue</label>
            <input id="ev-venue" className="ah-input" value={form.venue} maxLength={255} onChange={(e) => set('venue', e.target.value)}
              placeholder="e.g. Main Auditorium, Hyderabad" />
            <Err text={errors.venue} />
          </div>
          <div className="md:col-span-2">
            <label htmlFor="ev-desc" className="ah-label">Description</label>
            <textarea id="ev-desc" className="ah-input h-auto min-h-[6rem] resize-y py-2.5" rows={4} maxLength={5000}
              value={form.description} onChange={(e) => set('description', e.target.value)} placeholder="What the event is about, the agenda, what to bring…" />
            <Err text={errors.description} />
          </div>
        </div>
      </Section>

      <Section icon={CalendarDays} title="Date and time" hint="Times are in the event’s time zone.">
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <div className="md:col-span-2">
            <label htmlFor="ev-tz" className="ah-label">Time zone</label>
            <select id="ev-tz" className="ah-input" value={form.timezone} onChange={(e) => set('timezone', e.target.value)}>
              {getTimezoneOptionsWith(form.timezone).map((tz) => <option key={tz.value} value={tz.value}>{tz.label}</option>)}
            </select>
            <Err text={errors.timezone} />
          </div>
          {[
            ['start_at', 'Starts', true], ['end_at', 'Ends', true],
            ['registration_start', 'Registration opens', false], ['registration_end', 'Registration closes', false],
          ].map(([key, label, required]) => (
            <div key={key}>
              <label htmlFor={`ev-${key}`} className="ah-label">
                {label}{required ? <span className="ml-0.5 text-red-500">*</span> : <span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>}
              </label>
              <input id={`ev-${key}`} type="datetime-local" className="ah-input" value={form[key]} onChange={(e) => set(key, e.target.value)}
                aria-invalid={errors[key] ? 'true' : 'false'} />
              <Err text={errors[key]} />
              {key === 'registration_start' && !errors[key] && <p className="ah-help">Empty: open as soon as you publish.</p>}
              {key === 'registration_end' && !errors[key] && <p className="ah-help">Empty: open until the event ends.</p>}
            </div>
          ))}
        </div>
      </Section>

      <Section icon={Layers} title="Registration types" hint="Each type has its own places. Groups and companies use one place per person."
        action={(
          <button type="button" onClick={() => setPaymentsOpen(true)} className="ah-btn ah-btn-sm ah-btn-secondary shrink-0">
            <IndianRupee className="h-4 w-4" aria-hidden="true" />
            {payments?.ready
              ? (payments?.payment_provider === 'RAZORPAY' ? 'Payment settings' : 'UPI settings')
              : 'Set up payments'}
          </button>
        )}>
        <div className="space-y-4">
          {form.registration_types.map((t, i) => {
            const locked = t.has_registrations;
            return (
              <div key={t.key} className={`rounded-xl border p-4 ${t.is_active ? 'border-line' : 'border-dashed border-line-strong opacity-75'}`}>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1fr)_auto]">
                  <div>
                    <label className="ah-label" htmlFor={`t${i}-name`}>Name</label>
                    <input id={`t${i}-name`} className="ah-input" value={t.name} maxLength={80} onChange={(e) => setType(i, 'name', e.target.value)}
                      aria-invalid={typeErr(i, 'name') ? 'true' : 'false'} placeholder="e.g. Individual, Company, VIP" />
                    <Err text={typeErr(i, 'name')} />
                  </div>
                  <div>
                    <span className="ah-label">Who registers</span>
                    <div className="ah-segmented grid w-full grid-cols-3 sm:inline-flex sm:w-auto" role="radiogroup" aria-label="Who registers">
                      {Object.entries(KIND).map(([kind, meta]) => {
                        const Icon = KIND_ICON[kind];
                        return (
                          <button key={kind} type="button" role="radio" aria-checked={t.kind === kind} disabled={locked && t.kind !== kind}
                            onClick={() => setKind(i, kind)} title={locked ? 'Can’t change once people have registered' : meta.hint}
                            className={`ah-segment justify-center px-2 sm:px-3 ${t.kind === kind ? 'ah-segment-active' : 'ah-segment-idle'} disabled:opacity-40`}>
                            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" /><span className="truncate">{meta.label}</span>
                          </button>
                        );
                      })}
                    </div>
                    <Err text={typeErr(i, 'kind')} />
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-4">
                  <div className={t.kind === 'INDIVIDUAL' ? 'col-span-2 md:col-span-1' : ''}>
                    <label className="ah-label" htmlFor={`t${i}-cap`}>Places</label>
                    <input id={`t${i}-cap`} type="number" min="1" className="ah-input" value={t.capacity} placeholder="No limit"
                      onChange={(e) => setType(i, 'capacity', e.target.value)} aria-invalid={typeErr(i, 'capacity') ? 'true' : 'false'} />
                    <Err text={typeErr(i, 'capacity')} />
                    {locked && !typeErr(i, 'capacity') && <p className="ah-help">{t.reserved} taken</p>}
                  </div>
                  {t.kind !== 'INDIVIDUAL' && (
                    <>
                      <div>
                        <label className="ah-label" htmlFor={`t${i}-min`}>Min. people</label>
                        <input id={`t${i}-min`} type="number" min="1" className="ah-input" value={t.min_participants}
                          onChange={(e) => setType(i, 'min_participants', e.target.value)} />
                        <Err text={typeErr(i, 'min_participants')} />
                      </div>
                      <div>
                        <label className="ah-label" htmlFor={`t${i}-max`}>Max. people</label>
                        <input id={`t${i}-max`} type="number" min="1" max="500" className="ah-input" value={t.max_participants_per_registration}
                          onChange={(e) => setType(i, 'max_participants_per_registration', e.target.value)} />
                        <Err text={typeErr(i, 'max_participants_per_registration')} />
                      </div>
                    </>
                  )}
                  <div className={t.kind === 'INDIVIDUAL' ? 'col-span-2 md:col-span-3' : 'col-span-2 md:col-span-1'}>
                    <span className="ah-label">Options</span>
                    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1.5 sm:pt-2 text-sm text-fg-muted">
                      <label className="inline-flex items-center gap-2">
                        <Toggle checked={t.requires_approval} onChange={(v) => setType(i, 'requires_approval', v)} label="Needs approval" />
                        Needs approval
                      </label>
                      <label className="inline-flex items-center gap-2">
                        <Toggle checked={t.is_active} onChange={(v) => setType(i, 'is_active', v)} label="Open for registration" />
                        Open
                      </label>
                    </div>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-3 sm:gap-4 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
                  <div>
                    <label className="ah-label" htmlFor={`t${i}-price`}>
                      Price per person <span className="text-xs font-normal text-fg-subtle">before GST</span>
                    </label>
                    <div className="relative">
                      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" aria-hidden="true">₹</span>
                      <input id={`t${i}-price`} type="number" min="0" step="0.01" inputMode="decimal" className="ah-input pl-7" value={t.price}
                        placeholder="0 = free" onChange={(e) => setType(i, 'price', e.target.value)}
                        aria-invalid={typeErr(i, 'price') ? 'true' : 'false'} />
                    </div>
                    <Err text={typeErr(i, 'price')} />
                  </div>
                  <p className="text-sm text-fg-muted md:self-center md:pt-5">
                    {Number(t.price) > 0
                      ? (
                        payments?.payment_provider === 'RAZORPAY'
                          ? <>Attendees pay <strong className="text-fg">{fmtMoney(quote(t.price, 1, gstRate).total)}</strong> per person
                            {gstRate > 0 ? ` (incl. ${gstRate}% GST)` : ''} online via Razorpay and receive their QR pass automatically.</>
                          : <>Attendees pay <strong className="text-fg">{fmtMoney(quote(t.price, 1, gstRate).total)}</strong> per person
                            {gstRate > 0 ? ` (incl. ${gstRate}% GST)` : ''} by UPI, and get their QR pass once you confirm the payment.</>
                      )
                      : 'Free: no payment step.'}
                  </p>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-3 sm:gap-4 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
                  <div>
                    <label className="ah-label" htmlFor={`t${i}-cat`}>Pass category</label>
                    <select id={`t${i}-cat`} className="ah-input" value={t.pass_category} onChange={(e) => setType(i, 'pass_category', e.target.value)}
                      aria-invalid={typeErr(i, 'pass_category') ? 'true' : 'false'}>
                      {Object.entries(PASS_CATEGORIES).map(([key, c]) => <option key={key} value={key}>{c.label} · {c.hint}</option>)}
                    </select>
                    <Err text={typeErr(i, 'pass_category')} />
                  </div>
                  <div>
                    <label className="ah-label" htmlFor={`t${i}-areas`}>Access areas <span className="text-xs font-normal text-fg-subtle">Optional, comma-separated</span></label>
                    <input id={`t${i}-areas`} className="ah-input" value={t.access_text} maxLength={400}
                      onChange={(e) => setType(i, 'access_text', e.target.value)} placeholder="e.g. Main hall, VIP lounge, Networking dinner"
                      aria-invalid={typeErr(i, 'access_areas') ? 'true' : 'false'} />
                    <Err text={typeErr(i, 'access_areas')} />
                    {!typeErr(i, 'access_areas') && <p className="ah-help">Printed on the pass. Empty: “{PASS_CATEGORIES[t.pass_category]?.access || 'General admission'}”.</p>}
                  </div>
                </div>

                <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
                  <div className="min-w-0 flex-1">
                    <label className="ah-label" htmlFor={`t${i}-desc`}>Short note <span className="text-xs font-normal text-fg-subtle">Optional</span></label>
                    <input id={`t${i}-desc`} className="ah-input" value={t.description} maxLength={300}
                      onChange={(e) => setType(i, 'description', e.target.value)} placeholder="Shown under the name on the registration page" />
                  </div>
                  {form.registration_types.length > 1 && (
                    <button type="button" className="ah-btn ah-btn-md ah-btn-ghost self-start text-red-600 sm:self-auto" disabled={locked}
                      title={locked ? 'People have registered with this type. Turn it off instead.' : 'Remove'}
                      onClick={() => set('registration_types', form.registration_types.filter((_, j) => j !== i))}>
                      <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          <div ref={regTypesRef} className="space-y-3">
            {removedErrors.map(([k, v]) => <Err key={k} text={v} />)}
            <Err text={errors.registration_types} />
            {hasActivePaidTypes && payments && !payments.ready && (
              <div className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900 sm:flex-row sm:items-center sm:justify-between">
                <p className="flex items-start gap-2">
                  <IndianRupee className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
                  <span>Paid types need payment settings (UPI ID or Razorpay) configured before saving or publishing.</span>
                </p>
                <button type="button" onClick={() => setPaymentsOpen(true)} className="ah-btn ah-btn-sm ah-btn-secondary shrink-0 self-start sm:self-auto">
                  <IndianRupee className="h-4 w-4" aria-hidden="true" /> Set up payments
                </button>
              </div>
            )}
            {hasPaidTypes && payments?.ready && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface-muted px-3.5 py-2 text-sm text-fg-muted">
                <span className="flex items-center gap-2">
                  <IndianRupee className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
                  <span>
                    {payments.payment_provider === 'RAZORPAY' ? (
                      <>
                        Online payments enabled via <strong className="text-fg">Razorpay</strong> (automatic confirmation)
                        {payments.gst_rate > 0 ? ` · ${payments.gst_rate}% GST` : ' · No GST'}
                      </>
                    ) : (
                      <>
                        UPI payments go to <strong className="text-fg">{payments.payee_name}</strong>{' '}
                        (<span className="font-mono text-fg">{payments.upi_id}</span>)
                        {payments.gst_rate > 0 ? ` · ${payments.gst_rate}% GST` : ' · No GST'}
                      </>
                    )}
                  </span>
                </span>
                <button type="button" onClick={() => setPaymentsOpen(true)} className="text-xs font-semibold text-brand-700 hover:underline">
                  Change
                </button>
              </div>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(KIND).map(([kind, meta]) => (
              <button key={kind} type="button" className="ah-btn ah-btn-md ah-btn-secondary"
                onClick={() => set('registration_types', [...form.registration_types, newType(kind)])}>
                <Plus className="h-4 w-4" aria-hidden="true" /> {meta.label}
              </button>
            ))}
          </div>
        </div>
      </Section>

      <Section icon={Settings2} title="Registration form" hint="Full name is always asked. Choose what else to collect from each person.">
        <div className="divide-y divide-line rounded-xl border border-line">
          {FORM_FIELDS.map(({ key, label }) => {
            const cfg = form.form_fields[key] || { enabled: false, required: false };
            return (
              <div key={key} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <span className="font-medium text-fg">{label}</span>
                <div className="flex items-center gap-5 text-sm text-fg-muted">
                  <label className="inline-flex items-center gap-2">
                    <Toggle checked={cfg.enabled} onChange={(v) => setField(key, { enabled: v })} label={`Ask for ${label}`} /> Ask
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <Toggle checked={cfg.required} disabled={!cfg.enabled} onChange={(v) => setField(key, { required: v })} label={`${label} required`} /> Required
                  </label>
                </div>
              </div>
            );
          })}
        </div>
        <p className="ah-help mt-3">Each person needs a phone number or an email so the organiser can reach them.</p>
      </Section>

      <Section icon={Ticket} title="Pass design" hint="What attendees see on their pass and its PDF, beside your organisation’s logo and colours (set under Pass branding).">
        <div className="space-y-5">
          <div>
            <span className="ah-label">Banner <span className="text-xs font-normal text-fg-subtle">Optional</span></span>
            {banner && <img src={banner} alt="Event banner" className="mb-2 h-32 w-full rounded-xl border border-line object-cover sm:h-40" />}
            <div className="flex flex-wrap gap-2">
              <label className="ah-btn ah-btn-md ah-btn-secondary cursor-pointer">
                <ImagePlus className="h-4 w-4" aria-hidden="true" /> {banner ? 'Replace banner' : 'Upload banner'}
                <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={pickBanner} />
              </label>
              {banner && (
                <button type="button" className="ah-btn ah-btn-md ah-btn-ghost text-red-600" onClick={() => { setBanner(null); setBannerChanged(true); }}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove
                </button>
              )}
            </div>
            <p className="ah-help">A wide image, about 3:1 (e.g. 1800 × 600). It is cropped to fit.</p>
            <Err text={errors.banner_image} />
          </div>
          <div>
            <label htmlFor="ev-instr" className="ah-label">Entry instructions <span className="text-xs font-normal text-fg-subtle">Optional, one per line</span></label>
            <textarea id="ev-instr" className="ah-input h-auto min-h-[5rem] resize-y py-2.5" rows={3} maxLength={800}
              value={form.pass_settings.entry_instructions} onChange={(e) => setPass('entry_instructions', e.target.value)}
              placeholder={'e.g. Gates open at 8:30 AM. Use the Hall 3 entrance.\nBring a photo ID.'} />
            <Err text={errors['pass_settings.entry_instructions']} />
            <p className="ah-help">Shown first. AccessHub adds the standard lines (show the QR, check-in opens 2 hours before).</p>
          </div>
          <div className="flex flex-col gap-2 rounded-xl border border-line bg-surface-muted px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-fg-muted">
              {isEdit ? 'See a sample pass with this design (last saved version).' : 'Save the event to preview its pass.'}
            </p>
            <div className="flex gap-2">
              <select className="ah-input h-9 w-auto text-sm" value={previewCategory} onChange={(e) => setPreviewCategory(e.target.value)}
                aria-label="Preview as" disabled={!isEdit}>
                <option value="">Preview as…</option>
                {Object.entries(PASS_CATEGORIES).map(([key, c]) => <option key={key} value={key}>{c.label}</option>)}
              </select>
              <button type="button" className="ah-btn ah-btn-sm ah-btn-secondary" disabled={!isEdit} onClick={() => setPreviewOpen(true)}>
                <Eye className="h-4 w-4" aria-hidden="true" /> Preview pass
              </button>
            </div>
          </div>
        </div>
      </Section>

      <Section icon={Eye} title="Who can find it">
        <div role="radiogroup" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {[
            ['PUBLIC', Eye, 'Public', 'Listed on the AccessHub events page, and anyone with the link can register.'],
            ['UNLISTED', EyeOff, 'Unlisted', 'Not listed anywhere. Only people you share the link with can register.'],
          ].map(([value, Icon, title, hint]) => (
            <button key={value} type="button" role="radio" aria-checked={form.visibility === value} onClick={() => set('visibility', value)}
              className={`flex items-start gap-3 rounded-xl border p-4 text-left ${form.visibility === value ? 'border-brand-500 bg-brand-50 ring-4 ring-brand-500/10' : 'border-line hover:border-line-strong'}`}>
              <Icon className={`mt-0.5 h-5 w-5 ${form.visibility === value ? 'text-brand-600' : 'text-fg-subtle'}`} aria-hidden="true" />
              <span>
                <span className="block font-semibold text-fg">{title}</span>
                <span className="block text-sm text-fg-muted">{hint}</span>
              </span>
            </button>
          ))}
        </div>
        {isEdit && form.visibility === 'UNLISTED' && status !== 'DRAFT' && (
          <p className="ah-help mt-2">Switching a public event to unlisted gives it a new link; the old link stops working.</p>
        )}
        <label className="mt-5 flex items-center gap-3 text-sm text-fg">
          <Toggle checked={form.allow_attendee_cancellation} onChange={(v) => set('allow_attendee_cancellation', v)} label="Attendees can cancel" />
          Attendees can cancel their own registration from their pass, until the event starts
        </label>
      </Section>

      <div className="ah-glass sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-3"
        style={{ paddingBottom: 'max(0.75rem, env(safe-area-inset-bottom))' }}>
        <button type="button" onClick={onCancel} className="ah-btn ah-btn-md ah-btn-ghost" disabled={saving}>Cancel</button>
        <button type="button" onClick={() => save(false)} className={`ah-btn ah-btn-md flex-1 sm:flex-none ${status === 'DRAFT' ? 'ah-btn-secondary' : 'ah-btn-primary'}`} disabled={saving}>
          {status === 'DRAFT' ? 'Save draft' : 'Save changes'}
        </button>
        {status === 'DRAFT' && (
          <button type="button" onClick={() => save(true)} className="ah-btn ah-btn-md ah-btn-primary flex-1 sm:flex-none" disabled={saving}>Save and publish</button>
        )}
      </div>

      {isEdit && (
        <PassPreviewModal open={previewOpen} onClose={() => setPreviewOpen(false)} title="Sample pass"
          note="Sample details · its QR is not valid"
          load={(format) => eventsService.passPreviewPdf(orgId, eventId, { format, category: previewCategory || undefined })} />
      )}

      <EventPaymentsDrawer
        orgId={orgId}
        open={paymentsOpen}
        onClose={() => setPaymentsOpen(false)}
        onSaved={(updated) => {
          setPayments(updated);
          if (updated?.ready) setErrors((e) => ({ ...e, registration_types: undefined }));
        }}
      />

      <Modal title="Event types" open={catModal} onCancel={() => setCatModal(false)} footer={null}>
        <p className="mb-3 text-sm text-fg-muted">Used to label your events, e.g. Conference or Workshop.</p>
        <ul className="mb-4 max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line">
          {categories.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
              <span className="text-fg">{c.name}</span>
              <button type="button" onClick={() => removeCategory(c)} className="ah-btn ah-btn-sm ah-btn-ghost text-red-600" aria-label={`Remove ${c.name}`}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
        <form onSubmit={(e) => { e.preventDefault(); addCategory(); }} className="flex gap-2">
          <input className="ah-input" value={newCat} onChange={(e) => setNewCat(e.target.value)} maxLength={80} placeholder="New event type" />
          <button type="submit" className="ah-btn ah-btn-md ah-btn-primary" disabled={!newCat.trim()}>Add</button>
        </form>
      </Modal>
    </div>
  );
};

export default EventEditor;
