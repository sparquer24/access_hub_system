/**
 * Where the organisation's attendees pay: its own UPI ID (money goes straight
 * to it, no gateway and no fees), the name shown in their UPI app, and the GST
 * added on top of ticket prices. Every paid registration is then confirmed by
 * the organiser against their bank or UPI app, from the Registrations tab.
 */
import React, { useEffect, useState } from 'react';
import { Drawer, QRCode, message } from 'antd';
import { AlertCircle, Info } from 'lucide-react';
import { eventsService, apiFieldErrors, apiMessage } from '../../services/eventsService';
import { fmtMoney, quote } from './eventUtils';

const EMPTY = { upi_id: '', payee_name: '', gst_rate: 18, gstin: '', instructions: '' };

const Field = ({ id, label, optional, help, error, children }) => (
  <div>
    <label htmlFor={id} className="ah-label">
      {label}{optional && <span className="ml-1.5 text-xs font-normal text-fg-subtle">Optional</span>}
    </label>
    {children}
    {error ? (
      <p className="ah-error flex items-center gap-1" role="alert"><AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />{error}</p>
    ) : help && <p className="ah-help">{help}</p>}
  </div>
);

const EventPaymentsDrawer = ({ orgId, open, onClose }) => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [form, setForm] = useState(EMPTY);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setErrors({});
    eventsService.paymentSettings(orgId)
      .then((res) => {
        const d = res.data;
        setForm({
          upi_id: d.upi_id || '', payee_name: d.payee_name || '', gst_rate: d.gst_rate ?? 18,
          gstin: d.gstin || '', instructions: d.instructions || '',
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
      await eventsService.updatePaymentSettings(orgId, {
        ...form,
        upi_id: form.upi_id.trim(),
        gstin: form.gstin.trim().toUpperCase(),
        gst_rate: form.gst_rate === '' ? 0 : form.gst_rate,
      });
      message.success('Payment settings saved');
      onClose();
    } catch (err) {
      const fieldErrors = apiFieldErrors(err);
      setErrors(fieldErrors);
      message.error(Object.keys(fieldErrors).length ? 'Please fix the highlighted fields' : apiMessage(err, 'Could not save'));
    } finally {
      setSaving(false);
    }
  };

  const example = quote(1000, 1, form.gst_rate);
  const sampleLink = form.upi_id.includes('@')
    ? `upi://pay?pa=${encodeURIComponent(form.upi_id.trim())}&pn=${encodeURIComponent(form.payee_name || '')}&am=1.00&cu=INR&tn=${encodeURIComponent('AccessHub test')}`
    : null;

  return (
    <Drawer open={open} onClose={onClose} width={Math.min(480, window.innerWidth)} title="Payments" destroyOnHidden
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
          <p className="text-sm text-fg-muted">
            Attendees of paid registration types pay by UPI, straight to this UPI ID. No payment gateway is used,
            so there are no fees. You confirm each payment yourself (Registrations → Payment to check) and the
            QR pass is issued then.
          </p>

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

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-[8rem_minmax(0,1fr)]">
            <Field id="pay-gst" label="GST %" error={errors.gst_rate}>
              <input id="pay-gst" type="number" min="0" max="28" step="0.01" className="ah-input" value={form.gst_rate}
                onChange={(e) => set('gst_rate', e.target.value)} aria-invalid={errors.gst_rate ? 'true' : 'false'} />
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
