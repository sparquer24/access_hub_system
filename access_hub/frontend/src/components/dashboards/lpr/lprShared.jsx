/**
 * Shared bits for the LPR (vehicle access) pages: which organization we're
 * looking at, where its full LPR workspace lives, and consistent formatting.
 */
import React from 'react';
import moment from 'moment';
import { useAuth } from '../../../contexts/AuthContext';
import { getDashboardRoute } from '../../../utils/dashboardRoute';
import { Badge } from '../../ui';

/** Same rule as the backend: uppercase, letters and digits only. */
export const normalizePlate = (value) => String(value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');

/** Org to show and the path of its LPR workspace tab (gate entry, full register). */
export const useLprContext = () => {
  const { user } = useAuth();
  const orgId = user?.organization_id || null;
  const base = orgId ? getDashboardRoute(user, 'org_admin') : null;
  // Org admins land on /admin-panel/organizations/:id — the LPR tab hangs off it.
  const workspacePath = base && base.includes('/organizations/') ? `${base}/lpr` : null;
  // Where "Record vehicle entry" goes: guards use their gate screen
  const roleName = String(typeof user?.role === 'string' ? user.role : user?.role?.name || '').toLowerCase();
  const entryPath = roleName === 'security' ? '/security/gate' : (workspacePath ? `${workspacePath}/manualEntry` : null);
  return { user, orgId, workspacePath, entryPath };
};

export const formatTime = (iso) => (iso ? moment.utc(iso).local().format('DD MMM, hh:mm A') : '—');
export const fromNow = (iso) => (iso ? moment.utc(iso).local().fromNow() : '');

export const formatDuration = (minutes) => {
  if (minutes === null || minutes === undefined) return '—';
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h ? `${h}h ${m}m` : `${m}m`;
};

/** Minutes since entry, for vehicles still on site. */
export const minutesOnSite = (iso) => (iso ? Math.max(0, moment().diff(moment.utc(iso), 'minutes')) : null);

const STATUS = {
  allowed: { tone: 'success', label: 'Allowed' },
  completed: { tone: 'neutral', label: 'Left' },
  flagged: { tone: 'danger', label: 'Blocked list' },
  denied: { tone: 'danger', label: 'Denied' },
};

export const StatusBadge = ({ log }) => {
  const s = STATUS[log.status] || { tone: 'neutral', label: log.status || 'Unknown' };
  return (
    <span className="inline-flex items-center gap-1.5 flex-wrap">
      <Badge tone={s.tone} dot>{s.label}</Badge>
      {log.category === 'whitelist' && <Badge tone="iris">VIP</Badge>}
      {log.is_overstay && <Badge tone="warning">Overstay</Badge>}
    </span>
  );
};

export const Plate = ({ value, className = '' }) => (
  <span className={`inline-flex items-center h-7 px-2.5 rounded-md border border-ink-300 bg-white font-mono text-sm font-bold tracking-wider text-ink-900 ${className}`}>
    {value}
  </span>
);

/** Shown when the signed-in user isn't tied to one organization (super admin). */
export const NoOrganization = () => (
  <div className="ah-card p-8 text-center text-fg-muted">
    Vehicle access is managed per organization. Open an organization and use its
    <span className="font-semibold text-fg"> License Plate Recognition</span> tab.
  </div>
);
