import api from './api';

/**
 * Entrances: physical gates / doors of an organization, each camera's direction
 * configuration there (role, crossing lines, inside / outside zones), its validation,
 * activation and history, and the crossings that become attendance.
 * Every call is scoped to one organization (backend: api/entrances/routes.py).
 */
const base = (orgId) => `/api/v2/organizations/${orgId}`;
const cam = (orgId, cameraId) => `${base(orgId)}/cameras/${cameraId}/entrance-config`;

export const ENTRANCE_ROLES = [
  { value: 'BOTH', label: 'Entry and exit', hint: 'Records both directions' },
  { value: 'ENTRY', label: 'Entry only', hint: 'Only people coming in are recorded' },
  { value: 'EXIT', label: 'Exit only', hint: 'Only people going out are recorded' },
  { value: 'MONITOR', label: 'Monitoring only', hint: 'Watches the area, never records attendance' },
];

export const CONFIG_STATUS = {
  not_configured: { label: 'Not configured', tone: 'ink' },
  validation_required: { label: 'Validation required', tone: 'amber' },
  configured: { label: 'Configured', tone: 'sky' },
  active: { label: 'Active', tone: 'green' },
  camera_unavailable: { label: 'Camera unavailable', tone: 'red' },
};

export const CROSSING_STATUS = {
  pending: { label: 'Waiting for other cameras', tone: 'ink' },
  recorded: { label: 'Recorded', tone: 'green' },
  uncertain: { label: 'Needs review', tone: 'amber' },
  dismissed: { label: 'Dismissed', tone: 'ink' },
  ignored: { label: 'Not recorded', tone: 'ink' },
  test: { label: 'Test', tone: 'sky' },
};

export const UNCERTAIN_REASONS = {
  conflicting_directions: 'The cameras disagree on the direction',
  conflicting_directions_after_record: 'Another camera disagreed after it was recorded',
  stale_footage: 'Delayed footage: the camera was far behind',
  employee_inactive: 'Employee is no longer active',
  attendance_disabled_for_camera: 'Attendance is off for this camera',
  attendance_module_off: 'Employee attendance is not enabled',
};

export const entrancesService = {
  overview: async (orgId) => (await api.get(`${base(orgId)}/entrances/overview`)).data,
  create: async (orgId, payload) => (await api.post(`${base(orgId)}/entrances`, payload)).data,
  update: async (orgId, entranceId, payload) => (await api.put(`${base(orgId)}/entrances/${entranceId}`, payload)).data,
  remove: async (orgId, entranceId) => (await api.delete(`${base(orgId)}/entrances/${entranceId}`)).data,

  getConfig: async (orgId, cameraId) => (await api.get(cam(orgId, cameraId))).data,
  saveConfig: async (orgId, cameraId, entranceId, config) =>
    (await api.put(cam(orgId, cameraId), { entrance_id: entranceId, config })).data,
  removeConfig: async (orgId, cameraId) => (await api.delete(cam(orgId, cameraId))).data,
  validate: async (orgId, cameraId, samples) => (await api.post(`${cam(orgId, cameraId)}/validate`, { samples })).data,
  testCrossings: async (orgId, cameraId) => (await api.get(`${cam(orgId, cameraId)}/test-crossings`)).data,
  confirmLiveTest: async (orgId, cameraId, crossingIds) =>
    (await api.post(`${cam(orgId, cameraId)}/confirm-live-test`, { crossing_ids: crossingIds })).data,
  activate: async (orgId, cameraId) => (await api.post(`${cam(orgId, cameraId)}/activate`)).data,
  deactivate: async (orgId, cameraId) => (await api.post(`${cam(orgId, cameraId)}/deactivate`)).data,
  history: async (orgId, cameraId) => (await api.get(`${cam(orgId, cameraId)}/history`)).data,

  crossings: async (orgId, params = {}) => (await api.get(`${base(orgId)}/entrance-crossings`, { params })).data,
  crossing: async (orgId, crossingId) => (await api.get(`${base(orgId)}/entrance-crossings/${crossingId}`)).data,
  review: async (orgId, crossingId, payload) =>
    (await api.post(`${base(orgId)}/entrance-crossings/${crossingId}/review`, payload)).data,
};

export default entrancesService;
