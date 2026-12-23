import React from 'react';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import OrganizationAlertsTab from './OrganizationAlertsTab';
import { visitorService } from '../../../services/visitorService';
import {
  departmentsService,
  employeesService,
  locationsService,
} from '../../../services/organizationsService';

jest.mock('../../../services/visitorService', () => ({
  visitorService: {
    getAlerts: jest.fn(),
    acknowledgeAlert: jest.fn(),
    bulkAcknowledgeAlerts: jest.fn(),
    assignAlerts: jest.fn(),
    clearReviewedPhotos: jest.fn(),
    getVisitorsByOrganization: jest.fn(),
    searchVisitors: jest.fn(),
  },
}));

jest.mock('../../../services/organizationsService', () => ({
  departmentsService: { list: jest.fn() },
  employeesService: { list: jest.fn() },
  locationsService: { list: jest.fn() },
}));

jest.mock('../../../services/socketService', () => ({
  socketService: {
    connect: jest.fn(),
    subscribeToAlerts: jest.fn(),
    on: jest.fn(),
    off: jest.fn(),
  },
}));

jest.mock('../../common/FaceAngleCapture', () => ({ onChange, onDone }) => (
  <div data-testid="mock-face-angle-capture">
    <button
      type="button"
      onClick={() => onChange({ left: { image: 'data:image/jpeg;base64,LEFTIMG', check: null } })}
    >
      Capture left mock
    </button>
    <button type="button" onClick={onDone}>Finish angles</button>
  </div>
));

const mockSuccess = jest.fn();
const mockError = jest.fn();
jest.mock('../../../contexts/ToastContext', () => ({
  useToast: () => ({ success: mockSuccess, error: mockError }),
}));

const sampleAlerts = [
  {
    id: 'a1',
    alert_type: 'unknown_visitor',
    alert_status: 'yet_to_handle',
    severity: 'critical',
    person_type: 'unknown',
    name: 'Unknown person',
    camera_name: 'Main Gate',
    location_id: 'loc-1',
    location_name: 'HQ',
    floor: 'Ground Floor',
    alert_time: '2026-12-23T06:00:00Z',
    annotated_image_base64: 'abc123',
  },
  {
    id: 'a2',
    alert_type: 'unknown_visitor',
    alert_status: 'yet_to_handle',
    severity: 'critical',
    person_type: 'unknown',
    name: 'Unknown person',
    camera_name: 'Lobby Cam',
    location_id: 'loc-1',
    location_name: 'HQ',
    floor: 'Ground Floor',
    alert_time: '2026-12-23T06:05:00Z',
    annotated_image_base64: 'def456',
  },
];

beforeEach(() => {
  jest.clearAllMocks();
  visitorService.getAlerts.mockResolvedValue({
    data: { alerts: sampleAlerts, total: 2, count: 2 },
  });
  departmentsService.list.mockResolvedValue({
    data: { items: [{ id: 'dept-1', name: 'Engineering' }] },
  });
  locationsService.list.mockResolvedValue({
    data: { items: [{ id: 'loc-1', name: 'HQ', floor: 'Ground Floor' }] },
  });
  employeesService.list.mockResolvedValue({
    data: {
      items: [
        {
          id: 'emp-1',
          full_name: 'Asha Rao',
          employee_code: 'EMP-001',
          department: { name: 'Engineering' },
          face_enrollment_status: 'enrolled',
        },
      ],
    },
  });
  visitorService.getVisitorsByOrganization.mockResolvedValue({
    data: { items: [] },
  });
});

test('selects multiple alerts and marks them reviewed in bulk', async () => {
  visitorService.bulkAcknowledgeAlerts.mockResolvedValue({ data: { updated: 2, ids: ['a1', 'a2'] } });
  render(<OrganizationAlertsTab organizationId="org-1" canClean canAssign />);

  await screen.findByText(/Main Gate/);
  fireEvent.click(screen.getByLabelText(/Select all/i));

  const bar = screen.getByRole('region', { name: 'Bulk alert actions' });
  expect(within(bar).getByText('2')).toBeInTheDocument();
  fireEvent.click(within(bar).getByRole('button', { name: /Mark reviewed/i }));

  await waitFor(() => {
    expect(visitorService.bulkAcknowledgeAlerts).toHaveBeenCalledWith('org-1', ['a1', 'a2']);
  });
});

test('assigns selected alerts as a new visitor with check-in and face enrollment', async () => {
  visitorService.assignAlerts.mockResolvedValue({
    data: { person_name: 'Ravi Kumar', alerts_updated: 2, enrollment_started: true, visit_created: true },
  });
  render(<OrganizationAlertsTab organizationId="org-1" canAssign />);

  await screen.findByText(/Main Gate/);
  fireEvent.click(screen.getByLabelText(/Select all/i));
  fireEvent.click(screen.getByRole('button', { name: 'Make Visitor' }));

  const nameInput = await screen.findByLabelText(/Visitor Name/i);
  fireEvent.change(nameInput, { target: { value: 'Ravi Kumar' } });
  fireEvent.click(screen.getByRole('button', { name: /Save & Apply/i }));

  await waitFor(() => {
    expect(visitorService.assignAlerts).toHaveBeenCalledWith('org-1', expect.objectContaining({
      alert_ids: ['a1', 'a2'],
      action: 'new_visitor',
      name: 'Ravi Kumar',
      check_in_today: true,
      enroll_face: true,
      mark_reviewed: true,
    }));
  });
});

