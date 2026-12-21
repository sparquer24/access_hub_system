import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import OrganizationAlerts from './OrganizationAlerts';
import { visitorService } from '../../../services/visitorService';

jest.mock('../../../services/apiServices', () => ({}));
jest.mock('../../../services/visitorService', () => ({ visitorService: { getAlerts: jest.fn(), clearReviewedPhotos: jest.fn() } }));
jest.mock('../../../services/socketService', () => ({
  socketService: { connect: jest.fn(), subscribeToAlerts: jest.fn(), on: jest.fn(), off: jest.fn() },
}));
jest.mock('../../../contexts/ToastContext', () => ({ useToast: () => ({ success: jest.fn() }) }));

test('category and local day combine and clear without changing the global count', async () => {
  const count = jest.fn();
  visitorService.getAlerts.mockResolvedValue({ data: { alerts: [], total: 0, count: 7 } });
  render(<OrganizationAlerts organizationId="org" showActivityLog={false} onAlertCountChange={count} />);
  fireEvent.change(screen.getByLabelText('Issue category'), { target: { value: 'Face unclear' } });
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-12-21' } });
  expect(screen.getByLabelText('Through').value).toBe('2026-12-21');
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-12-25' } });
  fireEvent.change(screen.getByLabelText('Search people'), { target: { value: ' Ravi ' } });
  await screen.findByText('No alerts match these filters.');
  await waitFor(() => expect(visitorService.getAlerts).toHaveBeenCalledWith('org', expect.objectContaining({
    alert_types: 'person_unverified', status: 'open',
    org_from: '2026-12-21', org_to: '2026-12-25', q: 'Ravi',
  })));
  await waitFor(() => expect(count).toHaveBeenLastCalledWith(7));
  fireEvent.click(screen.getByText('Clear filters'));
  await screen.findByText('All clear. Nothing to review right now.');
  expect(visitorService.getAlerts).toHaveBeenLastCalledWith('org', {
    status: 'open', offset: 0, limit: expect.any(Number),
  });
});

test('reviewed photos require selection and confirmation', async () => {
  visitorService.getAlerts.mockResolvedValue({ data: { alerts: [
    { id: 'photo', alert_status: 'handled', annotated_image_base64: 'abc' },
  ], total: 1 } });
  const confirm = jest.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  render(<OrganizationAlerts organizationId="org" showActivityLog={false} canClean />);
  fireEvent.click(screen.getByRole('tab', { name: 'Reviewed' }));
  fireEvent.click(await screen.findByLabelText('Select photo'));
  fireEvent.click(screen.getByText('Delete selected photos (1)'));
  expect(visitorService.clearReviewedPhotos).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('Delete selected photos (1)'));
  await waitFor(() => expect(screen.queryByText('See photo')).toBeNull());
  expect(visitorService.clearReviewedPhotos).toHaveBeenCalledWith('org', ['photo']);
  confirm.mockRestore();
});
