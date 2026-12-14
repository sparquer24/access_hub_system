import React, { useState } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { message } from 'antd';
import EventPaymentsDrawer from './EventPaymentsDrawer';
import UpiPayment, { PaymentReceipt } from './UpiPayment';
import { loadRazorpayCheckout } from './RazorpayPayment';
import PassCard from './PassCard';
import RegistrationForm from './RegistrationForm';
import usePassPolling from './usePassPolling';
import { eventsService, publicEventsService } from '../../services/eventsService';
import * as eventUtils from './eventUtils';

jest.mock('../../services/eventsService', () => {
  const actual = jest.requireActual('../../services/eventsService');
  return {
    ...actual,
    eventsService: {
      paymentSettings: jest.fn(),
      updatePaymentSettings: jest.fn(),
    },
    publicEventsService: {
      pass: jest.fn(),
      submitPayment: jest.fn(),
      createGatewayOrder: jest.fn(),
      verifyGatewayPayment: jest.fn(),
      syncGatewayPayment: jest.fn(),
    },
  };
});

jest.mock('antd', () => {
  const actual = jest.requireActual('antd');
  return {
    ...actual,
    Drawer: ({ open, title, footer, children }) => (
      open ? (
        <div role="dialog" aria-label={title}>
          <div>{children}</div>
          <div>{footer}</div>
        </div>
      ) : null
    ),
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

const razorpayPass = (overrides = {}) => ({
  registration_number: 'AH7K2M9',
  status: 'PENDING',
  participant_count: 1,
  participants: ['Asha Rao'],
  contact_name: 'Asha Rao',
  contact_email: 'asha@example.com',
  contact_phone: '+919876543210',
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
    provider: 'RAZORPAY',
    currency: 'INR',
    unit_price: 1000,
    participant_count: 1,
    fee: 1000,
    tax: 180,
    tax_rate: 18,
    total: 1180,
    due_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    gateway: {
      provider: 'RAZORPAY',
      key_id: 'rzp_test_abc123',
      order_id: 'order_test_001',
      amount_paise: 118000,
      currency: 'INR',
      test_mode: true,
      qr_image_url: 'https://rzp.io/i/qr_test_001',
    },
  },
  ...overrides,
});

const GatewayHarness = ({ initialPass, token = 'tok-rzp-1', pdf }) => {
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
      <PassCard pass={pass} link="https://example.com/pass/tok-rzp-1" autoDownload pdf={pdf} />
      <PaymentReceipt payment={pass.payment} status={pass.status} />
    </div>
  );
};

describe('Razorpay dual-provider UI & EventPaymentsDrawer', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    sessionStorage.clear();
    jest.spyOn(eventUtils, 'copyText').mockResolvedValue(true);
    jest.spyOn(eventUtils, 'saveBlob').mockImplementation(() => {});
    delete window.Razorpay;
  });

  afterEach(() => {
    jest.restoreAllMocks();
    delete window.Razorpay;
  });

  test('EventPaymentsDrawer switches between Direct UPI and Razorpay and preserves masked secrets', async () => {
    eventsService.paymentSettings.mockResolvedValue({
      data: {
        payment_provider: 'UPI',
        upi_id: 'conf@okaxis',
        payee_name: 'SPARQUER',
        gst_rate: 18,
        gstin: '',
        instructions: '',
        gateway_key_id: 'rzp_test_oldkey',
        gateway_key_secret_set: true,
        gateway_key_secret_mask: '9876',
        gateway_webhook_secret_set: true,
        gateway_webhook_secret_mask: '4321',
        env_gateway_ready: true,
      },
    });
    eventsService.updatePaymentSettings.mockResolvedValue({
      data: { payment_provider: 'RAZORPAY', ready: true, gst_rate: 18 },
    });

    const onSaved = jest.fn();
    const onClose = jest.fn();
    render(<EventPaymentsDrawer orgId="org-1" open onClose={onClose} onSaved={onSaved} />);

    // Starts on Direct UPI with sample QR
    await waitFor(() => expect(screen.getByLabelText(/UPI ID/i)).toHaveValue('conf@okaxis'));
    expect(screen.getByTestId('mock-qr')).toBeInTheDocument();

    // Switch to Razorpay radio card
    fireEvent.click(screen.getByRole('radio', { name: /Razorpay/i }));

    expect(screen.getByText(/Razorpay fallback credentials are configured/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Razorpay Key ID/i)).toHaveValue('rzp_test_oldkey');
    expect(screen.getByText('Saved (••••9876)')).toBeInTheDocument();
    expect(screen.getByText('Saved (••••4321)')).toBeInTheDocument();
    expect(screen.getByText(/\/api\/v2\/public\/webhooks\/razorpay/)).toBeInTheDocument();
    expect(screen.queryByTestId('mock-qr')).not.toBeInTheDocument();

    // Copy webhook URL
    fireEvent.click(screen.getByRole('button', { name: 'Copy Webhook URL' }));
    await waitFor(() => expect(eventUtils.copyText).toHaveBeenCalledWith(expect.stringMatching(/\/api\/v2\/public\/webhooks\/razorpay$/)));

    // Save with blank Key Secret keeps existing (does not send empty secret)
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(eventsService.updatePaymentSettings).toHaveBeenCalledTimes(1));

    const savedPayload = eventsService.updatePaymentSettings.mock.calls[0][1];
    expect(savedPayload.payment_provider).toBe('RAZORPAY');
    expect(savedPayload.gateway_key_id).toBe('rzp_test_oldkey');
    expect(savedPayload).not.toHaveProperty('gateway_key_secret');
    expect(savedPayload).not.toHaveProperty('gateway_webhook_secret');
    expect(onSaved).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  test('EventPaymentsDrawer supports clearing saved secrets', async () => {
    eventsService.paymentSettings.mockResolvedValue({
      data: {
        payment_provider: 'RAZORPAY',
        upi_id: '',
        payee_name: '',
        gst_rate: 18,
        gstin: '',
        instructions: '',
        gateway_key_id: 'rzp_test_oldkey',
        gateway_key_secret_set: true,
        gateway_key_secret_mask: '9876',
        gateway_webhook_secret_set: true,
        gateway_webhook_secret_mask: '4321',
        env_gateway_ready: true,
      },
    });
    eventsService.updatePaymentSettings.mockResolvedValue({ data: { payment_provider: 'RAZORPAY', ready: true } });

    render(<EventPaymentsDrawer orgId="org-1" open onClose={jest.fn()} onSaved={jest.fn()} />);
    await waitFor(() => expect(screen.getByText('Saved (••••9876)')).toBeInTheDocument());

    const clearButtons = screen.getAllByRole('button', { name: 'Clear' });
    fireEvent.click(clearButtons[0]);
    expect(screen.getByText('Will clear on save')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(eventsService.updatePaymentSettings).toHaveBeenCalledTimes(1));
    expect(eventsService.updatePaymentSettings.mock.calls[0][1]).toMatchObject({
      clear_gateway_secret: true,
    });
  });

  test('loadRazorpayCheckout cleans up failed script tag so retries succeed, and handlePayNow handles PENDING approval', async () => {
    // 1. Simulate script load failure then retry success
    const firstAttempt = loadRazorpayCheckout();
    const firstScript = document.querySelector('script[src="https://checkout.razorpay.com/v1/checkout.js"]');
    expect(firstScript).toBeInTheDocument();
    fireEvent(firstScript, new Event('error'));
    await expect(firstAttempt).rejects.toThrow(/Could not load Razorpay Checkout/i);
    expect(document.querySelector('script[src="https://checkout.razorpay.com/v1/checkout.js"]')).not.toBeInTheDocument();

    const secondAttempt = loadRazorpayCheckout();
    const secondScript = document.querySelector('script[src="https://checkout.razorpay.com/v1/checkout.js"]');
    expect(secondScript).toBeInTheDocument();
    const mockRzpCtor = jest.fn();
    window.Razorpay = mockRzpCtor;
    fireEvent(secondScript, new Event('load'));
    await expect(secondAttempt).resolves.toBe(mockRzpCtor);

    // 2. Verify PENDING (requires_approval) post-payment toast message
    const duePass = razorpayPass();
    const pendingApprovalPass = razorpayPass({
      status: 'PENDING',
      awaiting_approval: true,
      requires_approval: true,
      qr: null,
      pdf_available: false,
      payment: { ...duePass.payment, status: 'PAID', method: 'RAZORPAY', reference: 'pay_Approval01' },
    });
    publicEventsService.createGatewayOrder.mockResolvedValue({ data: duePass });
    publicEventsService.verifyGatewayPayment.mockResolvedValue({ data: pendingApprovalPass });

    let capturedOptions = null;
    window.Razorpay = jest.fn((opts) => {
      capturedOptions = opts;
      return { open: jest.fn(), on: jest.fn() };
    });

    const pdfMock = jest.fn();
    render(
      <MemoryRouter>
        <GatewayHarness initialPass={duePass} pdf={pdfMock} />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /Pay ₹1,180 now \(UPI \/ Card \/ Netbanking\)/i }));
    await waitFor(() => expect(window.Razorpay).toHaveBeenCalledTimes(1));

    await act(async () => {
      await capturedOptions.handler({
        razorpay_order_id: 'order_test_001',
        razorpay_payment_id: 'pay_Approval01',
        razorpay_signature: 'sig_ok',
      });
    });

    expect(message.success).toHaveBeenCalledWith('Payment received! Waiting for organiser approval.');
    expect(pdfMock).not.toHaveBeenCalled();
  });

  test('RazorpayPayment creates order, opens Razorpay Checkout, verifies signature, and triggers PassCard autoDownload + PaymentReceipt', async () => {
    const duePass = razorpayPass();
    const confirmedPass = razorpayPass({
      status: 'CONFIRMED',
      qr: 'SIGNED_QR_PAYLOAD',
      pdf_available: true,
      payment: {
        ...duePass.payment,
        status: 'PAID',
        method: 'RAZORPAY',
        reference: 'pay_RzpTest001',
        verified_at: '2027-01-10T08:00:00Z',
        payee_name: 'SPARQUER',
        gstin: '36AABCS1429B1ZB',
      },
    });

    publicEventsService.createGatewayOrder.mockResolvedValue({ data: duePass });
    publicEventsService.verifyGatewayPayment.mockResolvedValue({ data: confirmedPass });

    let capturedOptions = null;
    const openMock = jest.fn();
    window.Razorpay = jest.fn((opts) => {
      capturedOptions = opts;
      return { open: openMock, on: jest.fn() };
    });

    const pdfMock = jest.fn().mockResolvedValue({ data: new Blob(['pdf']), headers: {} });
    render(
      <MemoryRouter>
        <GatewayHarness initialPass={duePass} pdf={pdfMock} />
      </MemoryRouter>,
    );

    // Renders Test Mode badge, dynamic QR image, and primary Pay CTA
    expect(screen.getByText('Test Mode')).toBeInTheDocument();
    expect(screen.getByAltText('Razorpay UPI QR code')).toHaveAttribute('src', 'https://rzp.io/i/qr_test_001');

    fireEvent.click(screen.getByRole('button', { name: /Pay ₹1,180 now \(UPI \/ Card \/ Netbanking\)/i }));

    await waitFor(() => expect(publicEventsService.createGatewayOrder).toHaveBeenCalledWith('tok-rzp-1'));
    await waitFor(() => expect(window.Razorpay).toHaveBeenCalledTimes(1));
    expect(openMock).toHaveBeenCalledTimes(1);
    expect(capturedOptions).toMatchObject({
      key: 'rzp_test_abc123',
      amount: 118000,
      currency: 'INR',
      name: 'Tech Conf',
      description: 'Registration AH7K2M9',
      order_id: 'order_test_001',
      prefill: {
        name: 'Asha Rao',
        email: 'asha@example.com',
        contact: '+919876543210',
      },
    });

    // Simulate Razorpay Checkout handler callback
    await act(async () => {
      await capturedOptions.handler({
        razorpay_order_id: 'order_test_001',
        razorpay_payment_id: 'pay_RzpTest001',
        razorpay_signature: 'sig_hmac_valid',
      });
    });

    await waitFor(() => expect(publicEventsService.verifyGatewayPayment).toHaveBeenCalledWith('tok-rzp-1', {
      razorpay_order_id: 'order_test_001',
      razorpay_payment_id: 'pay_RzpTest001',
      razorpay_signature: 'sig_hmac_valid',
    }));

    await waitFor(() => expect(screen.getByText('Payment received')).toBeInTheDocument());
    expect(screen.getByText(/Paid online \(Razorpay\)/)).toBeInTheDocument();
    expect(screen.getByText(/Ref\. pay_RzpTest001/)).toBeInTheDocument();
    expect(screen.getByRole('article', { name: /Event pass AH7K2M9/i })).toBeInTheDocument();
    await waitFor(() => expect(pdfMock).toHaveBeenCalledWith('a4'));
    expect(message.success).toHaveBeenCalledWith('Payment confirmed! Issuing your pass…');
  });

  test('RazorpayPayment Check confirmation status syncs via syncGatewayPayment', async () => {
    const duePass = razorpayPass();
    const confirmedPass = razorpayPass({
      status: 'CONFIRMED',
      qr: 'SIGNED_QR_PAYLOAD',
      pdf_available: true,
      payment: {
        ...duePass.payment,
        status: 'PAID',
        method: 'RAZORPAY',
        reference: 'pay_Sync001',
      },
    });

    publicEventsService.syncGatewayPayment
      .mockResolvedValueOnce({ data: duePass })
      .mockResolvedValueOnce({ data: confirmedPass });

    const pdfMock = jest.fn().mockResolvedValue({ data: new Blob(['pdf']), headers: {} });
    render(
      <MemoryRouter>
        <GatewayHarness initialPass={duePass} pdf={pdfMock} />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /Check confirmation status/i }));
    await waitFor(() => expect(publicEventsService.syncGatewayPayment).toHaveBeenCalledWith('tok-rzp-1'));
    await waitFor(() => expect(message.info).toHaveBeenCalledWith(expect.stringMatching(/Payment not confirmed yet/i)));
    const checkBtn = await screen.findByRole('button', { name: /Check confirmation status/i });

    fireEvent.click(checkBtn);
    await waitFor(() => expect(screen.getByText('Payment received')).toBeInTheDocument());
    expect(screen.getByText(/Paid online \(Razorpay\)/)).toBeInTheDocument();
    await waitFor(() => expect(pdfMock).toHaveBeenCalledWith('a4'));
  });

  test('RegistrationForm shows Razorpay copy for public attendees and organiser mode', () => {
    const event = {
      payment: { currency: 'INR', gst_rate: 18, ready: true, provider: 'RAZORPAY' },
      form_fields: { email: { enabled: true, required: false }, phone: { enabled: true, required: true } },
      registration_types: [
        { id: 't-paid', name: 'Paid Pass', kind: 'INDIVIDUAL', price: 1000, min_participants: 1, max_participants_per_registration: 1, is_active: true, is_full: false },
      ],
    };

    const { rerender } = render(<RegistrationForm event={event} publicForm onSubmit={jest.fn()} />);
    expect(
      screen.getByText(/You pay online on the next step \(UPI QR, cards, or netbanking\)\. Your QR pass is issued automatically once payment succeeds\./i),
    ).toBeInTheDocument();

    rerender(<RegistrationForm event={event} publicForm={false} onSubmit={jest.fn()} />);
    expect(screen.getByRole('radio', { name: /Attendee pays online \(Razorpay\)/i })).toBeEnabled();
  });
});

