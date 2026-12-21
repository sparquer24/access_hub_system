import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import OnboardingForm from './OnboardingForm';

const application = (over = {}) => ({
  id: 'app-1', version: 1, email: 'asha@example.com', name: 'Asha Rao', status: 'progress', step: 0,
  job: { department: 'Engineering', designation: 'Engineer', employment_type: 'full_time', joining_date: '2027-01-11', shift: '', documents: ['identity'] },
  files: [], correction: null, values: { full_name: 'Asha Rao' }, missing: {}, organization: 'Acme Works', ...over,
});

const reply = (body, status = 200) => Promise.resolve({
  ok: status < 400, status, json: () => Promise.resolve(body), blob: () => Promise.resolve(new Blob()),
});

beforeEach(() => { window.location.hash = '#token-abc'; });
afterEach(() => { jest.restoreAllMocks(); window.location.hash = ''; });

test('a link without a token is unavailable', () => {
  window.location.hash = '';
  render(<OnboardingForm />);
  expect(screen.getByRole('heading', { name: /link unavailable/i })).toBeInTheDocument();
});

test('a wrong code shows the server message and stays on the code screen', async () => {
  global.fetch = jest.fn(() => reply({ message: 'Invalid code. After five failed attempts a new link is required.' }, 401));
  render(<OnboardingForm />);
  fireEvent.change(screen.getByLabelText(/verification code/i), { target: { value: '00000000' } });
  fireEvent.click(screen.getByRole('button', { name: /continue/i }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/invalid code/i);
  expect(screen.getByLabelText(/verification code/i)).toBeInTheDocument();
});

test('verify with the code from the link, then save step 1 and move to step 2', async () => {
  const calls = [];
  global.fetch = jest.fn((url, options) => {
    calls.push([url, options]);
    if (url.endsWith('/verify')) return reply({ session: 's'.repeat(43), application: application() });
    return reply({ application: application({ version: 2, step: 1 }) });
  });
  render(<OnboardingForm />);

  // spaces typed into the code are ignored; the token comes from the #fragment, never the path
  fireEvent.change(screen.getByLabelText(/verification code/i), { target: { value: '1234 5678' } });
  fireEvent.click(screen.getByRole('button', { name: /continue/i }));
  expect(await screen.findByRole('heading', { name: /welcome to acme works/i })).toBeInTheDocument();
  expect(JSON.parse(calls[0][1].body)).toEqual({ token: 'token-abc', code: '12345678' });
  expect(calls[0][0]).not.toContain('token-abc');

  fireEvent.click(screen.getByRole('button', { name: /^start$/i }));
  expect(await screen.findByDisplayValue('Asha Rao')).toBeInTheDocument();   // prefilled from the invitation
  fireEvent.change(screen.getByLabelText(/date of birth/i), { target: { value: '1998-06-17' } });
  fireEvent.change(screen.getByLabelText(/gender/i), { target: { value: 'female' } });
  fireEvent.click(screen.getByRole('button', { name: /continue/i }));

  expect(await screen.findByRole('heading', { name: /contact & address/i })).toBeInTheDocument();
  const [url, options] = calls[1];
  expect(url).toMatch(/\/draft$/);
  expect(options.headers['X-Onboarding-Session']).toBe('s'.repeat(43));
  expect(JSON.parse(options.body)).toEqual({
    version: 1, step: 0, advance: true,
    values: { full_name: 'Asha Rao', date_of_birth: '1998-06-17', gender: 'female' },
  });
});

test('an ended session returns to the code screen instead of losing the form silently', async () => {
  global.fetch = jest.fn((url) => {
    if (url.endsWith('/verify')) return reply({ session: 's'.repeat(43), application: application() });
    return reply({ message: 'Session ended. Reopen your invitation and verify again.' }, 401);
  });
  render(<OnboardingForm />);
  fireEvent.change(screen.getByLabelText(/verification code/i), { target: { value: '12345678' } });
  fireEvent.click(screen.getByRole('button', { name: /continue/i }));
  fireEvent.click(await screen.findByRole('button', { name: /^start$/i }));
  fireEvent.change(await screen.findByLabelText(/date of birth/i), { target: { value: '1998-06-17' } });
  fireEvent.change(screen.getByLabelText(/gender/i), { target: { value: 'male' } });
  fireEvent.click(screen.getByRole('button', { name: /continue/i }));
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/session ended/i));
  expect(screen.getByLabelText(/verification code/i)).toBeInTheDocument();
});
