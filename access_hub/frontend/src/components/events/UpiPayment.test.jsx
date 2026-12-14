import React, { useState } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import UpiPayment, { PaymentReceipt } from './UpiPayment';
import PassCard from './PassCard';
import RegistrationForm from './RegistrationForm';
import usePassPolling from './usePassPolling';
import { publicEventsService } from '../../services/eventsService';
import * as eventUtils from './eventUtils';

jest.mock('../../services/eventsService', () => {
  const actual = jest.requireActual('../../services/eventsService');
  return {
    ...actual,
    publicEventsService: {
      list: jest.fn(),
      get: jest.fn(),
      register: jest.fn(),
      pass: jest.fn(),
      cancelPass: jest.fn(),
      submitPayment: jest.fn(),
      passPdf: jest.fn(),
    },
  };
});

jest.mock('antd', () => {
  const actual = jest.requireActual('antd');
  return {
    ...actual,
    QRCode: ({ value }) => (
      <div data-testid="mock-qr" data-value={value}>
        <canvas />
      </div>
    ),
    message: {
      success: jest.fn(),
      error: jest.fn(),
      info: jest.fn(),
      warning: jest.fn(),
    },
  };
});

const basePass = (overrides = {}) => ({
  registration_number: 'AH7K2M9',
  status: 'PENDING',
  participant_count: 1,
  participants: ['Asha Rao'],
  contact_name: 'Asha Rao',
  registration_type: 'Standard',
  pass_category: 'GENERAL',
  can_cancel: true,
  pdf_available: false,
  event: {
    title: 'Tech Conf',
    slug: 'tech-conf',
    start_at: '2027-01-10T09:00',
    end_at: '2027-01-10T18:00',
    venue: 'Hall A',
    status: 'PUBLISHED',
    organization_name: 'SPARQUER',
  },
  payment: {
    status: 'DUE',
    currency: 'INR',
    unit_price: 1000,
    participant_count: 1,
    fee: 1000.42,
    tax: 180.08,
    tax_rate: 18,
    total: 1180.5,
    due_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    upi: {
      upi_id: 'conf@okaxis',
      payee_name: 'SPARQUER',
      note: 'AH7K2M9 Tech Conf',
      link: 'upi://pay?pa=conf@okaxis&pn=SPARQUER&am=1180.50&cu=INR&tn=AH7K2M9%20Tech%20Conf',
    },
  },
  ...overrides,
});

const PollingHarness = ({ initialPass, token = 'tok-123', pdf }) => {
  const [pass, setPass] = useState(initialPass);
  const { checking, checkStatus } = usePassPolling({ token, pass, onUpdated: setPass });
  const unpaid = eventUtils.awaitingPayment(pass.status, pass.payment?.status);
  return (
    <div>
      {unpaid && (
        <UpiPayment
          token={token}
          pass={pass}
          onUpdated={setPass}
          checking={checking}
          onCheckStatus={checkStatus}
        />
      )}
      <PassCard pass={pass} link="https://example.com/pass/tok-123" autoDownload pdf={pdf} />
      <PaymentReceipt payment={pass.payment} />
    </div>
  );
};

