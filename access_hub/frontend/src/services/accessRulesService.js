import api from './api';

/**
 * Access rules: security zones (groups of cameras with one rule about who may be there),
 * the grants that let people in, and the emergency override.
 * Backend: api/access_rules/routes.py (rules engine: services/access_rules_service.py).
 * Needs Visitor Management or Access Control; admins write, security staff read.
 */
const base = (orgId) => `/api/v2/organizations/${orgId}/access`;

// Strictest first. Severities are the engine's defaults for people who are not allowed.
export const ZONE_TYPES = {
  no_entry: {
    label: 'Red zone',
    nouns: ['red zone', 'red zones'],
    tone: 'red',
    summary: 'Nobody should be here',
    hint: 'Anyone seen here raises a critical alert, unless you name them under "Who may be here".',
    defaultSeverity: 'critical',
  },
  restricted: {
    label: 'Restricted area',
    nouns: ['restricted area', 'restricted areas'],
    tone: 'amber',
    summary: 'Only the people you allow',
    hint: 'Only the departments, people and visitor types you allow. Everyone else raises a critical alert.',
    defaultSeverity: 'critical',
  },
  staff_only: {
    label: 'Staff only',
    nouns: ['staff-only zone', 'staff-only zones'],
    tone: 'sky',
    summary: 'Any employee, no visitors',
    hint: 'Every employee may be here. Visitors only where their visit allows, or if you allow them below.',
    defaultSeverity: 'warning',
  },
  public: {
    label: 'Open area',
    nouns: ['open area', 'open areas'],
    tone: 'green',
    summary: 'Anyone may be here',
    hint: 'Anyone may be here, visitors too, even before they check in. Only unknown faces, blocked people and after-hours visits alert.',
    defaultSeverity: 'warning',
  },
};
export const ZONE_TYPE_ORDER = ['no_entry', 'restricted', 'staff_only', 'public'];
export const zoneType = (policy) => ZONE_TYPES[policy] || ZONE_TYPES.staff_only;
export const isStrict = (policy) => policy === 'no_entry' || policy === 'restricted';

export const ZONE_TONES = {
  red: { badge: 'bg-red-100 text-red-800 ring-red-200', stripe: 'bg-red-500', dot: 'bg-red-500', card: 'border-red-300 bg-red-50' },
  amber: { badge: 'bg-amber-100 text-amber-800 ring-amber-200', stripe: 'bg-amber-500', dot: 'bg-amber-500', card: 'border-amber-300 bg-amber-50' },
  sky: { badge: 'bg-sky-100 text-sky-800 ring-sky-200', stripe: 'bg-sky-500', dot: 'bg-sky-500', card: 'border-sky-300 bg-sky-50' },
  green: { badge: 'bg-green-100 text-green-800 ring-green-200', stripe: 'bg-green-500', dot: 'bg-green-500', card: 'border-green-300 bg-green-50' },
};

export const ZONE_SCHEDULES = [
  { value: 'always', label: 'Any time' },
  { value: 'working_hours', label: 'Working hours' },
  { value: 'custom', label: 'Set hours' },
];

export const WEEKDAYS = [
  { value: 1, label: 'Mon' }, { value: 2, label: 'Tue' }, { value: 3, label: 'Wed' }, { value: 4, label: 'Thu' },
  { value: 5, label: 'Fri' }, { value: 6, label: 'Sat' }, { value: 7, label: 'Sun' },
];

export const SEVERITY_LABELS = { critical: 'Critical', warning: 'Warning', info: 'Info' };

// Who a grant lets in. `role` grants can exist (API) but are not offered when adding.
export const GRANT_SUBJECTS = [
  { value: 'all_employees', label: 'All employees' },
  { value: 'department', label: 'A department' },
  { value: 'employee', label: 'One employee' },
  { value: 'designation', label: 'A job title' },
  { value: 'employment_type', label: 'An employment type' },
  { value: 'visitor_type', label: 'A type of visitor' },
  { value: 'visitor', label: 'One visitor' },
];

