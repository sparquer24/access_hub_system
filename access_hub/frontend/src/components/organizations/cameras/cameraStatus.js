// Display config for the live camera states reported by GET /api/v2/cameras/status.

export const CONNECTION = {
  online: { label: 'Working', dot: 'bg-green-500', cls: 'bg-green-100 text-green-700', hint: 'The camera is sending pictures' },
  connecting: { label: 'Connecting', dot: 'bg-blue-500 animate-pulse', cls: 'bg-blue-100 text-blue-700', hint: 'Trying to connect. No picture yet.' },
  disconnected: { label: 'Connection lost', dot: 'bg-amber-500', cls: 'bg-amber-100 text-amber-800', hint: 'The camera stopped sending pictures. We keep trying to reconnect automatically.' },
  error: { label: 'Problem', dot: 'bg-red-500', cls: 'bg-red-100 text-red-700', hint: 'We could not connect to the camera. Check the video link, password and network. We keep retrying.' },
  offline: { label: 'Not running', dot: 'bg-ink-400', cls: 'bg-ink-100 text-ink-700', hint: 'The camera system is not running this camera right now.' },
  disabled: { label: 'Switched off', dot: 'bg-ink-300', cls: 'bg-ink-100 text-ink-500', hint: 'This camera is switched off. No pictures are read or checked.' },
  not_configured: { label: 'No video link', dot: 'bg-ink-300', cls: 'bg-ink-100 text-ink-500', hint: 'Add the camera\'s video link (rtsp://) to start it.' },
};

export const PROCESSING = {
  processing: { label: 'Checking faces', cls: 'bg-green-100 text-green-700', hint: 'Pictures are being checked for faces and matched to people.' },
  waiting: { label: 'Waiting', cls: 'bg-amber-100 text-amber-800', hint: 'Pictures are arriving, but the face-checking service is not picking them up yet.' },
  paused: { label: 'Face check off', cls: 'bg-ink-100 text-ink-600', hint: 'Face checking is switched off for this camera.' },
  stopped: { label: 'Stopped', cls: 'bg-ink-100 text-ink-500', hint: 'Nothing is checked while the camera is disconnected or switched off.' },
};

export const STAGE = {
  active: { label: 'Active', cls: 'bg-green-50 text-green-700 ring-green-200' },
  idle: { label: 'Idle', cls: 'bg-ink-50 text-ink-600 ring-ink-200' },
  disabled: { label: 'Off', cls: 'bg-ink-50 text-ink-400 ring-ink-200 line-through' },
};

export const LOG_STATUS = {
  success: { label: 'Success', color: 'green' },
  warning: { label: 'Warning', color: 'orange' },
  error: { label: 'Error', color: 'red' },
};

export const ISSUE_STATES = new Set(['error', 'disconnected', 'offline']);

export const eventLabel = (type) =>
  (type || '').replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());

/** "12 s ago", "5 min ago", "3 h ago", or a date; "—" when unknown. */
export const timeAgo = (iso, now = Date.now()) => {
  if (!iso) return '—';
  const t = Date.parse(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  if (Number.isNaN(t)) return '—';
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 5) return 'just now';
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(t).toLocaleString();
};

export const formatDateTime = (iso) => {
  if (!iso) return '—';
  const t = Date.parse(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  return Number.isNaN(t) ? '—' : new Date(t).toLocaleString();
};
