export const TAB_HEADERS = {
  info: 'Home',
  alerts: 'Alerts',
  employees: 'Employees',
  visitors: 'Visitors',
  lpr: 'Vehicles',
  cameras: 'Cameras',
  locations: 'Sites & Areas',
  rules: 'Rules',
  statistics: 'Analytics',
};

export const TYPE_LABELS = {
  person_unverified: 'Person detected · face unclear',
  unknown_visitor: 'Unknown person',
  unknown: 'Unknown person',
  unauthorized: 'Unauthorized visitor',
  spoof: 'Spoof attempt (photo / screen)',
  blacklist_hit: 'Blocked person',
  blocklist: 'Blocked person',
  watchlist: 'Watchlist sighting',
  restricted_zone: 'Restricted zone',
  after_hours: 'After hours',
  former_employee: 'Former employee',
  overstay: 'Overstay',
  floor_violation: 'Floor violation',
};

export const CATEGORIES = {
  'Face unclear': ['person_unverified'],
  'Unknown person': ['unknown_visitor', 'unknown'],
  'Access violation': ['unauthorized', 'restricted_zone', 'floor_violation', 'former_employee'],
  'Blocked or watched': ['blacklist_hit', 'blocklist', 'watchlist'],
  'Time violation': ['after_hours', 'overstay'],
  'Spoof attempt': ['spoof'],
};

export const SEVERITIES = ['critical', 'warning', 'info'];

export const NAMELESS_TYPES = {
  unknown_visitor: 'Unknown person',
  unknown: 'Unknown person',
  spoof: 'Spoof attempt',
};

export const VIEWS = [
  { id: 'open', label: 'To review' },
  { id: 'reviewed', label: 'Reviewed' },
  { id: 'all', label: 'All' },
];

