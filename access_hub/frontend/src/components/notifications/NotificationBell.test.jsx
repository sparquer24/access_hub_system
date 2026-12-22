import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { notificationsService } from '../../services/notificationsService';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { socketService } from '../../services/socketService';
import NotificationBell from './NotificationBell';

jest.mock('../../contexts/AuthContext', () => ({ useAuth: jest.fn() }));
jest.mock('../../contexts/ToastContext', () => ({ useToast: jest.fn() }));
jest.mock('../../services/socketService', () => ({
  socketService: { on: jest.fn(), off: jest.fn(), ensureOrganization: jest.fn() },
}));
jest.mock('../../services/pushService', () => ({
  PUSH_ROLES: ['org_admin'], syncPush: async () => ({ state: 'off' }), resetPushConfig: jest.fn(),
}));
jest.mock('../../services/notificationsService', () => ({
  notificationsService: { list: jest.fn(), getUnreadCount: async () => 0 },
}));

test('polling recovers missed alerts once and a review updates an open bell', async () => {
  const warning = jest.fn();
  useToast.mockReturnValue({ warning });
  useAuth.mockReturnValue({ user: { id: 'u', role: 'org_admin', organization_id: 'a' } });
  const alert = { id: 'n', organization_id: 'a', type: 'security_alert', title: 'Gate alert',
    created_at: '2026-12-01T02:00:00', data: { alert_id: 'visit' } };
  notificationsService.list.mockResolvedValueOnce({ data: { items: [], unread_count: 0 } })
    .mockResolvedValue({ data: { items: [alert], unread_count: 1 } });
  render(<MemoryRouter><NotificationBell /></MemoryRouter>);
  await waitFor(() => expect(notificationsService.list).toHaveBeenCalledTimes(1));
  expect(warning).not.toHaveBeenCalled();
  fireEvent.focus(window);
  await waitFor(() => expect(warning).toHaveBeenCalledTimes(1));
  const emit = (event, data) => socketService.on.mock.calls.find(([name]) => name === event)[1](data);
  act(() => emit('new_notification', alert));
  fireEvent.click(screen.getByLabelText('View notifications'));
  expect(warning).toHaveBeenCalledTimes(1);
  expect(await screen.findByText(/Needs review/)).toBeInTheDocument();
  await act(async () => { emit('notifications_read', { organization_id: 'a', ids: ['n'], alert_id: 'visit' }); });
  expect(screen.getByText('Reviewed')).toBeInTheDocument();
  expect(screen.queryByText(/Needs review/)).toBeNull();
});
