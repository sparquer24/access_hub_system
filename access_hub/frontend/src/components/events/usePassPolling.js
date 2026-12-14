/**
 * Shared polling & manual status-check hook for paid event registrations.
 * Polls publicEventsService.pass(token) while the registration is waiting for
 * payment (every 5s once UTR is submitted or an online payment is being
 * confirmed, or gently every 15s while payment is due), pauses while the tab is
 * hidden, and stops once confirmed/paid/closed. For online payments each poll
 * also makes the server check with Razorpay (rate-limited there).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { message } from 'antd';
import { apiMessage, publicEventsService } from '../../services/eventsService';
import { awaitingPayment } from './eventUtils';

const isConfirmedOrPaid = (p) =>
  Boolean(p && (p.status === 'CONFIRMED' || p.payment?.status === 'PAID'));

export const usePassPolling = ({ token, pass, onUpdated, submittedIntervalMs = 5000, dueIntervalMs = 15000 }) => {
  const [checking, setChecking] = useState(false);
  const passRef = useRef(pass);
  const onUpdatedRef = useRef(onUpdated);
  passRef.current = pass;
  onUpdatedRef.current = onUpdated;

  const isAwaiting = Boolean(token && pass && awaitingPayment(pass.status, pass.payment?.status));
  const paymentStatus = pass?.payment?.status;
  // A UPI reference sent, or an online payment being confirmed: check often
  const fast = paymentStatus === 'SUBMITTED' || Boolean(pass?.payment?.gateway?.processing);

  const applyUpdate = useCallback((next, { manual = false } = {}) => {
    const prev = passRef.current;
    const wasConfirmed = isConfirmedOrPaid(prev);
    const merged = { ...next, pass_token: next.pass_token || token };
    onUpdatedRef.current?.(merged);

    if (isConfirmedOrPaid(merged) && !wasConfirmed) {
      message.success(
        merged.status === 'CONFIRMED'
          ? 'Payment confirmed! Your event pass is ready.'
          : 'Payment confirmed! Waiting for organiser approval to issue your QR pass.',
      );
      return;
    }
    if (manual) {
      if (merged.status === 'CANCELLED') {
        message.warning('This registration has been cancelled.');
      } else if (merged.status === 'REJECTED') {
        message.error('This registration was not approved.');
      } else if (merged.payment?.status === 'DUE' && prev?.payment?.status === 'SUBMITTED') {
        message.warning('The organiser could not find that payment. Check the note below.');
      } else {
        message.info('Still waiting for the organiser to confirm your payment.');
      }
    }
  }, [token]);

  const checkStatus = useCallback(async () => {
    if (!token) return null;
    setChecking(true);
    try {
      const res = await publicEventsService.pass(token);
      applyUpdate(res.data, { manual: true });
      return res.data;
    } catch (err) {
      message.error(apiMessage(err, 'Could not check payment status right now'));
      return null;
    } finally {
      setChecking(false);
    }
  }, [token, applyUpdate]);

  useEffect(() => {
    if (!isAwaiting) return undefined;
    const delay = fast ? submittedIntervalMs : dueIntervalMs;
    let timer = null;
    let active = true;

    const pollOnce = async () => {
      if (!active || document.visibilityState === 'hidden') return;
      try {
        const res = await publicEventsService.pass(token);
        if (active) applyUpdate(res.data, { manual: false });
      } catch {
        // Ignore transient background polling failures
      }
    };

    const start = () => {
      if (timer) clearInterval(timer);
      if (document.visibilityState === 'hidden') return;
      timer = setInterval(pollOnce, delay);
    };

    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') {
        if (timer) {
          clearInterval(timer);
          timer = null;
        }
      } else {
        pollOnce();
        start();
      }
    };

    start();
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      active = false;
      if (timer) clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [token, isAwaiting, fast, submittedIntervalMs, dueIntervalMs, applyUpdate]);

  return { checking, checkStatus };
};

export default usePassPolling;
