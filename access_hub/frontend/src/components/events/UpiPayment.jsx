/**
 * The attendee's payment step for a paid registration type: pay by UPI to the
 * organisation's own UPI ID (QR code, or the UPI app on a phone), then send the
 * 12-digit UPI reference so the organiser can find the money. The QR pass is
 * issued once the organiser confirms it.
 *
 * PaymentReceipt shows the amounts once paid (fee, GST, reference).
 */
import React, { useState } from 'react';
import { QRCode, message } from 'antd';
import { AlertTriangle, Check, CheckCircle2, Clock, Copy, Smartphone } from 'lucide-react';
import { publicEventsService, apiFieldErrors, apiMessage } from '../../services/eventsService';
import { copyText, fmtMoney, fmtUtc } from './eventUtils';

const isPhone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || '');

const Amounts = ({ payment, className = '' }) => (
  <dl className={`space-y-1 text-sm ${className}`}>
    <div className="flex justify-between gap-3 text-fg-muted">
      <dt>{fmtMoney(payment.unit_price)} × {payment.participant_count} {payment.participant_count === 1 ? 'person' : 'people'}</dt>
      <dd className="tabular">{fmtMoney(payment.fee)}</dd>
    </div>
    {payment.tax > 0 && (
      <div className="flex justify-between gap-3 text-fg-muted">
        <dt>GST {payment.tax_rate}%</dt>
        <dd className="tabular">{fmtMoney(payment.tax)}</dd>
      </div>
    )}
    <div className="flex justify-between gap-3 border-t border-line pt-1 font-semibold text-fg">
      <dt>Total</dt>
      <dd className="tabular">{fmtMoney(payment.total)}</dd>
    </div>
  </dl>
);

