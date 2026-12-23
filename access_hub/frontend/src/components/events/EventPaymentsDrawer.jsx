/**
 * Organiser payment settings drawer: choose between Free Direct UPI (manual
 * confirmation, ₹0 fee) and Razorpay Gateway (automatic confirmation via UPI QR
 * or Checkout, ₹0 setup & monthly fee), plus GST and attendee instructions.
 */
import React, { useEffect, useState } from 'react';
import { Drawer, QRCode, message } from 'antd';
import { AlertCircle, Check, Copy, Info, ShieldCheck, Smartphone } from 'lucide-react';
import { API_BASE } from '../../services/api';
import { eventsService, apiFieldErrors, apiMessage } from '../../services/eventsService';
import { copyText, fmtMoney, quote } from './eventUtils';
import { useHelpFocus } from '../help/HelpContext';
import { HelpLink } from '../help/HelpButton';

const EMPTY = {
  payment_provider: 'UPI',
  upi_id: '',
  payee_name: '',
  gst_rate: 18,
  gstin: '',
  instructions: '',
  gateway_key_id: '',
  gateway_key_secret: '',
  gateway_webhook_secret: '',
};

const EMPTY_META = {
  gateway_key_secret_set: false,
  gateway_key_secret_mask: '',
  gateway_webhook_secret_set: false,
  gateway_webhook_secret_mask: '',
  env_gateway_ready: false,
  clear_gateway_secret: false,
  clear_gateway_webhook_secret: false,
};

const PROVIDERS = [
  {
    id: 'UPI',
    icon: Smartphone,
    title: 'Direct UPI',
    badge: 'Free · ₹0 gateway fee',
    description: 'Manual verification by organiser. Money goes straight to your UPI ID; confirm each UTR in Registrations.',
  },
  {
    id: 'RAZORPAY',
    icon: ShieldCheck,
    title: 'Razorpay',
    badge: 'Auto-confirm · ₹0 setup & AMC',
    description: 'Instant verification via UPI QR or Razorpay Checkout. Passes are issued automatically as soon as payment succeeds.',
  },
];

const formatSecretBadge = (isSet, mask) => {
  if (!isSet) return null;
  if (!mask) return 'Saved';
  return mask.includes('•') ? `Saved (${mask})` : `Saved (••••${mask})`;
};

const Field = ({ id, label, optional, badge, onClear, cleared, help, error, children }) => (
  <div>
    <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
      <label htmlFor={id} className="ah-label mb-0">
        {label}{optional && <span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>}
      </label>
      <div className="flex items-center gap-2">
        {badge && !cleared && (
          <span className="inline-flex items-center rounded-full border border-green-200 bg-green-50 px-2 py-0.5 text-[0.6875rem] font-semibold text-green-700">
            {badge}
          </span>
        )}
        {cleared && (
          <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[0.6875rem] font-semibold text-amber-800">
            Will clear on save
          </span>
        )}
        {onClear && (
          <button
            type="button"
            onClick={onClear}
            className="text-xs font-semibold text-brand-700 hover:underline"
          >
            {cleared ? 'Undo' : 'Clear'}
          </button>
        )}
      </div>
    </div>
    {children}
    {error ? (
      <p className="ah-error flex items-center gap-1" role="alert"><AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />{error}</p>
    ) : help && <p className="ah-help">{help}</p>}
  </div>
);

