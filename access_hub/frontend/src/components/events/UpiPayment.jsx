/**
 * The attendee's payment step for a paid registration type: pay by UPI to the
 * organisation's own UPI ID (QR code, or the UPI app on a phone), then send the
 * 12-digit UPI reference so the organiser can find the money. The QR pass is
 * issued once the organiser confirms it.
 *
 * PaymentReceipt shows the amounts once paid (fee, GST, reference).
 */
import React, { useEffect, useRef, useState } from 'react';
import { QRCode, message } from 'antd';
import {
  AlertTriangle, Check, CheckCircle2, Clock, Copy, Download, Info, RefreshCw, Smartphone,
} from 'lucide-react';
import { publicEventsService, apiFieldErrors, apiMessage } from '../../services/eventsService';
import { awaitingPayment, copyText, fmtMoney, fmtUtc } from './eventUtils';
import { Amounts, HoldCountdownBadge, RefundNotice } from './PaymentParts';
import RazorpayPayment from './RazorpayPayment';

const isPhone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || '');

const CopyValue = ({ label, value, displayValue, copyLabel }) => {
  const [done, setDone] = useState(false);
  const copy = async () => {
    if (await copyText(String(value))) {
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    }
  };
  return (
    <div className="flex items-center justify-between gap-2 rounded-lg bg-surface-muted px-3 py-2">
      <span className="min-w-0">
        <span className="block text-xs text-fg-subtle">{label}</span>
        <span className="block break-all font-mono text-sm font-semibold text-fg">{displayValue ?? value}</span>
      </span>
      <button type="button" onClick={copy} className="ah-btn ah-btn-sm ah-btn-ghost shrink-0" aria-label={`Copy ${copyLabel || label}`}>
        {done ? <Check className="h-4 w-4 text-green-600" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
      </button>
    </div>
  );
};

export const PaymentReceipt = ({ payment, status }) => {
  if (!payment) return null;
  if (awaitingPayment(status, payment.status)) return null; // the payment step shows it
  if (!['PAID', 'WAIVED'].includes(payment.status)) {
    // A closed registration can still have an online payment being refunded
    return payment.refunds?.length ? <RefundNotice payment={payment} /> : null;
  }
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
              payment.method === 'RAZORPAY'
                ? 'Paid online (Razorpay)'
                : payment.method === 'UPI'
                  ? 'Paid by UPI'
                  : 'Paid to the organiser',
              payment.reference && `Ref. ${payment.reference}`,
              payment.verified_at && `confirmed ${fmtUtc(payment.verified_at)}`,
              payment.payee_name && `to ${payment.payee_name}`,
              payment.gstin && `GSTIN ${payment.gstin}`,
            ].filter(Boolean).join(' · ')}
          </p>
        </>
      )}
      {payment.refunds?.length > 0 && <div className="mt-3"><RefundNotice payment={payment} /></div>}
    </div>
  );
};

