/**
 * The attendee's pass page (/pass/:token): QR, status, download, and cancel.
 * The token is a secret link; the QR code alone can't open this page.
 */
import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Modal, message } from 'antd';
import { publicEventsService, apiMessage } from '../../services/eventsService';
import { CalendarPlus } from 'lucide-react';
import PassCard from '../../components/events/PassCard';
import UpiPayment, { PaymentReceipt } from '../../components/events/UpiPayment';
import usePassPolling from '../../components/events/usePassPolling';
import { awaitingPayment, downloadIcs } from '../../components/events/eventUtils';
import PublicShell from './PublicShell';

const EventPass = () => {
  const { token } = useParams();
  const [pass, setPass] = useState(null);
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    document.title = 'Your event pass · AccessHub';
    publicEventsService.pass(token).then((res) => setPass(res.data)).catch(() => setNotFound(true));
  }, [token]);

  const { checking, checkStatus } = usePassPolling({
    token,
    pass,
    onUpdated: setPass,
  });

  const cancel = () => Modal.confirm({
    title: 'Cancel your registration?',
    content: pass.participant_count > 1
      ? `This cancels the registration for all ${pass.participant_count} people and frees their places. It can’t be undone.`
      : 'Your place is freed for someone else. This can’t be undone.',
    okText: 'Cancel registration',
    okButtonProps: { danger: true },
    cancelText: 'Keep it',
    onOk: async () => {
      try {
        setPass((await publicEventsService.cancelPass(token)).data);
        message.success('Your registration has been cancelled');
      } catch (err) {
        message.error(apiMessage(err, 'Could not cancel. Please contact the organiser.'));
      }
    },
  });

  const unpaid = pass && awaitingPayment(pass.status, pass.payment?.status);
  const expired = pass?.status === 'CANCELLED' && pass.cancel_reason === 'Payment not received in time';

  if (notFound) {
    return (
      <PublicShell narrow>
        <div className="ah-card px-6 py-14 text-center">
          <p className="font-display text-xl font-bold text-fg">Pass not found</p>
          <p className="mt-2 text-fg-muted">This link isn’t valid any more. If the organiser gave you a new link, use that one.</p>
          <Link to="/events" className="ah-btn ah-btn-md ah-btn-secondary mt-5 inline-flex">See events</Link>
        </div>
      </PublicShell>
    );
  }

  return (
    <PublicShell narrow>
      {!pass && <div className="ah-skeleton h-96" />}
      {pass && (
        <div className="space-y-5">
          <div>
            <h1 className="font-display text-2xl font-bold text-fg">Your event pass</h1>
            <p className="text-sm text-fg-muted">
              {pass.status === 'CONFIRMED' && 'Show the QR code at the entrance. One code covers everyone on this registration.'}
              {unpaid && pass.payment.status === 'DUE' && (
                pass.payment.provider === 'RAZORPAY'
                  ? 'Complete your online payment below. Your QR code is issued automatically once payment succeeds.'
                  : 'Pay by UPI below. Your QR code appears here once the organiser confirms your payment.'
              )}
              {unpaid && pass.payment.status === 'SUBMITTED' && 'Your payment is being checked. The QR code appears here once it is confirmed.'}
              {pass.status === 'PENDING' && !unpaid && 'Waiting for the organiser to approve. Come back to this page: the QR code appears here once approved.'}
              {pass.status === 'REJECTED' && `The organiser didn’t approve this registration.${pass.rejected_reason ? ` Reason: ${pass.rejected_reason}` : ''}`}
              {pass.status === 'CANCELLED' && !expired && 'This registration has been cancelled.'}
              {expired && 'This registration was released because the payment wasn’t received within 24 hours. '
                + (pass.payment?.provider === 'RAZORPAY'
                  ? 'An online payment that still arrives gets your place back if there is room, or is refunded automatically.'
                  : 'If you already paid, contact the organiser with your UPI reference number.')}
            </p>
          </div>
          {unpaid && (
            <UpiPayment
              token={token}
              pass={pass}
              onUpdated={setPass}
              checking={checking}
              onCheckStatus={checkStatus}
            />
          )}
          <PassCard pass={pass} link={window.location.href} autoDownload
            pdf={(format, o = {}) => publicEventsService.passPdf(token, { format, per_attendee: o.perAttendee ? 1 : undefined })} />
          <PaymentReceipt payment={pass.payment} status={pass.status} />
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {pass.event?.slug && (
              <Link to={`/e/${pass.event.slug}`} className="text-sm font-semibold text-brand-700 hover:underline">About this event</Link>
            )}
            {['PENDING', 'CONFIRMED'].includes(pass.status) && pass.event?.status !== 'CANCELLED' && (
              <button type="button" onClick={() => downloadIcs({ ...pass.event, url: window.location.href })}
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-700 hover:underline">
                <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Add to calendar
              </button>
            )}
          </div>
          {pass.can_cancel && (
            <div className="border-t border-line pt-5">
              <button type="button" onClick={cancel} className="ah-btn ah-btn-md ah-btn-ghost w-full text-red-600 sm:w-auto">Cancel my registration</button>
            </div>
          )}
        </div>
      )}
    </PublicShell>
  );
};

export default EventPass;