const EventPaymentsDrawer = ({ orgId, open, onClose, onSaved }) => {
  useHelpFocus('events.payments', open);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [form, setForm] = useState(EMPTY);
  const [meta, setMeta] = useState(EMPTY_META);
  const [copiedWebhook, setCopiedWebhook] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setErrors({});
    eventsService.paymentSettings(orgId)
      .then((res) => {
        const d = res.data || {};
        setForm({
          payment_provider: d.payment_provider || 'UPI',
          upi_id: d.upi_id || '',
          payee_name: d.payee_name || '',
          gst_rate: d.gst_rate ?? 18,
          gstin: d.gstin || '',
          instructions: d.instructions || '',
          gateway_key_id: d.gateway_key_id || '',
          gateway_key_secret: '',
          gateway_webhook_secret: '',
        });
        setMeta({
          gateway_key_secret_set: Boolean(d.gateway_key_secret_set),
          gateway_key_secret_mask: d.gateway_key_secret_mask || '',
          gateway_webhook_secret_set: Boolean(d.gateway_webhook_secret_set),
          gateway_webhook_secret_mask: d.gateway_webhook_secret_mask || '',
          env_gateway_ready: Boolean(d.env_gateway_ready),
          clear_gateway_secret: false,
          clear_gateway_webhook_secret: false,
        });
      })
      .catch((err) => message.error(apiMessage(err, 'Could not load payment settings')))
      .finally(() => setLoading(false));
  }, [open, orgId]);

  const set = (key, value) => {
    setForm((f) => ({ ...f, [key]: value }));
    if (errors[key]) setErrors((e) => ({ ...e, [key]: undefined }));
  };

  const save = async () => {
    setSaving(true);
    setErrors({});
    try {
      const payload = {
        payment_provider: form.payment_provider,
        upi_id: form.upi_id.trim(),
        payee_name: form.payee_name,
        gst_rate: form.gst_rate === '' ? 0 : form.gst_rate,
        gstin: form.gstin.trim().toUpperCase(),
        instructions: form.instructions,
        gateway_key_id: form.gateway_key_id.trim(),
      };
      if (meta.clear_gateway_secret) {
        payload.clear_gateway_secret = true;
      } else if (form.gateway_key_secret.trim()) {
        payload.gateway_key_secret = form.gateway_key_secret.trim();
      }
      if (meta.clear_gateway_webhook_secret) {
        payload.clear_gateway_webhook_secret = true;
      } else if (form.gateway_webhook_secret.trim()) {
        payload.gateway_webhook_secret = form.gateway_webhook_secret.trim();
      }
      const res = await eventsService.updatePaymentSettings(orgId, payload);
      message.success('Payment settings saved');
      onSaved?.(res.data);
      onClose();
    } catch (err) {
      const fieldErrors = apiFieldErrors(err);
      setErrors(fieldErrors);
      message.error(Object.keys(fieldErrors).length ? 'Please fix the highlighted fields' : apiMessage(err, 'Could not save'));
    } finally {
      setSaving(false);
    }
  };

  const isRazorpay = form.payment_provider === 'RAZORPAY';
  const example = quote(1000, 1, form.gst_rate);
  const sampleLink = !isRazorpay && form.upi_id.includes('@')
    ? `upi://pay?pa=${encodeURIComponent(form.upi_id.trim())}&pn=${encodeURIComponent(form.payee_name || '')}&am=1.00&cu=INR&tn=${encodeURIComponent('AccessHub test')}`
    : null;
  const webhookOrigin = API_BASE || (typeof window !== 'undefined' ? window.location.origin : '');
  const webhookUrl = `${webhookOrigin}/api/v2/public/webhooks/razorpay`;

  const copyWebhook = async () => {
    if (await copyText(webhookUrl)) {
      setCopiedWebhook(true);
      message.success('Webhook URL copied');
      setTimeout(() => setCopiedWebhook(false), 1500);
    }
  };

  const keySecretBadge = formatSecretBadge(meta.gateway_key_secret_set, meta.gateway_key_secret_mask);
  const webhookSecretBadge = formatSecretBadge(meta.gateway_webhook_secret_set, meta.gateway_webhook_secret_mask);

  return (
    <Drawer open={open} onClose={onClose} width={Math.min(500, window.innerWidth)} title={<span className="inline-flex items-center gap-2">Payments<HelpLink /></span>} destroyOnHidden
      footer={(
        <div className="flex justify-end gap-2">
          <button type="button" className="ah-btn ah-btn-md ah-btn-ghost" onClick={onClose} disabled={saving}>Cancel</button>
          <button type="button" className="ah-btn ah-btn-md ah-btn-primary" onClick={save} disabled={saving || loading}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}>
      {loading ? <div className="space-y-3">{[1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-20" />)}</div> : (
        <div className="space-y-5">
          <fieldset>
            <legend className="ah-label mb-2">Payment method / gateway</legend>
            <div role="radiogroup" aria-label="Payment method / gateway" className="space-y-2.5">
              {PROVIDERS.map((p) => {
                const Icon = p.icon;
                const selected = form.payment_provider === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    onClick={() => set('payment_provider', p.id)}
                    className={`flex w-full items-start gap-3 rounded-xl border p-3.5 text-left transition-all focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/25 ${
                      selected
                        ? 'border-brand-500 bg-brand-50 ring-4 ring-brand-500/10'
                        : 'border-line bg-surface hover:border-line-strong'
                    }`}
                  >
                    <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${selected ? 'bg-brand-600 text-white' : 'bg-surface-muted text-fg-muted'}`}>
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center justify-between gap-2">
                        <span className={`text-sm font-semibold ${selected ? 'text-brand-700' : 'text-fg'}`}>{p.title}</span>
                        <span className="rounded-full bg-surface px-2 py-0.5 text-[0.6875rem] font-semibold text-fg-muted ring-1 ring-inset ring-line">
                          {p.badge}
                        </span>
                      </span>
                      <span className="mt-1 block text-xs leading-relaxed text-fg-muted">{p.description}</span>
                    </span>
                  </button>
                );
              })}
            </div>
            {errors.payment_provider && (
              <p className="ah-error mt-1 flex items-center gap-1" role="alert">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />{errors.payment_provider}
              </p>
            )}
          </fieldset>

          {!isRazorpay ? (
            <>
              <Field id="pay-upi" label="UPI ID" error={errors.upi_id}
                help="Use a business UPI ID (bank, PhonePe / Paytm / Google Pay for Business): some apps limit payments to personal IDs. Leave empty to stop taking payments.">
                <input id="pay-upi" className="ah-input font-mono" value={form.upi_id} maxLength={100} placeholder="conference@okaxis"
                  autoComplete="off" spellCheck={false} onChange={(e) => set('upi_id', e.target.value)} aria-invalid={errors.upi_id ? 'true' : 'false'} />
              </Field>

              <Field id="pay-name" label="Payee name" error={errors.payee_name}
                help="The name on this UPI account, shown in the attendee’s UPI app.">
                <input id="pay-name" className="ah-input" value={form.payee_name} maxLength={100} placeholder="e.g. AI Security Foundation"
                  onChange={(e) => set('payee_name', e.target.value)} aria-invalid={errors.payee_name ? 'true' : 'false'} />
              </Field>
            </>
          ) : (
            <div className="space-y-4">
              {meta.env_gateway_ready && (
                <p className="flex items-start gap-2 rounded-xl border border-brand-200 bg-brand-50/70 px-3 py-2.5 text-xs leading-relaxed text-brand-900">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
                  <span>
                    Server <code className="font-mono font-semibold">.env</code> Razorpay fallback credentials are configured.
                    Leave Key ID and Key Secret blank to use the platform keys, or enter your organisation’s own Razorpay keys below.
                  </span>
                </p>
              )}

              <Field id="rzp-key-id" label="Razorpay Key ID" optional={meta.env_gateway_ready} error={errors.gateway_key_id}
                help="Found in Razorpay Dashboard → Account & Settings → API Keys (starts with rzp_test_ or rzp_live_).">
                <input id="rzp-key-id" className="ah-input font-mono" value={form.gateway_key_id} maxLength={120}
                  placeholder="rzp_test_... or rzp_live_..." autoComplete="off" spellCheck={false}
                  onChange={(e) => set('gateway_key_id', e.target.value)} aria-invalid={errors.gateway_key_id ? 'true' : 'false'} />
              </Field>

              <Field id="rzp-key-secret" label="Razorpay Key Secret" optional={meta.gateway_key_secret_set || meta.env_gateway_ready}
                badge={keySecretBadge}
                cleared={meta.clear_gateway_secret}
                onClear={meta.gateway_key_secret_set ? () => {
                  setMeta((m) => ({ ...m, clear_gateway_secret: !m.clear_gateway_secret }));
                  set('gateway_key_secret', '');
                } : undefined}
                error={errors.gateway_key_secret}
                help={meta.gateway_key_secret_set && !meta.clear_gateway_secret ? 'Leave blank to keep your existing Key Secret.' : 'Stored securely on the server and never sent to attendees.'}>
                <input id="rzp-key-secret" type="password" className="ah-input font-mono" value={form.gateway_key_secret} maxLength={255}
                  placeholder={meta.gateway_key_secret_set && !meta.clear_gateway_secret ? 'Leave blank to keep saved secret' : 'Enter Razorpay Key Secret'}
                  autoComplete="new-password"
                  onChange={(e) => {
                    set('gateway_key_secret', e.target.value);
                    if (e.target.value && meta.clear_gateway_secret) {
                      setMeta((m) => ({ ...m, clear_gateway_secret: false }));
                    }
                  }}
                  aria-invalid={errors.gateway_key_secret ? 'true' : 'false'} />
              </Field>

              <Field id="rzp-webhook-secret" label="Webhook Secret" optional badge={webhookSecretBadge}
                cleared={meta.clear_gateway_webhook_secret}
                onClear={meta.gateway_webhook_secret_set ? () => {
                  setMeta((m) => ({ ...m, clear_gateway_webhook_secret: !m.clear_gateway_webhook_secret }));
                  set('gateway_webhook_secret', '');
                } : undefined}
                error={errors.gateway_webhook_secret}
                help="Optional. Enables instant background confirmation via Razorpay webhooks even if the attendee closes their browser.">
                <input id="rzp-webhook-secret" type="password" className="ah-input font-mono" value={form.gateway_webhook_secret} maxLength={255}
                  placeholder={meta.gateway_webhook_secret_set && !meta.clear_gateway_webhook_secret ? 'Leave blank to keep saved secret' : 'Optional Razorpay webhook secret'}
                  autoComplete="new-password"
                  onChange={(e) => {
                    set('gateway_webhook_secret', e.target.value);
                    if (e.target.value && meta.clear_gateway_webhook_secret) {
                      setMeta((m) => ({ ...m, clear_gateway_webhook_secret: false }));
                    }
                  }}
                  aria-invalid={errors.gateway_webhook_secret ? 'true' : 'false'} />
              </Field>

              <div className="rounded-xl border border-line bg-surface-muted/60 p-3">
                <p className="text-xs font-semibold text-fg">Webhook URL</p>
                <p className="mt-0.5 text-xs text-fg-subtle">Add this in Razorpay Dashboard → Webhooks for <code className="font-mono">payment.captured</code> & <code className="font-mono">order.paid</code>.</p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5">
                  <span className="min-w-0 flex-1 break-all font-mono text-xs text-fg">{webhookUrl}</span>
                  <button type="button" onClick={copyWebhook} className="ah-btn ah-btn-sm ah-btn-ghost shrink-0" aria-label="Copy Webhook URL">
                    {copiedWebhook ? <Check className="h-4 w-4 text-green-600" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
                  </button>
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-[10.5rem_minmax(0,1fr)]">
            <Field id="pay-gst" label="GST %" error={errors.gst_rate}>
              <input id="pay-gst" type="number" min="0" max="28" step="0.01" className="ah-input" value={form.gst_rate}
                onChange={(e) => set('gst_rate', e.target.value)} aria-invalid={errors.gst_rate ? 'true' : 'false'} />
              <div className="mt-1.5 flex flex-wrap gap-1.5" role="group" aria-label="Quick GST slabs">
                {[0, 5, 12, 18].map((rate) => {
                  const active = form.gst_rate !== '' && Number(form.gst_rate) === rate;
                  return (
                    <button
                      key={rate}
                      type="button"
                      onClick={() => set('gst_rate', rate)}
                      className={`rounded-lg border px-2 py-0.5 text-xs font-semibold transition-colors ${
                        active
                          ? 'border-brand-500 bg-brand-50 text-brand-700'
                          : 'border-line bg-surface text-fg-muted hover:border-line-strong hover:text-fg'
                      }`}
                    >
                      {rate}%
                    </button>
                  );
                })}
              </div>
            </Field>
            <Field id="pay-gstin" label="GSTIN" optional={!(Number(form.gst_rate) > 0)} error={errors.gstin}>
              <input id="pay-gstin" className="ah-input font-mono uppercase" value={form.gstin} maxLength={15} placeholder="36AABCS1429B1ZB"
                spellCheck={false} onChange={(e) => set('gstin', e.target.value)} aria-invalid={errors.gstin ? 'true' : 'false'} />
            </Field>
          </div>
          <p className="-mt-2 flex items-start gap-2 rounded-xl bg-surface-muted px-3 py-2 text-sm text-fg-muted">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
            <span>
              GST is added on top of each ticket price: a {fmtMoney(1000)} ticket costs{' '}
              <strong className="text-fg">{fmtMoney(example.total)}</strong>
              {example.tax > 0 ? ` (${fmtMoney(1000)} + ${fmtMoney(example.tax)} GST)` : ' (no GST)'}. Set 0 if your organisation doesn’t charge GST.
            </span>
          </p>

          <Field id="pay-note" label="Note for attendees" optional error={errors.instructions}
            help="Shown on the payment step, e.g. your refund policy or who to call about payments.">
            <textarea id="pay-note" className="ah-input h-auto min-h-[4.5rem] resize-y py-2.5" rows={3} maxLength={1000}
              value={form.instructions} onChange={(e) => set('instructions', e.target.value)}
              placeholder="e.g. Fees are non-refundable. Payment questions: +91 98765 43210" />
          </Field>

          {sampleLink && (
            <div className="flex items-center gap-4 rounded-xl border border-line p-3">
              <div className="shrink-0 rounded-lg bg-white p-1.5"><QRCode value={sampleLink} size={96} bordered={false} /></div>
              <p className="text-sm text-fg-muted">
                <span className="block font-semibold text-fg">Try it before you publish</span>
                Scan this with any UPI app: it should show <strong>{form.payee_name || 'your payee name'}</strong> and ₹1. You don’t need to pay.
              </p>
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
};

export default EventPaymentsDrawer;