const DirectUpiPayment = ({ token, pass, onUpdated, checking: checkingProp, onCheckStatus }) => {
  const payment = pass.payment;
  const [reference, setReference] = useState('');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState(false);
  const [localChecking, setLocalChecking] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const qrWrapRef = useRef(null);
  const expiredDueRef = useRef(null);
  const upi = payment.upi;

  const checking = checkingProp ?? localChecking;

  const handleCheckStatus = async () => {
    if (onCheckStatus) {
      await onCheckStatus();
      return;
    }
    setLocalChecking(true);
    try {
      const res = await publicEventsService.pass(token);
      const next = { ...res.data, pass_token: res.data.pass_token || token };
      onUpdated?.(next);
      if (next.status === 'CONFIRMED' || next.payment?.status === 'PAID') {
        message.success('Payment confirmed! Your event pass is ready.');
      } else {
        message.info('Still waiting for the organiser to confirm your payment.');
      }
    } catch (err) {
      message.error(apiMessage(err, 'Could not check payment status right now'));
    } finally {
      setLocalChecking(false);
    }
  };

  // Live hold countdown while DUE
  const dueMs = payment.status === 'DUE' && payment.due_at ? new Date(payment.due_at).getTime() : null;
  const remainingMs = dueMs !== null && Number.isFinite(dueMs) ? dueMs - now : null;

  useEffect(() => {
    if (payment.status !== 'DUE' || !payment.due_at) return undefined;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [payment.status, payment.due_at]);

  // When the hold expires, refresh the pass once cleanly
  useEffect(() => {
    if (remainingMs === null || remainingMs > 0 || !token) return;
    if (expiredDueRef.current === payment.due_at) return;
    expiredDueRef.current = payment.due_at;
    publicEventsService.pass(token)
      .then((res) => onUpdated?.({ ...res.data, pass_token: res.data.pass_token || token }))
      .catch(() => {});
  }, [remainingMs, payment.due_at, token, onUpdated]);

  const downloadQr = () => {
    const wrap = qrWrapRef.current;
    if (!wrap) return;
    const fileName = `upi-payment-${pass.registration_number || 'qr'}.png`;
    const canvas = wrap.querySelector('canvas');
    if (canvas && typeof canvas.toDataURL === 'function') {
      const url = canvas.toDataURL('image/png');
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      message.success('QR code downloaded');
      return;
    }
    const svg = wrap.querySelector('svg');
    if (svg) {
      const xml = new XMLSerializer().serializeToString(svg);
      const blob = new Blob([xml], { type: 'image/svg+xml;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName.replace(/\.png$/, '.svg');
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      message.success('QR code downloaded');
    }
  };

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
      onUpdated({ ...res.data, pass_token: res.data.pass_token || token });
      setEditing(false);
      setReference('');
      message.success('Sent. The organiser will confirm your payment.');
    } catch (err) {
      if (err?.response?.status === 409 && token) {
        publicEventsService.pass(token)
          .then((res) => onUpdated?.({ ...res.data, pass_token: res.data.pass_token || token }))
          .catch(() => {});
      }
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
        {editing && (
          <button
            type="button"
            className="ah-btn ah-btn-md ah-btn-ghost"
            disabled={sending}
            onClick={() => { setEditing(false); setReference(''); setError(''); }}
          >
            Cancel
          </button>
        )}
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
              the money received and confirm it. Your QR pass appears automatically once confirmed.
            </p>
          </div>
        </div>
        <Amounts payment={payment} />
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="ah-btn ah-btn-md ah-btn-secondary"
            onClick={handleCheckStatus}
            disabled={checking}
          >
            <RefreshCw className={`h-4 w-4 ${checking ? 'animate-spin' : ''}`} aria-hidden="true" />
            {checking ? 'Checking…' : 'Check confirmation status'}
          </button>
          {!editing && (
            <button type="button" className="text-sm font-semibold text-brand-700 hover:underline" onClick={() => setEditing(true)}>
              Typed the wrong number? Correct it
            </button>
          )}
        </div>
        {editing && referenceForm}
      </div>
    );
  }

  // DUE: pay, then send the reference
  const lowTimeWarning = remainingMs !== null && remainingMs > 0 && remainingMs < 30 * 60 * 1000;
  const query = upi?.link && upi.link.includes('?') ? upi.link.slice(upi.link.indexOf('?') + 1) : '';
  const phone = isPhone();

  return (
    <div className="ah-card space-y-5 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-display text-lg font-bold text-fg">Pay {fmtMoney(payment.total)} by UPI</h2>
          <p className="text-sm text-fg-muted">
            Your place is held{payment.due_at ? ` until ${fmtUtc(payment.due_at)}` : ''}. Pay, then send the UPI reference number below.
          </p>
        </div>
        <HoldCountdownBadge remainingMs={remainingMs} lowTimeWarning={lowTimeWarning} />
      </div>

      {lowTimeWarning && (
        <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800" role="status">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Less than 30 minutes left on your registration hold. Complete your payment and submit the UTR before it expires.</span>
        </p>
      )}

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
            <div className="mx-auto flex flex-col items-center gap-2">
              <div ref={qrWrapRef} className="rounded-2xl border border-line bg-white p-3.5 shadow-xs">
                <QRCode value={upi.link} size={196} bordered={false} errorLevel="M" />
              </div>
              <button type="button" onClick={downloadQr} className="ah-btn ah-btn-sm ah-btn-secondary w-full">
                <Download className="h-4 w-4" aria-hidden="true" /> Download QR
              </button>
            </div>
            <div className="space-y-2.5">
              <p className="text-sm font-semibold text-fg">1. Scan with any UPI app</p>
              <p className="text-sm text-fg-muted">
                GPay, PhonePe, Paytm, BHIM, or any UPI app. The amount and a note with your registration number are filled in.
              </p>
              <p className="flex items-start gap-2 rounded-xl border border-brand-200 bg-brand-50/70 px-3 py-2 text-xs font-medium text-brand-900">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-600" aria-hidden="true" />
                <span>After paying in your UPI app, enter the 12-digit UTR below so the organiser can confirm it.</span>
              </p>
              {phone && (
                <div className="space-y-2 pt-1">
                  <a href={upi.link} className="ah-btn ah-btn-md ah-btn-primary w-full sm:w-auto">
                    <Smartphone className="h-4 w-4" aria-hidden="true" /> Pay with a UPI app
                  </a>
                  {query && (
                    <div className="flex flex-wrap gap-2">
                      <a href={`tez://upi/pay?${query}`} className="ah-btn ah-btn-sm ah-btn-secondary">Google Pay</a>
                      <a href={`phonepe://pay?${query}`} className="ah-btn ah-btn-sm ah-btn-secondary">PhonePe</a>
                      <a href={`paytmmp://pay?${query}`} className="ah-btn ah-btn-sm ah-btn-secondary">Paytm</a>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <CopyValue label="Amount" copyLabel="Amount" displayValue={fmtMoney(payment.total)} value={String(payment.total)} />
            <CopyValue label={`Pay to UPI ID · ${upi.payee_name}`} copyLabel="UPI ID" value={upi.upi_id} />
            <CopyValue label="Payment Note" copyLabel="Payment Note" value={upi.note} />
          </div>
          {payment.over_upi_limit && (
            <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
              UPI apps usually allow up to ₹1,00,000 in one payment. For a larger amount, contact the organiser to pay by bank transfer.
            </p>
          )}
          <div className="border-t border-line pt-4 space-y-3">
            <p className="text-sm font-semibold text-fg">2. Send the UPI reference number</p>
            {referenceForm}
            <button
              type="button"
              className="ah-btn ah-btn-sm ah-btn-ghost"
              onClick={handleCheckStatus}
              disabled={checking}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${checking ? 'animate-spin' : ''}`} aria-hidden="true" />
              {checking ? 'Checking…' : 'Check confirmation status'}
            </button>
          </div>
          {payment.instructions && <p className="whitespace-pre-line text-xs text-fg-subtle">{payment.instructions}</p>}
        </>
      ) : (
        <p className="ah-callout text-sm">Online payment isn’t available right now. Please contact the organiser.</p>
      )}
    </div>
  );
};

const UpiPayment = (props) => {
  if (props.pass?.payment?.provider === 'RAZORPAY') {
    return <RazorpayPayment {...props} />;
  }
  return <DirectUpiPayment {...props} />;
};

export default UpiPayment;