describe('UPI payment, polling, PassCard autoDownload & RegistrationForm guards', () => {
  const originalUa = navigator.userAgent;

  beforeEach(() => {
    jest.clearAllMocks();
    sessionStorage.clear();
    jest.spyOn(eventUtils, 'copyText').mockResolvedValue(true);
    jest.spyOn(eventUtils, 'saveBlob').mockImplementation(() => {});
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    Object.defineProperty(navigator, 'userAgent', { configurable: true, value: 'Mozilla/5.0 (Windows NT 10.0)' });
  });

  afterEach(() => {
    jest.restoreAllMocks();
    jest.useRealTimers();
    Object.defineProperty(navigator, 'userAgent', { configurable: true, value: originalUa });
  });

  test('renders QR, scan instructions, Download QR, and Copy Amount/UPI ID/Note', async () => {
    const pass = basePass();
    render(<UpiPayment token="tok-1" pass={pass} onUpdated={jest.fn()} />);

    expect(screen.getByTestId('mock-qr')).toHaveAttribute('data-value', pass.payment.upi.link);
    expect(screen.getByText(/GPay, PhonePe, Paytm, BHIM, or any UPI app/i)).toBeInTheDocument();
    expect(screen.getByText(/After paying in your UPI app, enter the 12-digit UTR below so the organiser can confirm it\./i)).toBeInTheDocument();

    // Copy numeric amount, UPI ID, and note
    fireEvent.click(screen.getByRole('button', { name: 'Copy Amount' }));
    await waitFor(() => expect(eventUtils.copyText).toHaveBeenCalledWith('1180.5'));

    fireEvent.click(screen.getByRole('button', { name: 'Copy UPI ID' }));
    await waitFor(() => expect(eventUtils.copyText).toHaveBeenCalledWith('conf@okaxis'));

    fireEvent.click(screen.getByRole('button', { name: 'Copy Payment Note' }));
    await waitFor(() => expect(eventUtils.copyText).toHaveBeenCalledWith('AH7K2M9 Tech Conf'));

    // Download QR canvas as PNG
    const toDataURL = jest.fn(() => 'data:image/png;base64,abc');
    const canvas = document.querySelector('[data-testid="mock-qr"] canvas');
    canvas.toDataURL = toDataURL;
    const clickSpy = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    fireEvent.click(screen.getByRole('button', { name: /Download QR/i }));
    expect(toDataURL).toHaveBeenCalledWith('image/png');
    expect(clickSpy).toHaveBeenCalled();
  });

  test('renders mobile UPI app quick links on phones', () => {
    Object.defineProperty(navigator, 'userAgent', {
      configurable: true,
      value: 'Mozilla/5.0 (Linux; Android 14; Pixel 8)',
    });
    render(<UpiPayment token="tok-1" pass={basePass()} onUpdated={jest.fn()} />);

    expect(screen.getByRole('link', { name: /Pay with a UPI app/i })).toHaveAttribute(
      'href',
      expect.stringMatching(/^upi:\/\/pay\?/),
    );
    expect(screen.getByRole('link', { name: 'Google Pay' })).toHaveAttribute(
      'href',
      expect.stringMatching(/^tez:\/\/upi\/pay\?pa=conf@okaxis/),
    );
    expect(screen.getByRole('link', { name: 'PhonePe' })).toHaveAttribute(
      'href',
      expect.stringMatching(/^phonepe:\/\/pay\?pa=conf@okaxis/),
    );
    expect(screen.getByRole('link', { name: 'Paytm' })).toHaveAttribute(
      'href',
      expect.stringMatching(/^paytmmp:\/\/pay\?pa=conf@okaxis/),
    );
  });

  test('shows <30m hold warning and refreshes pass when hold expires', async () => {
    jest.useFakeTimers();
    const onUpdated = jest.fn();
    const refreshed = basePass({ status: 'CANCELLED', cancel_reason: 'Payment not received in time' });
    publicEventsService.pass.mockResolvedValue({ data: refreshed });

    const pass = basePass({
      payment: {
        ...basePass().payment,
        due_at: new Date(Date.now() + 5000).toISOString(),
      },
    });

    render(<UpiPayment token="tok-exp" pass={pass} onUpdated={onUpdated} />);
    expect(screen.getByText(/Less than 30 minutes left/i)).toBeInTheDocument();

    await act(async () => {
      jest.advanceTimersByTime(6000);
    });

    await waitFor(() => expect(publicEventsService.pass).toHaveBeenCalledWith('tok-exp'));
    await waitFor(() => expect(onUpdated).toHaveBeenCalledWith(expect.objectContaining({ status: 'CANCELLED' })));
  });

  test('validates 12-digit UTR, submits, handles 409 refresh, and supports Cancel when editing', async () => {
    const onUpdated = jest.fn();
    const { rerender } = render(<UpiPayment token="tok-1" pass={basePass()} onUpdated={onUpdated} />);

    fireEvent.change(screen.getByLabelText(/UPI reference number/i), { target: { value: '12345' } });
    fireEvent.click(screen.getByRole('button', { name: /I’ve paid: send/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/12-digit UPI reference number/i);
    expect(publicEventsService.submitPayment).not.toHaveBeenCalled();

    const submittedPass = basePass({
      payment: { ...basePass().payment, status: 'SUBMITTED', reference: '412345678901', due_at: null },
    });
    publicEventsService.submitPayment.mockResolvedValueOnce({ data: submittedPass });

    fireEvent.change(screen.getByLabelText(/UPI reference number/i), { target: { value: '4123 4567 8901' } });
    fireEvent.click(screen.getByRole('button', { name: /I’ve paid: send/i }));

    await waitFor(() => expect(publicEventsService.submitPayment).toHaveBeenCalledWith('tok-1', '412345678901'));
    expect(onUpdated).toHaveBeenCalledWith(expect.objectContaining({ pass_token: 'tok-1' }));

    // Test 409 error recovery
    const confirmedPass = basePass({ status: 'CONFIRMED', payment: { ...basePass().payment, status: 'PAID' } });
    publicEventsService.submitPayment.mockRejectedValueOnce({ response: { status: 409, data: { message: 'Already paid' } } });
    publicEventsService.pass.mockResolvedValueOnce({ data: confirmedPass });

    fireEvent.change(screen.getByLabelText(/UPI reference number/i), { target: { value: '412345678902' } });
    fireEvent.click(screen.getByRole('button', { name: /I’ve paid: send/i }));

    await waitFor(() => expect(publicEventsService.pass).toHaveBeenCalledWith('tok-1'));
    await waitFor(() => expect(onUpdated).toHaveBeenCalledWith(expect.objectContaining({ status: 'CONFIRMED' })));

    // Test Cancel button while editing an already-submitted UTR
    rerender(<UpiPayment token="tok-1" pass={submittedPass} onUpdated={onUpdated} />);
    fireEvent.click(screen.getByRole('button', { name: /Typed the wrong number\? Correct it/i }));
    expect(screen.getByLabelText(/UPI reference number/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByLabelText(/UPI reference number/i)).not.toBeInTheDocument();
  });

  test('polls while SUBMITTED (pausing when hidden) and Check status transitions to PaymentReceipt + PassCard autoDownload', async () => {
    jest.useFakeTimers();
    const submittedPass = basePass({
      payment: { ...basePass().payment, status: 'SUBMITTED', reference: '412345678901', due_at: null },
    });
    const confirmedPass = basePass({
      status: 'CONFIRMED',
      qr: 'SIGNED_QR_PAYLOAD',
      pdf_available: true,
      payment: {
        ...basePass().payment,
        status: 'PAID',
        method: 'UPI',
        reference: '412345678901',
        verified_at: '2027-01-10T08:00:00Z',
        payee_name: 'SPARQUER',
        gstin: '36AABCS1429B1ZB',
      },
    });

    const pdfMock = jest.fn().mockResolvedValue({ data: new Blob(['pdf']), headers: {} });
    publicEventsService.pass
      .mockResolvedValueOnce({ data: submittedPass })
      .mockResolvedValueOnce({ data: confirmedPass });

    render(
      <MemoryRouter>
        <PollingHarness initialPass={submittedPass} pdf={pdfMock} />
      </MemoryRouter>,
    );

    // Paused while hidden
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    fireEvent(document, new Event('visibilitychange'));
    await act(async () => {
      jest.advanceTimersByTime(5000);
    });
    expect(publicEventsService.pass).not.toHaveBeenCalled();

    // Visible again triggers poll & 5s interval
    await act(async () => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
      fireEvent(document, new Event('visibilitychange'));
    });
    await waitFor(() => expect(publicEventsService.pass).toHaveBeenCalledTimes(1));

    // Manual Check confirmation status transitions to CONFIRMED -> PaymentReceipt + PassCard autoDownload
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /Check confirmation status/i }));
    });
    await waitFor(() => expect(screen.getByText('Payment received')).toBeInTheDocument());
    expect(screen.getByText(/Ref\. 412345678901/)).toBeInTheDocument();
    expect(screen.getByRole('article', { name: /Event pass AH7K2M9/i })).toBeInTheDocument();
    await waitFor(() => expect(pdfMock).toHaveBeenCalledTimes(1));
    expect(pdfMock).toHaveBeenCalledWith('a4');
    expect(sessionStorage.getItem('ah_pass_downloaded_AH7K2M9')).toBe('1');
  });

  test('PassCard autoDownload runs once when confirmed and keeps PassCard visible', async () => {
    const pdfMock = jest.fn().mockResolvedValue({ data: new Blob(['pdf']), headers: {} });
    const confirmedPass = basePass({
      status: 'CONFIRMED',
      qr: 'SIGNED_QR_PAYLOAD',
      pdf_available: true,
      payment: null,
    });

    const { rerender } = render(
      <PassCard pass={confirmedPass} link="https://example.com/pass/tok-1" autoDownload pdf={pdfMock} />,
    );

    await waitFor(() => expect(pdfMock).toHaveBeenCalledTimes(1));
    expect(pdfMock).toHaveBeenCalledWith('a4');
    expect(screen.getByRole('article', { name: /Event pass AH7K2M9/i })).toBeInTheDocument();

    rerender(<PassCard pass={{ ...confirmedPass }} link="https://example.com/pass/tok-1" autoDownload pdf={pdfMock} />);
    expect(pdfMock).toHaveBeenCalledTimes(1);
  });

  test('RegistrationForm blocks public submission when paid type has !event.payment.ready and disables UPI mode for organiser', () => {
    const event = {
      payment: { currency: 'INR', gst_rate: 18, ready: false },
      form_fields: { email: { enabled: true, required: false }, phone: { enabled: true, required: true } },
      registration_types: [
        { id: 't-paid', name: 'Paid Pass', kind: 'INDIVIDUAL', price: 1000, min_participants: 1, max_participants_per_registration: 1, is_active: true, is_full: false },
        { id: 't-free', name: 'Free Pass', kind: 'INDIVIDUAL', price: 0, min_participants: 1, max_participants_per_registration: 1, is_active: true, is_full: false },
      ],
    };

    const onSubmit = jest.fn();
    const { rerender } = render(<RegistrationForm event={event} publicForm onSubmit={onSubmit} />);

    expect(screen.getByRole('alert')).toHaveTextContent(
      /Online UPI payment is not configured for this event yet\. Please contact the organiser\./i,
    );
    const submitBtn = screen.getByRole('button', { name: /Continue to payment/i });
    expect(submitBtn).toBeDisabled();

    // Switching to free type clears the guard and enables submit
    fireEvent.click(screen.getByRole('radio', { name: /Free Pass/i }));
    expect(screen.queryByText(/Online UPI payment is not configured/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Register/i })).toBeEnabled();

    // Organiser form disables 'Attendee pays by UPI' when !event.payment.ready
    rerender(<RegistrationForm event={event} publicForm={false} onSubmit={onSubmit} />);
    fireEvent.click(screen.getByRole('radio', { name: /Paid Pass/i }));
    const upiRadio = screen.getByRole('radio', { name: /Attendee pays by UPI/i });
    expect(upiRadio).toBeDisabled();
    expect(screen.getByText(/Set up your UPI ID under Payments/i)).toBeInTheDocument();
  });
});
