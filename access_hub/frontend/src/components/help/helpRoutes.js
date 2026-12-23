/**
 * Which help topic (and section) belongs to a URL. Pages with tabs that are
 * not in the URL refine this with useHelpPage().
 */
import { getRoleKey } from '../../utils/dashboardRoute';

const HELP_ROLES = ['super_admin', 'org_admin', 'manager', 'security', 'employee'];

/** The user's role as the guide knows it ('guest' when signed out). */
export const helpRoleOf = (user) => {
  if (!user) return 'guest';
  const key = getRoleKey(user);
  if (HELP_ROLES.includes(key)) return key;
  // "admin" is the older name of the organization admin role
  if (key === 'admin') return 'org_admin';
  return 'employee';
};

const ORG_SECTION_DEFAULT = { employees: 'list', visitors: 'activeVisitors', access: 'floorLogs', lpr: 'logs', events: 'list' };

// Events: /events, /events/new, /events/:id, /events/:id/registrations|edit|check-in
const eventSection = (rest) => {
  const [first, second] = rest;
  if (!first) return 'list';
  if (first === 'new') return 'new';
  if (['registrations', 'edit', 'check-in'].includes(second)) return second;
  return 'overview';
};

const orgPage = (segments) => {
  // segments after /organizations/:id
  const [tab = 'info', ...rest] = segments;
  if (tab === 'edit') return { topic: 'sa.orgForm' };
  if (tab === 'events') return { topic: 'org.events', section: eventSection(rest) };
  return { topic: `org.${tab}`, section: rest[0] || ORG_SECTION_DEFAULT[tab] };
};

const EXACT = {
  '/': { topic: 'landing' },
  '/login': { topic: 'auth.login' },
  '/forgot-password': { topic: 'auth.forgot' },
  '/unauthorized': { topic: 'auth.unauthorized' },
  '/events': { topic: 'public.events' },
  '/onboard': { topic: 'onboard' },
  '/profile': { topic: 'account.profile' },
  '/settings': { topic: 'account.settings', section: 'general' },
  '/super-admin/dashboard': { topic: 'sa.dashboard' },
  '/super-admin/organizations': { topic: 'sa.organizations' },
  '/super-admin/organizations/create': { topic: 'sa.orgForm' },
  '/admin-panel/dashboard': { topic: 'org.info' },
  '/admin-panel/organizations': { topic: 'sa.organizations' },
  '/org-admin/dashboard': { topic: 'orgadmin.dashboard' },
  '/org-admin/lpr/dashboard': { topic: 'lpr.dashboard' },
  '/org-admin/lpr/search': { topic: 'lpr.search' },
  '/org-admin/lpr/alerts': { topic: 'lpr.alerts' },
  '/manager/dashboard': { topic: 'manager.dashboard' },
  '/manager/team': { topic: 'manager.team', section: 'team' },
  '/manager/leaves': { topic: 'manager.leaves', section: 'leaves' },
  '/manager/reports': { topic: 'manager.reports', section: 'attendance' },
  '/security/gate': { topic: 'security.gate' },
  '/employee/dashboard': { topic: 'employee.dashboard' },
  '/employee/attendance': { topic: 'employee.attendance', section: 'list' },
  '/employee/mark-attendance': { topic: 'employee.mark' },
  '/employee/leaves': { topic: 'employee.leaves' },
  '/employee/profile': { topic: 'employee.profile' },
};

const SA_RECORDS = ['employees', 'cameras', 'presence-events', 'face-embeddings', 'anomalies', 'visitors'];
const ORG_ADMIN_PAGES = ['employees', 'employees/create', 'visitors', 'analytics', 'departments', 'attendance', 'leaves', 'cameras', 'locations'];

/** { topic, section? } for a pathname. Unknown pages get the general topic. */
export const resolveHelpRoute = (pathname = '/') => {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname;
  if (EXACT[path]) return { ...EXACT[path] };

  const segments = path.split('/').filter(Boolean);
  const [root, second] = segments;

  if ((root === 'super-admin' || root === 'admin-panel') && second === 'organizations' && segments[2]) {
    return orgPage(segments.slice(3));
  }
  if (root === 'super-admin' && SA_RECORDS.includes(second)) return { topic: 'sa.records', section: second };
  if (root === 'org-admin' && ORG_ADMIN_PAGES.includes(segments.slice(1).join('/'))) {
    return { topic: 'orgadmin.pages', section: segments.slice(1).join('/') };
  }
  if (root === 'security' && second === 'events') return { topic: 'security.events', section: segments[2] ? 'scan' : 'choose' };
  if (root === 'kiosk') return { topic: 'kiosk', section: 'welcome' };
  if (root === 'e') return { topic: 'public.event' };
  if (root === 'pass') return { topic: 'public.pass' };
  return { topic: 'general' };
};
