import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../../services/api';
import OnboardingQueue from './OnboardingQueue';

jest.mock('../../services/api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));

const job = { department: 'Engineering', designation: 'Engineer', employment_type: 'full_time', joining_date: '2027-01-11', shift: '', documents: ['identity'] };
const row = (over) => ({ id: 'a', version: 1, email: 'a@example.com', name: 'Asha Rao', status: 'submitted', step: 6,
  job, files: ['portrait', 'identity'], correction: null, updated_at: '2026-12-21T10:00:00Z', expires_at: '2026-12-28T10:00:00Z', ...over });
const listing = (items, extra = {}) => ({ data: { items, departments: [{ id: 'd1', name: 'Engineering' }], shifts: [], email_enabled: false, ...extra } });

beforeEach(() => jest.clearAllMocks());

test('opens on the applications that need review and lets you see the rest', async () => {
  api.get.mockResolvedValue(listing([
    row({ id: 'a', name: 'Asha Rao', status: 'submitted' }),
    row({ id: 'b', name: 'Riya Patel', status: 'invited', step: 0 }),
  ]));
  render(<OnboardingQueue organizationId="org-1" />);
  expect(await screen.findByText('1 application needs your review.')).toBeInTheDocument();
  expect(screen.getByText('Asha Rao')).toBeInTheDocument();
  expect(screen.queryByText('Riya Patel')).not.toBeInTheDocument();
  expect(api.get).toHaveBeenCalledWith('/api/v2/onboarding/organizations/org-1');

  fireEvent.change(screen.getByLabelText(/filter by status/i), { target: { value: '' } });
  expect(screen.getByText('Riya Patel')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/search/i), { target: { value: 'asha' } });
  expect(screen.queryByText('Riya Patel')).not.toBeInTheDocument();
});

test('inviting shows the personal link and the code once', async () => {
  api.get.mockResolvedValue(listing([]));
  api.post.mockResolvedValue({ data: { application: row({ id: 'n', name: 'Tara Roy', status: 'invited', step: 0 }), token: 'TOKEN123', code: '12345678' } });
  render(<OnboardingQueue organizationId="org-1" />);
  fireEvent.click(await screen.findByRole('button', { name: /invite employee/i }));

  fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: 'Tara Roy' } });
  fireEvent.change(screen.getByLabelText(/invitation email/i), { target: { value: 'tara@example.com' } });
  fireEvent.change(screen.getByLabelText(/^department/i), { target: { value: 'd1' } });
  fireEvent.change(screen.getByLabelText(/designation/i), { target: { value: 'Analyst' } });
  fireEvent.change(screen.getByLabelText(/joining date/i), { target: { value: '2027-02-02' } });
  fireEvent.click(screen.getByRole('button', { name: /create link/i }));

  await waitFor(() => expect(api.post).toHaveBeenCalled());
  const [url, body] = api.post.mock.calls[0];
  expect(url).toBe('/api/v2/onboarding/organizations/org-1');
  expect(body).toMatchObject({ name: 'Tara Roy', email: 'tara@example.com', department_id: 'd1', documents: ['identity'], email_code: false });
  expect(await screen.findByLabelText('Personal link')).toHaveTextContent(`${window.location.origin}/onboard#TOKEN123`);
  expect(screen.getByLabelText('Verification code')).toHaveTextContent('12345678');
});

test('approval needs the reviewer to confirm, then tells the parent', async () => {
  const submitted = row({ values: { full_name: 'Asha Rao', date_of_birth: '1998-06-17', gender: 'female', phone_number: '123', address: 'x', attendance: 'assistance', contact_name: 'T', relation: 'S', contact_phone: '1' }, history: [] });
  api.get.mockImplementation((path) => Promise.resolve(path.endsWith('/a') ? { data: { application: submitted } } : listing([submitted])));
  api.post.mockResolvedValue({ data: { application: { ...submitted, status: 'approved', version: 2 } } });
  const onApproved = jest.fn();
  render(<OnboardingQueue organizationId="org-1" onApproved={onApproved} />);
  fireEvent.click(await screen.findByRole('button', { name: /review asha rao/i }));

  const approve = await screen.findByRole('button', { name: /approve employee/i });
  expect(approve).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/i checked the documents/i));
  expect(approve).toBeEnabled();
  fireEvent.click(approve);
  await waitFor(() => expect(onApproved).toHaveBeenCalled());
  expect(api.post).toHaveBeenCalledWith('/api/v2/onboarding/organizations/org-1/a', { version: 1, action: 'approve', confirmed: true, resolved: undefined });
  expect(await screen.findByText('Approved', { selector: '.ob-badge' })).toBeInTheDocument();
});
