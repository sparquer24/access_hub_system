import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import AlertAssignModal from './AlertAssignModal';
import { visitorService } from '../../../services/visitorService';
import { departmentsService, locationsService } from '../../../services/organizationsService';

jest.mock('../../../services/visitorService', () => ({
  visitorService: {
    assignAlerts: jest.fn(),
    getVisitorsByOrganization: jest.fn(),
    searchVisitors: jest.fn(),
  },
}));

jest.mock('../../../services/organizationsService', () => ({
  departmentsService: { list: jest.fn() },
  employeesService: { list: jest.fn() },
  locationsService: { list: jest.fn() },
}));

jest.mock('../../common/FaceAngleCapture', () => () => <div data-testid="mock-face-angle-capture" />);

const makeAlerts = (n) => Array.from({ length: n }, (_, i) => ({
  id: `a${i + 1}`,
  personType: 'unknown',
  visitorId: null,
  employeeId: null,
  alertType: 'unknown_visitor',
  annotatedImageBase64: `img${i + 1}`,
  cameraName: `Cam ${i + 1}`,
}));

const renderModal = (alerts) => render(
  <AlertAssignModal open organizationId="org1" alerts={alerts} onClose={jest.fn()} onAssigned={jest.fn()} />
);

beforeEach(() => {
  jest.clearAllMocks();
  departmentsService.list.mockResolvedValue({ data: [] });
  locationsService.list.mockResolvedValue({ data: [] });
  visitorService.assignAlerts.mockResolvedValue({ data: {} });
});

test('9 selected alerts fill the CCTV angle slots and are all sent with their slot', async () => {
  renderModal(makeAlerts(9));

  // Display photo stays front view; the other 8 take the first 8 slots
  expect(screen.getByText('(8 of 10 set)')).toBeInTheDocument();
  expect(screen.getAllByAltText(/from alert$/)).toHaveLength(8);
  expect(screen.getByAltText('Turn left from alert')).toHaveAttribute('src', 'data:image/jpeg;base64,img2');
  // The last two slots are still open for uploads
  expect(screen.getByLabelText('Upload Glasses / cap / mask photo')).toBeInTheDocument();
  expect(screen.getByLabelText('Upload Walking / motion blur photo')).toBeInTheDocument();

  fireEvent.change(screen.getByPlaceholderText('e.g. Ravi Kumar'), { target: { value: 'Ravi' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save & Apply' }));

  await waitFor(() => expect(visitorService.assignAlerts).toHaveBeenCalled());
  const payload = visitorService.assignAlerts.mock.calls[0][1];
  expect(payload.alert_ids).toHaveLength(9);
  expect(payload.primary_alert_id).toBe('a1');
  expect(payload.alert_angle_tags).toEqual({
    a2: 'left', a3: 'right', a4: 'up', a5: 'down',
    a6: 'three_quarter', a7: 'overhead', a8: 'night_ir', a9: 'far_view',
  });
});

test('moving an alert to a taken slot frees the other alert, removing empties the slot', () => {
  renderModal(makeAlerts(3));
  expect(screen.getByText('(2 of 10 set)')).toBeInTheDocument();

  // a3 (Turn right) moves to Turn left; a2 drops back to the general view
  fireEvent.change(screen.getByLabelText('Angle tag for alert Cam 3'), { target: { value: 'left' } });
  expect(screen.getByAltText('Turn left from alert')).toHaveAttribute('src', 'data:image/jpeg;base64,img3');
  expect(screen.getByLabelText('Angle tag for alert Cam 2')).toHaveValue('auto');
  expect(screen.getByText('(1 of 10 set)')).toBeInTheDocument();

  fireEvent.click(screen.getByLabelText('Remove alert photo from Turn left'));
  expect(screen.getByText('(0 of 10 set)')).toBeInTheDocument();
  expect(screen.getByLabelText('Upload Turn left photo')).toBeInTheDocument();
});

test('choosing another display photo swaps slots with the old one', () => {
  renderModal(makeAlerts(2));
  fireEvent.click(screen.getAllByTitle('Click to mark as display photo')[0]);
  expect(screen.getByAltText('Turn left from alert')).toHaveAttribute('src', 'data:image/jpeg;base64,img1');
  expect(screen.getByLabelText('Angle tag for alert Cam 2')).toHaveValue('auto');
});