test('links selected alert to an existing employee', async () => {
  visitorService.assignAlerts.mockResolvedValue({
    data: { person_name: 'Asha Rao', alerts_updated: 1, enrollment_started: true },
  });
  render(<OrganizationAlertsTab organizationId="org-1" canAssign />);

  await screen.findByText(/Main Gate/);
  const linkButtons = screen.getAllByRole('button', { name: 'Link' });
  fireEvent.click(linkButtons[0]);

  const empRow = await screen.findByText('Asha Rao');
  fireEvent.click(empRow);
  fireEvent.click(screen.getByRole('button', { name: /Save & Apply/i }));

  await waitFor(() => {
    expect(visitorService.assignAlerts).toHaveBeenCalledWith('org-1', expect.objectContaining({
      alert_ids: ['a1'],
      action: 'existing_employee',
      employee_id: 'emp-1',
      enroll_face: true,
      mark_reviewed: true,
    }));
  });
});

test('switches to table view and filters by person type', async () => {
  render(<OrganizationAlertsTab organizationId="org-1" canAssign />);

  await screen.findByText(/Main Gate/);
  fireEvent.click(screen.getByTitle('Table view'));
  expect(screen.getByRole('table')).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Filter by person type'), { target: { value: 'unknown' } });
  await waitFor(() => {
    expect(visitorService.getAlerts).toHaveBeenCalledWith('org-1', expect.objectContaining({
      person_type: 'unknown',
    }));
  });
});

test('blocks assigning alerts without a face, unclear-face/spoof, or already-identified people', async () => {
  visitorService.getAlerts.mockResolvedValue({
    data: {
      alerts: [
        {
          id: 'no-photo',
          alert_type: 'unknown_visitor',
          alert_status: 'yet_to_handle',
          severity: 'critical',
          person_type: 'unknown',
          name: 'Unknown person',
          camera_name: 'Gate No Photo',
          annotated_image_base64: null,
        },
        {
          id: 'unclear',
          alert_type: 'person_unverified',
          alert_status: 'yet_to_handle',
          severity: 'info',
          person_type: 'unknown',
          name: 'Person detected',
          camera_name: 'Gate Unclear',
          annotated_image_base64: 'xyz',
        },
        {
          id: 'spoof',
          alert_type: 'spoof',
          alert_status: 'yet_to_handle',
          severity: 'critical',
          person_type: 'unknown',
          name: 'Spoof attempt',
          camera_name: 'Gate Spoof',
          annotated_image_base64: 'xyz',
        },
        {
          id: 'known-emp',
          alert_type: 'restricted_zone',
          alert_status: 'yet_to_handle',
          severity: 'critical',
          person_type: 'employee',
          employee_id: 'emp-1',
          name: 'Asha Rao',
          camera_name: 'Server Room',
          annotated_image_base64: 'xyz',
        },
      ],
      total: 4,
      count: 4,
    },
  });

  render(<OrganizationAlertsTab organizationId="org-1" canAssign />);
  await screen.findByText(/Gate No Photo/);

  // None of these 4 alerts should expose Visitor / Employee / Link actions
  expect(screen.queryByRole('button', { name: 'Visitor' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Employee' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Link' })).toBeNull();

  // Bulk bar also disables/hides assignment buttons
  fireEvent.click(screen.getByLabelText(/Select all/i));
  expect(screen.getByText('No unidentified face alerts selected to assign')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Make Visitor/i })).toBeNull();
  expect(screen.queryByRole('button', { name: /Make Employee/i })).toBeNull();
  expect(screen.queryByRole('button', { name: /Link Existing/i })).toBeNull();
});

test('captures and sends face angles when assigning an employee or visitor', async () => {
  visitorService.assignAlerts.mockResolvedValue({
    data: { person_name: 'Priya Sharma', alerts_updated: 1, enrollment_started: true },
  });
  render(<OrganizationAlertsTab organizationId="org-1" canAssign />);

  await screen.findByText(/Main Gate/);
  fireEvent.click(screen.getAllByRole('button', { name: 'Employee' })[0]);

  const nameInput = await screen.findByLabelText(/Full Name/i);
  fireEvent.change(nameInput, { target: { value: 'Priya Sharma' } });

  fireEvent.click(screen.getByRole('button', { name: /Capture live from desk camera/i }));
  fireEvent.click(await screen.findByRole('button', { name: 'Capture left mock' }));
  fireEvent.click(screen.getByRole('button', { name: 'Finish angles' }));

  expect(screen.getByText(/1 additional angle ready to enroll with this employee/i)).toBeInTheDocument();

  // Tag the alert snapshot itself as an overhead CCTV view
  fireEvent.change(screen.getByLabelText(/Angle tag for alert Main Gate/i), { target: { value: 'overhead' } });

  fireEvent.click(screen.getByRole('button', { name: /Save & Apply/i }));

  await waitFor(() => {
    expect(visitorService.assignAlerts).toHaveBeenCalledWith('org-1', expect.objectContaining({
      alert_ids: ['a1'],
      action: 'new_employee',
      full_name: 'Priya Sharma',
      enroll_face: true,
      face_angles: { left: 'data:image/jpeg;base64,LEFTIMG' },
      alert_angle_tags: { a1: 'overhead' },
    }));
  });
});
