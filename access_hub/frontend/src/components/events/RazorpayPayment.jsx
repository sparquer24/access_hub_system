/**
 * Razorpay gateway payment step for paid registrations (automatic confirmation):
 * shows itemized amounts, optional dynamic UPI QR image for desktop scanning,
 * Razorpay Checkout launcher (UPI / Card / Netbanking), and status sync.
 *
 * Nothing here is the only way a payment gets confirmed. If the Checkout
 * callback can't reach the server it is retried, then the server is asked to
 * check with Razorpay directly (the backup check), and the page keeps polling;
 * Razorpay's webhook and a background check on the server do the same when
 * this page is closed. A failed attempt shows Razorpay's own reason.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { message } from 'antd';
import { AlertTriangle, CreditCard, Loader2, RefreshCw, ShieldCheck } from 'lucide-react';
import { publicEventsService, apiMessage } from '../../services/eventsService';
import { fmtMoney, fmtUtc } from './eventUtils';
import { Amounts, HoldCountdownBadge, RefundNotice } from './PaymentParts';

const RAZORPAY_SCRIPT_SRC = 'https://checkout.razorpay.com/v1/checkout.js';
const VERIFY_ATTEMPTS = 3;
const VERIFY_BACKOFF_MS = [1000, 2500];
const CONFIRM_POLL_MS = 10 * 1000;
const CONFIRM_GIVE_UP_MS = 3 * 60 * 1000;
let checkoutScriptPromise = null;

export const loadRazorpayCheckout = () => {
  if (typeof window !== 'undefined' && window.Razorpay) {
    return Promise.resolve(window.Razorpay);
  }
  if (!checkoutScriptPromise) {
    checkoutScriptPromise = new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${RAZORPAY_SCRIPT_SRC}"]`);
      if (existing && existing.dataset.status !== 'loading') {
        existing.remove();
      }
      const script = existing && existing.dataset.status === 'loading' ? existing : document.createElement('script');
      const fail = (msg) => {
        script.remove();
        checkoutScriptPromise = null;
        reject(new Error(msg));
      };
      if (!existing || existing.dataset.status !== 'loading') {
        script.src = RAZORPAY_SCRIPT_SRC;
        script.async = true;
        script.dataset.status = 'loading';
      }
      script.addEventListener('load', () => {
        if (window.Razorpay) {
          script.dataset.status = 'loaded';
          resolve(window.Razorpay);
        } else {
          fail('Razorpay Checkout failed to initialize.');
        }
      }, { once: true });
      script.addEventListener('error', () => {
        fail('Could not load Razorpay Checkout. Check your internet connection or ad-blocker and try again.');
      }, { once: true });
      if (!script.parentNode) document.head.appendChild(script);
    });
  }
  return checkoutScriptPromise;
};

const isPaid = (p) => Boolean(p && (p.status === 'CONFIRMED' || p.payment?.status === 'PAID'));

const notifyPaymentConfirmed = (nextPass) => {
  if (nextPass?.status === 'CONFIRMED') {
    message.success('Payment confirmed! Issuing your pass…');
  } else {
    message.success('Payment received! Waiting for organiser approval.');
  }
};

/** A network error, timeout or server hiccup: worth asking again. 4xx answers are final. */
const isTransient = (err) => {
  const status = err?.response?.status;
  return !status || status === 429 || status >= 500;
};

const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/** Razorpay Checkout's payment.failed details -> one sentence for the attendee. */
export const checkoutFailureText = (failResp) => {
  const err = failResp?.error || {};
  const text = err.description || 'Payment did not complete.';
  const own = ['customer', 'customer_user'].includes(String(err.source || '').toLowerCase());
  return own
    ? `${text} You can try again.`
    : `${text} You can try again; if money was taken from your account, your bank returns it within 5–7 working days.`;
};