export const ENROLLMENT_BADGES = {
  processing: { label: 'Enrolling face…', className: 'bg-blue-50 text-blue-700 border-blue-200' },
  enrolled: { label: 'Face enrolled', className: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  failed: { label: 'Face enrollment failed', className: 'bg-red-50 text-red-700 border-red-200' },
};

export const ASSIGNABLE_ALERT_TYPES = ['unknown_visitor', 'unknown'];

/**
 * Full set of CCTV pose/condition slots beyond the 4 cardinal webcam turns.
 * Cardinal keys (left/right/up/down) match backend ANGLE_KEYS; the rest cover
 * real-world CCTV failure modes that commonly trigger unknown-person alerts.
 */
export const CCTV_ANGLE_OPTIONS = [
  { key: 'left', label: 'Turn left', group: 'head' },
  { key: 'right', label: 'Turn right', group: 'head' },
  { key: 'up', label: 'Chin up', group: 'head' },
  { key: 'down', label: 'Chin down', group: 'head' },
  { key: 'three_quarter', label: 'Side / 3/4 view', group: 'cctv' },
  { key: 'overhead', label: 'Overhead / high CCTV', group: 'cctv' },
  { key: 'night_ir', label: 'Low light / night IR', group: 'cctv' },
  { key: 'far_view', label: 'Far / small face', group: 'cctv' },
  { key: 'accessory', label: 'Glasses / cap / mask', group: 'cctv' },
  { key: 'motion', label: 'Walking / motion blur', group: 'cctv' },
];

/**
 * Only unidentified person alerts that have a captured face photo (and are not
 * spoof or unclear-face/no-face detections) may be turned into a visitor or employee.
 */
export const canAssignAlert = (alert) => {
  if (!alert) return false;
  const hasPhoto = Boolean(alert.annotatedImageBase64 && String(alert.annotatedImageBase64).trim());
  const isUnidentified = alert.personType === 'unknown'
    && (!alert.visitorId || alert.visitorId === 'N/A')
    && !alert.employeeId;
  const alertType = (alert.alertType || '').toLowerCase();
  return hasPhoto && isUnidentified && ASSIGNABLE_ALERT_TYPES.includes(alertType);
};

export const normalizeType = (alertType) => {
  const value = (alertType || '').toLowerCase();
  if (['unauthorized', 'blacklist_hit', 'critical', 'unknown_visitor', 'unknown', 'spoof'].includes(value)) return 'critical';
  if (['overstay', 'warning'].includes(value)) return 'warning';
  if (['authorized', 'success'].includes(value)) return 'success';
  return 'info';
};

export const toImageSrc = (annotatedImageBase64) => {
  if (!annotatedImageBase64) return null;
  if (annotatedImageBase64.startsWith('data:image')) return annotatedImageBase64;
  return `data:image/jpeg;base64,${annotatedImageBase64}`;
};

export const toUiAlert = (alert, timeZone) => {
  const alertType = alert?.alert_type || 'unknown';
  const alertTime = alert?.alert_time ? new Date(alert.alert_time) : null;
  const personType = alert?.person_type
    || (alert?.visitor_id ? 'visitor' : alert?.employee_id ? 'employee' : 'unknown');
  return {
    id: alert?.id,
    visitorId: alert?.visitor_id || null,
    employeeId: alert?.employee_id || null,
    personType,
    personEnrollmentStatus: alert?.person_enrollment_status || null,
    visitorName: alert?.visitor_name || alert?.name || NAMELESS_TYPES[alertType] || null,
    visitorPhone: alert?.visitor_phone || null,
    cameraId: alert?.camera_id || null,
    cameraName: alert?.camera_name || null,
    locationId: alert?.location_id || null,
    floor: alert?.floor || null,
    where: [alert?.location_name, alert?.floor].filter(Boolean).join(' · '),
    reason: alert?.reason || null,
    reasonLabel: alert?.reason_label || null,
    sightings: alert?.sighting_count || 1,
    typeLabel: TYPE_LABELS[alertType] || alertType.replace(/_/g, ' '),
    alertType,
    category: Object.keys(CATEGORIES).find((key) => CATEGORIES[key].includes(alertType)) || 'Other',
    // Alerts from the access rules carry their own severity; older ones are judged by type
    severity: SEVERITIES.includes(alert?.severity) ? alert.severity : normalizeType(alertType),
    alertTimeRaw: alert?.alert_time || null,
    alertTimeLabel: alertTime ? alertTime.toLocaleString('en-IN', { timeZone }) : 'Unknown time',
    status: alert?.alert_status || 'yet_to_handle',
    isReviewed: alert?.alert_status === 'handled',
    reviewedBy: alert?.handled_by_name || null,
    reviewedAtLabel: alert?.handled_at ? new Date(alert.handled_at).toLocaleString('en-IN', { timeZone }) : null,
    annotatedImageBase64: alert?.annotated_image_base64 || null,
  };
};

/** "Reviewed by Asha · 8/12/2026, 5:40 pm" */
export const reviewedLine = (alert) => ['Reviewed', alert.reviewedBy && `by ${alert.reviewedBy}`]
  .filter(Boolean).join(' ') + (alert.reviewedAtLabel ? ` · ${alert.reviewedAtLabel}` : '');

export const extractAlerts = (responsePayload) => {
  if (Array.isArray(responsePayload?.data?.alerts)) return responsePayload.data.alerts;
  if (Array.isArray(responsePayload?.data)) return responsePayload.data;
  return [];
};

export const getSeverityStyles = (severity) => {
  if (severity === 'critical') {
    return {
      border: 'border-l-red-500',
      iconWrap: 'bg-red-100 text-red-600',
      badge: 'bg-red-50 text-red-700 border-red-200',
    };
  }
  if (severity === 'warning') {
    return {
      border: 'border-l-amber-400',
      iconWrap: 'bg-amber-100 text-amber-700',
      badge: 'bg-amber-50 text-amber-700 border-amber-200',
    };
  }
  if (severity === 'success') {
    return {
      border: 'border-l-emerald-400',
      iconWrap: 'bg-emerald-100 text-emerald-700',
      badge: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    };
  }
  return {
    border: 'border-l-ink-400',
    iconWrap: 'bg-ink-100 text-ink-700',
    badge: 'bg-ink-50 text-ink-700 border-ink-200',
  };
};
