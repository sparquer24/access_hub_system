/**
 * Shared payment display primitives (itemized Amounts & live hold countdown)
 * used by both Direct UPI and Razorpay payment flows.
 */
import React from 'react';
import { Clock, Undo2 } from 'lucide-react';
import { fmtMoney } from './eventUtils';

const REFUND_TEXT = {
  REFUNDED: 'Refunded',
  REFUND_PENDING: 'Refund started',
  REFUND_FAILED: 'To be refunded by the organiser',
};

/**
 * Online payments that couldn't be used (paid twice, wrong amount, paid after the
 * place was released) and are being given back. Nothing when there are none.
 */
export const RefundNotice = ({ payment }) => {
  const refunds = payment?.refunds || [];
  if (!refunds.length) return null;
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm text-amber-900" role="status">
      <p className="flex items-center gap-2 font-semibold">
        <Undo2 className="h-4 w-4 shrink-0" aria-hidden="true" />
        {refunds.length === 1 ? 'A payment is being returned to you' : `${refunds.length} payments are being returned to you`}
      </p>
      <ul className="mt-1.5 space-y-1">
        {refunds.map((r) => (
          <li key={r.payment_id} className="text-xs">
            <span className="font-semibold tabular">{fmtMoney(r.amount)}</span>
            {' · '}{REFUND_TEXT[r.outcome] || 'Refund'}
            {r.note ? ` · ${r.note}` : ''}
            <span className="block text-amber-800/80">Ref. {r.payment_id}. Refunds reach your account in 5–7 working days.</span>
          </li>
        ))}
      </ul>
    </div>
  );
};

export const formatCountdown = (ms) => {
  if (ms <= 0) return 'Hold expired';
  const totalSeconds = Math.ceil(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  if (hours >= 1) return `${hours}h ${mins}m left`;
  if (mins >= 1) return `${mins}m ${secs}s left`;
  return `${secs}s left`;
};

export const Amounts = ({ payment, className = '' }) => (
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

export const HoldCountdownBadge = ({ remainingMs, lowTimeWarning }) => {
  if (remainingMs === null) return null;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold tabular ${
        remainingMs <= 0
          ? 'border-red-200 bg-red-50 text-red-700'
          : lowTimeWarning
            ? 'border-amber-200 bg-amber-50 text-amber-800'
            : 'border-line bg-surface-muted text-fg-muted'
      }`}
      aria-live="polite"
    >
      <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {formatCountdown(remainingMs)}
    </span>
  );
};
