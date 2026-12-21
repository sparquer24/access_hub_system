import { fireEvent, render, screen } from '@testing-library/react';
import { TaskReport, TaskTimer } from './TaskTime';
import api from '../../services/api';

jest.mock('../../services/api', () => ({ get: jest.fn(), post: jest.fn() }));

test('starts and stops the server session by id', async () => {
  api.get.mockResolvedValue({ data: { running: null, recent: [] } });
  api.post.mockResolvedValueOnce({ data: { running: { id: 'current', task: 'Review', elapsed: 0 }, recent: [] } })
    .mockResolvedValueOnce({ data: { running: null, recent: [
      { id: 'current', task: 'Review', seconds: 3661, started_at: '2026-12-01T01:00:00Z' },
    ] } });
  render(<TaskTimer />);
  fireEvent.change(await screen.findByLabelText('Task name'), { target: { value: ' Review ' } });
  fireEvent.click(screen.getByText('Start timer'));
  expect(api.post).toHaveBeenCalledWith('/api/employee/tasks/start', { task: 'Review' });
  fireEvent.click(await screen.findByText('Stop'));
  expect(api.post).toHaveBeenCalledWith('/api/employee/tasks/stop', { id: 'current' });
  expect(await screen.findByText('01:01:01')).toBeInTheDocument();
});

test('shows logged hours beyond 24 and identifies open timers separately', async () => {
  api.get.mockResolvedValue({ data: {
    start_date: '2026-12-01', end_date: '2026-12-07', timezone: 'Asia/Kolkata', seconds: 90061,
    rows: [{ employee: 'Lee', code: 'E1', task: 'Review', sessions: 5, seconds: 90061, running: true }],
  } });
  render(<TaskReport period="this_month" />);
  expect(await screen.findByText('Lee (E1)')).toBeInTheDocument();
  expect(screen.getAllByText('25:01:01')).toHaveLength(2);
  expect(screen.getByText('Running')).toBeInTheDocument();
});