const CopyValue = ({ label, value }) => {
  const [done, setDone] = useState(false);
  const copy = async () => {
    if (await copyText(value)) {
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    }
  };
  return (
    <div className="flex items-center justify-between gap-2 rounded-lg bg-surface-muted px-3 py-2">
      <span className="min-w-0">
        <span className="block text-xs text-fg-subtle">{label}</span>
        <span className="block break-all font-mono text-sm font-semibold text-fg">{value}</span>
      </span>
      <button type="button" onClick={copy} className="ah-btn ah-btn-sm ah-btn-ghost shrink-0" aria-label={`Copy ${label}`}>
        {done ? <Check className="h-4 w-4 text-green-600" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
      </button>
    </div>
  );
};

export const PaymentReceipt = ({ payment }) => {
  if (!payment || !['PAID', 'WAIVED'].includes(payment.status)) return null;
  return (
    <div className="ah-card p-4 sm:p-5">
      <h2 className="flex items-center gap-2 font-semibold text-fg">
        <CheckCircle2 className="h-5 w-5 text-green-600" aria-hidden="true" />
        {payment.status === 'PAID' ? 'Payment received' : 'Free of charge'}
      </h2>
      {payment.status === 'PAID' && (
        <>
          <Amounts payment={payment} className="mt-3" />
          <p className="mt-3 text-xs text-fg-subtle">
            {[
              payment.method === 'UPI' ? 'Paid by UPI' : 'Paid to the organiser',
              payment.reference && `Ref. ${payment.reference}`,
              payment.verified_at && `confirmed ${fmtUtc(payment.verified_at)}`,
              payment.payee_name && `to ${payment.payee_name}`,
              payment.gstin && `GSTIN ${payment.gstin}`,
            ].filter(Boolean).join(' · ')}
          </p>
        </>
      )}
    </div>
  );
};

const UpiPayment = ({ token, pass, onUpdated }) => {
  const payment = pass.payment;
  const [reference, setReference] = useState('');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState(false);
  const upi = payment.upi;

  const send = async (e) => {
    e.preventDefault();
    const value = reference.replace(/[\s-]/g, '');
    if (!/^\d{12}$/.test(value)) {
      setError('Enter the 12-digit UPI reference number (UTR) from your UPI app');
      return;
    }
    setSending(true);
    setError('');
    try {
      const res = await publicEventsService.submitPayment(token, value);
      onUpdated(res.data);
      setEditing(false);
      setReference('');
      message.success('Sent. The organiser will confirm your payment.');
    } catch (err) {
      const fields = apiFieldErrors(err);
      setError(fields.reference || apiMessage(err, 'Could not send. Please try again.'));
    } finally {
      setSending(false);
    }
  };

  const referenceForm = (
    <form onSubmit={send} noValidate className="space-y-2">
      <label htmlFor="upi-ref" className="ah-label">UPI reference number (UTR)</label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input id="upi-ref" className="ah-input font-mono tracking-wider sm:flex-1" inputMode="numeric" autoComplete="off"
          maxLength={16} placeholder="12 digits, e.g. 412345678901" value={reference}
          onChange={(e) => { setReference(e.target.value.replace(/[^\d\s-]/g, '')); setError(''); }}
          aria-invalid={error ? 'true' : 'false'} />
        <button type="submit" className="ah-btn ah-btn-md ah-btn-primary" disabled={sending}>
          {sending ? 'Sending…' : 'I’ve paid: send'}
        </button>
      </div>
      {error ? (
        <p className="ah-error flex items-center gap-1" role="alert"><AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />{error}</p>
      ) : (
        <p className="ah-help">After paying, open the payment in your UPI app: it’s shown as “UPI Ref. No.”, “UTR” or “UPI transaction ID”.</p>
      )}
    </form>
  );

  if (payment.status === 'SUBMITTED') {
    return (
      <div className="ah-card space-y-4 p-4 sm:p-6">
        <div className="flex items-start gap-3">
          <Clock className="mt-0.5 h-6 w-6 shrink-0 text-blue-600" aria-hidden="true" />
          <div>
            <h2 className="font-display text-lg font-bold text-fg">Payment sent for checking</h2>
            <p className="text-sm text-fg-muted">
              The organiser will match your UPI reference <span className="font-mono font-semibold text-fg">{payment.reference}</span> with
              the money received and confirm it. Your QR pass appears on this page then: keep the link.
            </p>
          </div>
        </div>
        <Amounts payment={payment} />
        {editing ? referenceForm : (
          <button type="button" className="text-sm font-semibold text-brand-700 hover:underline" onClick={() => setEditing(true)}>
            Typed the wrong number? Correct it
          </button>
        )}
      </div>
    );
  }

  // DUE: pay, then send the reference
  return (
    <div className="ah-card space-y-5 p-4 sm:p-6">
      <div>
        <h2 className="font-display text-lg font-bold text-fg">Pay {fmtMoney(payment.total)} by UPI</h2>
        <p className="text-sm text-fg-muted">
          Your place is held{payment.due_at ? ` until ${fmtUtc(payment.due_at)}` : ''}. Pay, then send the UPI reference number below.
        </p>
      </div>

      {payment.note && (
        <p className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span><strong>The organiser couldn’t find your payment:</strong> {payment.note} Check the number in your UPI app and send it again.</span>
        </p>
      )}

      <Amounts payment={payment} />

      {upi ? (
        <>
          <div className="grid items-center gap-4 sm:grid-cols-[auto_minmax(0,1fr)]">
            <div className="mx-auto rounded-2xl border border-line bg-white p-3">
              <QRCode value={upi.link} size={184} bordered={false} errorLevel="M" />
            </div>
            <div className="space-y-2">
              <p className="text-sm font-semibold text-fg">1. Scan with any UPI app</p>
              <p className="text-sm text-fg-muted">
                Google Pay, PhonePe, Paytm, BHIM or your bank’s app. The amount and a note with your registration number are filled in.
              </p>
              {isPhone() && (
                <a href={upi.link} className="ah-btn ah-btn-md ah-btn-primary w-full sm:w-auto">
                  <Smartphone className="h-4 w-4" aria-hidden="true" /> Pay with a UPI app
                </a>
              )}
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <CopyValue label={`Or pay to UPI ID · ${upi.payee_name}`} value={upi.upi_id} />
            <CopyValue label="Add this note" value={upi.note} />
          </div>
          {payment.over_upi_limit && (
            <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
              UPI apps usually allow up to ₹1,00,000 in one payment. For a larger amount, contact the organiser to pay by bank transfer.
            </p>
          )}
          <div className="border-t border-line pt-4">
            <p className="mb-2 text-sm font-semibold text-fg">2. Send the UPI reference number</p>
            {referenceForm}
          </div>
          {payment.instructions && <p className="whitespace-pre-line text-xs text-fg-subtle">{payment.instructions}</p>}
        </>
      ) : (
        <p className="ah-callout text-sm">Online payment isn’t available right now. Please contact the organiser.</p>
      )}
    </div>
  );
};

export default UpiPayment;