const RazorpayPayment = ({ token, pass, onUpdated, checking: checkingProp, onCheckStatus }) => {
  const payment = pass.payment;
  const gateway = payment?.gateway || {};
  const [paying, setPaying] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [confirming, setConfirming] = useState(false); // paid, waiting for the backup check
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState('');
  const [now, setNow] = useState(() => Date.now());
  const expiredDueRef = useRef(null);
  const mountedRef = useRef(true);

  useEffect(() => () => { mountedRef.current = false; }, []);

  const processing = Boolean(gateway.processing) || confirming;
  const lastFailure = gateway.last_failure;
  const checking = syncing || Boolean(checkingProp);
  const dueMs = payment.status === 'DUE' && payment.due_at ? new Date(payment.due_at).getTime() : null;
  const remainingMs = dueMs !== null && Number.isFinite(dueMs) ? dueMs - now : null;
  const lowTimeWarning = remainingMs !== null && remainingMs > 0 && remainingMs < 30 * 60 * 1000;

  useEffect(() => {
    if (payment.status !== 'DUE' || !payment.due_at) return undefined;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [payment.status, payment.due_at]);

  useEffect(() => {
    if (remainingMs === null || remainingMs > 0 || !token) return;
    if (expiredDueRef.current === payment.due_at) return;
    expiredDueRef.current = payment.due_at;
    publicEventsService.pass(token)
      .then((res) => onUpdated?.({ ...res.data, pass_token: res.data.pass_token || token }))
      .catch(() => {});
  }, [remainingMs, payment.due_at, token, onUpdated]);

  // Server says the payment is settled or no longer being confirmed: drop the local "confirming"
  useEffect(() => {
    if (!gateway.processing && (isPaid(pass) || payment.status !== 'DUE')) setConfirming(false);
  }, [gateway.processing, pass, payment.status]);

  const apply = useCallback((data) => {
    const next = { ...data, pass_token: data?.pass_token || token };
    onUpdated?.(next);
    return next;
  }, [onUpdated, token]);

  /** Backup check: the server asks Razorpay directly. Quiet unless asked to report. */
  const backupCheck = useCallback(async ({ report = false } = {}) => {
    try {
      const res = await publicEventsService.syncGatewayPayment(token);
      const next = apply(res.data);
      if (isPaid(next)) {
        notifyPaymentConfirmed(next);
      } else if (report) {
        message.info('Payment not confirmed yet. Complete payment above or check again in a few seconds.');
      }
      return next;
    } catch (err) {
      if (report) throw err;
      return null;
    }
  }, [apply, token]);

  // Waiting on a payment the server doesn't know about yet: keep asking for a while, then
  // let them try again (a payment that still arrives is confirmed or refunded by the server)
  useEffect(() => {
    if (!confirming || gateway.processing) return undefined;
    const poll = setInterval(() => { backupCheck(); }, CONFIRM_POLL_MS);
    const giveUp = setTimeout(() => {
      setConfirming(false);
      setError('We couldn’t confirm a payment yet. If money left your account it will be confirmed here, '
        + 'or refunded, automatically. Otherwise you can pay again.');
    }, CONFIRM_GIVE_UP_MS);
    return () => { clearInterval(poll); clearTimeout(giveUp); };
  }, [confirming, gateway.processing, backupCheck]);

  /** Checkout callback -> server, retried; then the backup check; then keep waiting. */
  const confirmCheckout = async (resp) => {
    setVerifying(true);
    setError('');
    try {
      for (let attempt = 0; attempt < VERIFY_ATTEMPTS; attempt += 1) {
        try {
          const res = await publicEventsService.verifyGatewayPayment(token, resp);
          const next = apply(res.data);
          if (isPaid(next)) {
            notifyPaymentConfirmed(next);
          } else if (res.data?.gateway_outcome === 'PENDING' || next.payment?.gateway?.processing) {
            setConfirming(true);
            message.info('Payment received. Confirming it with Razorpay: please don’t pay again.');
          } else if (res.message) {
            setError(res.message);
          }
          return;
        } catch (err) {
          const status = err?.response?.status;
          if (status === 402) { // Razorpay says the payment failed
            const msg = apiMessage(err, 'Payment failed. You can try again.');
            setError(msg);
            message.error(msg);
            await backupCheck();
            return;
          }
          if (!isTransient(err) || attempt === VERIFY_ATTEMPTS - 1) break;
          await wait(VERIFY_BACKOFF_MS[Math.min(attempt, VERIFY_BACKOFF_MS.length - 1)]);
        }
      }
      // Couldn't confirm through the callback: ask the server to check with Razorpay
      const next = await backupCheck();
      if (!isPaid(next) && mountedRef.current) {
        setConfirming(true);
        message.info('We’re confirming your payment with Razorpay. Please don’t pay again: this page updates by itself.');
      }
    } finally {
      if (mountedRef.current) {
        setVerifying(false);
        setPaying(false);
      }
    }
  };

  const handlePayNow = async () => {
    if (!token) return;
    setPaying(true);
    setError('');
    try {
      const orderRes = await publicEventsService.createGatewayOrder(token);
      const updatedPass = orderRes.data || {};
      const nextPass = apply(updatedPass);
      if (isPaid(updatedPass)) {
        notifyPaymentConfirmed(nextPass);
        setPaying(false);
        return;
      }

      const gw = updatedPass.payment?.gateway || updatedPass.gateway || gateway;
      if (!gw?.key_id || !gw?.order_id) {
        throw new Error('Payment gateway details are unavailable. Please contact the organiser.');
      }

      const Razorpay = await loadRazorpayCheckout();
      const prefill = { name: pass.contact_name || pass.participants?.[0] || '' };
      const prefillEmail = gw.prefill_email || pass.contact_email;
      const prefillContact = gw.prefill_contact || pass.contact_phone;
      if (prefillEmail) prefill.email = prefillEmail;
      if (prefillContact) prefill.contact = prefillContact;

      // Close Checkout before the place is released (the server holds it a little longer)
      const dueAt = updatedPass.payment?.due_at ? new Date(updatedPass.payment.due_at).getTime() : null;
      const holdSeconds = dueAt && Number.isFinite(dueAt) ? Math.floor((dueAt - Date.now()) / 1000) : null;

      const options = {
        key: gw.key_id,
        amount: gw.amount_paise ?? Math.round(Number(payment.total) * 100),
        currency: gw.currency || payment.currency || 'INR',
        name: pass.event?.title || 'AccessHub',
        description: `Registration ${pass.registration_number}`,
        order_id: gw.order_id,
        prefill,
        notes: { registration_number: pass.registration_number },
        theme: {
          color: pass.branding?.primary_color || '#4F46E5',
        },
        retry: { enabled: true, max_count: 4 },
        modal: {
          // Closed without the success callback: they may still have paid in a UPI app
          ondismiss: () => {
            setPaying(false);
            backupCheck();
          },
        },
        handler: (resp) => confirmCheckout(resp),
      };
      if (holdSeconds !== null && holdSeconds > 60) options.timeout = holdSeconds;

      const rzp = new Razorpay(options);
      if (typeof rzp.on === 'function') {
        rzp.on('payment.failed', (failResp) => {
          // Checkout stays open to retry; record the failure on the server too
          setError(checkoutFailureText(failResp));
          backupCheck();
        });
      }
      rzp.open();
    } catch (err) {
      if (err?.response?.data?.error_code === 'PAYMENT_PROCESSING') {
        setConfirming(true);
        backupCheck();
      }
      const msg = err?.response ? apiMessage(err, 'Could not start online payment') : (err?.message || 'Could not start online payment');
      setError(msg);
      message.error(msg);
      setPaying(false);
    }
  };

  const handleCheckStatus = async () => {
    if (!token) return;
    setSyncing(true);
    setError('');
    try {
      await backupCheck({ report: true });
    } catch (err) {
      if (onCheckStatus) {
        await onCheckStatus();
      } else {
        message.error(apiMessage(err, 'Could not check payment status right now'));
      }
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="ah-card space-y-5 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-display text-lg font-bold text-fg">Pay {fmtMoney(payment.total)} online</h2>
          <p className="text-sm text-fg-muted">
            Your place is held{payment.due_at ? ` until ${fmtUtc(payment.due_at)}` : ''}. Pay via UPI, card, or netbanking for automatic confirmation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {gateway.test_mode && (
            <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">
              Test Mode
            </span>
          )}
          <HoldCountdownBadge remainingMs={remainingMs} lowTimeWarning={lowTimeWarning} />
        </div>
      </div>

      {processing && (
        <p className="flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-sm text-blue-900" role="status">
          <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
          <span>
            <strong>Confirming your payment with Razorpay.</strong> Please don’t pay again. This page updates by
            itself, usually within a minute; your place stays held meanwhile.
          </span>
        </p>
      )}

      {lowTimeWarning && !processing && (
        <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800" role="status">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Less than 30 minutes left on your registration hold. Complete your payment before it expires.</span>
        </p>
      )}

      {(error || (lastFailure && !processing)) && (
        <p className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800" role="alert">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {error || (
              <>
                <strong>Your last payment didn’t go through:</strong> {lastFailure.error} You can try again.
              </>
            )}
          </span>
        </p>
      )}

      <Amounts payment={payment} />

      {gateway.qr_image_url && !processing && (
        <div className="grid items-center gap-4 rounded-xl border border-line bg-surface-muted/40 p-4 sm:grid-cols-[auto_minmax(0,1fr)]">
          <div className="mx-auto rounded-2xl border border-line bg-white p-2.5 shadow-xs">
            <img
              src={gateway.qr_image_url}
              alt="Razorpay UPI QR code"
              className="h-44 w-44 object-contain"
            />
          </div>
          <div className="space-y-1.5">
            <p className="text-sm font-semibold text-fg">Scan UPI QR from any app</p>
            <p className="text-sm text-fg-muted">
              On desktop? Scan with Google Pay, PhonePe, Paytm, or BHIM. Your pass confirms automatically once payment completes.
              Pay once only: by this QR or the button below.
            </p>
          </div>
        </div>
      )}

      <div className="space-y-3 border-t border-line pt-4">
        <button
          type="button"
          className="ah-btn ah-btn-lg ah-btn-primary w-full"
          onClick={handlePayNow}
          disabled={paying || verifying || processing}
        >
          <CreditCard className="h-4 w-4" aria-hidden="true" />
          {verifying
            ? 'Confirming payment…'
            : processing
              ? 'Payment being confirmed…'
              : paying
                ? 'Opening Razorpay…'
                : `Pay ${fmtMoney(payment.total)} now (UPI / Card / Netbanking)`}
        </button>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            className="ah-btn ah-btn-sm ah-btn-ghost"
            onClick={handleCheckStatus}
            disabled={checking || verifying}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${checking ? 'animate-spin' : ''}`} aria-hidden="true" />
            {checking ? 'Checking…' : 'Check confirmation status'}
          </button>
          <span className="inline-flex items-center gap-1 text-xs text-fg-subtle">
            <ShieldCheck className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
            Secured by Razorpay
          </span>
        </div>
      </div>

      <RefundNotice payment={payment} />

      {payment.instructions && <p className="whitespace-pre-line text-xs text-fg-subtle">{payment.instructions}</p>}
    </div>
  );
};

export default RazorpayPayment;