export const EMPLOYMENT_TYPE_LABELS = {
  full_time: 'Full time', part_time: 'Part time', contract: 'Contract', intern: 'Intern',
};

// Same values as visitor registration (VisitorPreRegistration.jsx)
export const VISITOR_TYPE_LABELS = {
  guest: 'Guest', client: 'Client', vendor: 'Vendor / supplier', candidate: 'Interview candidate',
  contractor: 'Contractor', vip: 'VIP visitor',
};

/** "IT (department)", "Ravi Kumar", "All employees", ... */
export const grantLabel = (grant) => {
  const name = grant.subject_name || grant.subject_value;
  switch (grant.subject_type) {
    case 'all_employees': return 'All employees';
    case 'department': return `${name || 'A department'} (department)`;
    case 'employee': return name || 'An employee';
    case 'visitor': return `${name || 'A visitor'} (visitor)`;
    case 'designation': return `Job title: ${name}`;
    case 'employment_type': return `${EMPLOYMENT_TYPE_LABELS[name] || name} employees`;
    case 'visitor_type': return `${VISITOR_TYPE_LABELS[name] || name} visitors`;
    case 'role': return `Sign-in role: ${name}`;
    default: return name || grant.subject_type;
  }
};

const dateText = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : null);

/** "until 31 Dec 2026", "from 1 Jan 2027", "1 Jan – 31 Jan 2027", or null. */
export const grantValidity = (grant) => {
  const from = dateText(grant.valid_from);
  const until = dateText(grant.valid_until);
  if (from && until) return `${from} – ${until}`;
  if (until) return `until ${until}`;
  if (from) return `from ${from}`;
  return null;
};

export const grantExpired = (grant) => Boolean(grant.valid_until && new Date(grant.valid_until) < new Date());

/** "Any time", "Working hours", "Mon–Fri 09:00–18:00". */
export const hoursText = (zone) => {
  if (zone.schedule === 'working_hours') return 'Working hours (closed on holidays)';
  if (zone.schedule !== 'custom') return 'Any time';
  const days = [...(zone.custom_days || [])].sort((a, b) => a - b);
  let dayText = 'Every day';
  if (days.length && days.length < 7) {
    const contiguous = days.every((d, i) => i === 0 || d === days[i - 1] + 1);
    const label = (d) => WEEKDAYS.find((w) => w.value === d)?.label;
    dayText = contiguous && days.length > 2 ? `${label(days[0])}–${label(days[days.length - 1])}` : days.map(label).join(', ');
  }
  return `${dayText} ${zone.custom_start || '?'}–${zone.custom_end || '?'}`;
};

export const accessRulesService = {
  listZones: async (orgId) => (await api.get(`${base(orgId)}/zones`)).data,
  getZone: async (orgId, zoneId) => (await api.get(`${base(orgId)}/zones/${zoneId}`)).data,
  createZone: async (orgId, payload) => (await api.post(`${base(orgId)}/zones`, payload)).data,
  updateZone: async (orgId, zoneId, payload) => (await api.put(`${base(orgId)}/zones/${zoneId}`, payload)).data,
  deleteZone: async (orgId, zoneId) => (await api.delete(`${base(orgId)}/zones/${zoneId}`)).data,
  /** Exactly these cameras are in the zone; a camera moves out of its old zone. */
  setZoneCameras: async (orgId, zoneId, cameraIds) =>
    (await api.put(`${base(orgId)}/zones/${zoneId}/cameras`, { camera_ids: cameraIds })).data,

  addGrant: async (orgId, zoneId, payload) => (await api.post(`${base(orgId)}/zones/${zoneId}/grants`, payload)).data,
  removeGrant: async (orgId, grantId) => (await api.delete(`${base(orgId)}/grants/${grantId}`)).data,

  getEmergency: async (orgId) => (await api.get(`${base(orgId)}/emergency`)).data,
  startEmergency: async (orgId, minutes) => (await api.post(`${base(orgId)}/emergency`, { minutes })).data,
  endEmergency: async (orgId) => (await api.delete(`${base(orgId)}/emergency`)).data,
};

export default accessRulesService;