describe('Razorpay payment edge cases: retries, backup check, failures and refunds', () => {
  const payButton = () => screen.getByRole('button', { name: /Pay ₹1,180 now/i });
  const confirmedPass = () => razorpayPass({
    status: 'CONFIRMED',
    qr: 'SIGNED_QR_PAYLOAD',
    pdf_available: true,
    payment: { ...razorpayPass().payment, status: 'PAID', method: 'RAZORPAY', reference: 'pay_Edge01', gateway: undefined },
  });

  const openCheckout = async (duePass) => {
    let options = null;
    let failedHandler = null;
    window.Razorpay = jest.fn((opts) => {
      options = opts;
      return { open: jest.fn(), on: (name, fn) => { if (name === 'payment.failed') failedHandler = fn; } };
    });
    publicEventsService.createGatewayOrder.mockResolvedValue({ data: duePass });
    render(
      <MemoryRouter>
        <GatewayHarness initialPass={duePass} pdf={jest.fn().mockResolvedValue({ data: new Blob(['pdf']), headers: {} })} />
      </MemoryRouter>,
    );
    fireEvent.click(payButton());
    await waitFor(() => expect(window.Razorpay).toHaveBeenCalledTimes(1));
    return { options, failed: () => failedHandler };
  };

  const checkoutResponse = { razorpay_order_id: 'order_test_001', razorpay_payment_id: 'pay_Edge01', razorpay_signature: 'sig' };

  beforeEach(() => {
    jest.clearAllMocks();
    delete window.Razorpay;
  });

  test('a verify call that hits a server error is retried', async () => {
    const duePass = razorpayPass();
    publicEventsService.verifyGatewayPayment
      .mockRejectedValueOnce({ response: { status: 503, data: { message: 'Service unavailable' } } })
      .mockResolvedValueOnce({ data: confirmedPass() });
    const { options } = await openCheckout(duePass);
    expect(options.retry).toEqual({ enabled: true, max_count: 4 });
    expect(options.timeout).toBeGreaterThan(60);

    await act(async () => { await options.handler(checkoutResponse); });
    expect(publicEventsService.verifyGatewayPayment).toHaveBeenCalledTimes(2);
    expect(await screen.findByText('Payment received')).toBeInTheDocument();
  });

  test('when verify is refused the backup check runs, and an unconfirmed payment blocks paying again', async () => {
    const duePass = razorpayPass();
    publicEventsService.verifyGatewayPayment.mockRejectedValue({
      response: { status: 400, data: { error_code: 'BAD_SIGNATURE', message: 'Payment signature verification failed.' } },
    });
    publicEventsService.syncGatewayPayment.mockResolvedValue({ data: duePass });
    const { options } = await openCheckout(duePass);

    await act(async () => { await options.handler(checkoutResponse); });
    expect(publicEventsService.verifyGatewayPayment).toHaveBeenCalledTimes(1); // a 4xx is not retried
    expect(publicEventsService.syncGatewayPayment).toHaveBeenCalledWith('tok-rzp-1');
    expect(screen.getByText(/Confirming your payment with Razorpay/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Payment being confirmed/i })).toBeDisabled();
    expect(screen.queryByAltText('Razorpay UPI QR code')).not.toBeInTheDocument();
  });

  test('an unconfirmed payment keeps being checked, then lets them pay again', async () => {
    jest.useFakeTimers();
    try {
      const duePass = razorpayPass();
      publicEventsService.verifyGatewayPayment.mockRejectedValue({ response: { status: 400, data: {} } });
      publicEventsService.syncGatewayPayment.mockResolvedValue({ data: duePass });
      const { options } = await openCheckout(duePass);
      await act(async () => { await options.handler(checkoutResponse); });
      expect(screen.getByRole('button', { name: /Payment being confirmed/i })).toBeDisabled();
      const callsBefore = publicEventsService.syncGatewayPayment.mock.calls.length;

      await act(async () => { jest.advanceTimersByTime(10 * 1000); });
      expect(publicEventsService.syncGatewayPayment.mock.calls.length).toBeGreaterThan(callsBefore);

      await act(async () => { jest.advanceTimersByTime(3 * 60 * 1000); });
      expect(payButton()).toBeEnabled();
      expect(screen.getByRole('alert')).toHaveTextContent(/couldn’t confirm a payment yet/);
    } finally {
      jest.useRealTimers();
    }
  });

  test('the backup check confirms a payment the callback could not', async () => {
    const duePass = razorpayPass();
    publicEventsService.verifyGatewayPayment.mockRejectedValue({ response: { status: 400, data: {} } });
    publicEventsService.syncGatewayPayment.mockResolvedValue({ data: confirmedPass() });
    const { options } = await openCheckout(duePass);
    await act(async () => { await options.handler(checkoutResponse); });
    expect(await screen.findByText('Payment received')).toBeInTheDocument();
    expect(message.success).toHaveBeenCalledWith('Payment confirmed! Issuing your pass…');
  });

  test('a failed payment shows Razorpay’s reason and is recorded on the server', async () => {
    const duePass = razorpayPass();
    publicEventsService.syncGatewayPayment.mockResolvedValue({ data: duePass });
    const { failed } = await openCheckout(duePass);
    act(() => {
      failed()({ error: { description: 'Payment declined by your bank', source: 'bank', reason: 'payment_declined' } });
    });
    expect(screen.getByRole('alert')).toHaveTextContent(/Payment declined by your bank/);
    expect(screen.getByRole('alert')).toHaveTextContent(/5–7 working days/);
    await waitFor(() => expect(publicEventsService.syncGatewayPayment).toHaveBeenCalledWith('tok-rzp-1'));
  });

  test('closing Checkout asks the server to check, in case they paid in a UPI app', async () => {
    const duePass = razorpayPass();
    publicEventsService.syncGatewayPayment.mockResolvedValue({ data: confirmedPass() });
    const { options } = await openCheckout(duePass);
    await act(async () => { options.modal.ondismiss(); });
    expect(await screen.findByText('Payment received')).toBeInTheDocument();
  });

  test('a 402 from verify shows the failure without the "confirming" state', async () => {
    const duePass = razorpayPass();
    publicEventsService.verifyGatewayPayment.mockRejectedValue({
      response: { status: 402, data: { error_code: 'PAYMENT_FAILED', message: 'Payment failed: Card declined' } },
    });
    publicEventsService.syncGatewayPayment.mockResolvedValue({ data: duePass });
    const { options } = await openCheckout(duePass);
    await act(async () => { await options.handler(checkoutResponse); });
    expect(screen.getByRole('alert')).toHaveTextContent('Payment failed: Card declined');
    expect(screen.queryByText(/Confirming your payment with Razorpay/)).not.toBeInTheDocument();
    expect(payButton()).toBeEnabled();
  });

  test('shows the server’s last failure, refunds, and a payment being confirmed', () => {
    const base = razorpayPass();
    const pass = razorpayPass({
      payment: {
        ...base.payment,
        refunds: [{ payment_id: 'pay_Dup1', amount: 1180, outcome: 'REFUNDED', note: 'Paid twice: this registration was already paid' }],
        gateway: { ...base.payment.gateway, last_failure: { payment_id: 'pay_F1', outcome: 'FAILED', error: 'UPI app timed out.' } },
      },
    });
    const { unmount } = render(<MemoryRouter><GatewayHarness initialPass={pass} pdf={jest.fn()} /></MemoryRouter>);
    expect(screen.getByRole('alert')).toHaveTextContent('Your last payment didn’t go through: UPI app timed out.');
    expect(screen.getByText(/A payment is being returned to you/)).toBeInTheDocument();
    expect(screen.getByText(/Paid twice/)).toBeInTheDocument();
    unmount();

    const processing = razorpayPass({ payment: { ...base.payment, gateway: { ...base.payment.gateway, processing: true } } });
    render(<MemoryRouter><GatewayHarness initialPass={processing} pdf={jest.fn()} /></MemoryRouter>);
    expect(screen.getByText(/Confirming your payment with Razorpay/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Payment being confirmed/i })).toBeDisabled();
  });

  test('a cancelled registration still shows its refund on the receipt', () => {
    const payment = { ...razorpayPass().payment, refunds: [{ payment_id: 'pay_Late1', amount: 1180, outcome: 'REFUND_PENDING', note: 'Paid for a cancelled registration' }] };
    render(<PaymentReceipt payment={payment} status="CANCELLED" />);
    expect(screen.getByText(/Refund started/)).toBeInTheDocument();
    expect(screen.getByText(/Paid for a cancelled registration/)).toBeInTheDocument();
  });
});
