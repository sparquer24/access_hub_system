/**
 * Single source of truth for "where does this user's workspace start?".
 * Used by the landing page, sign-in, route guards and the app header so
 * every entry point lands on the same role-specific dashboard.
 */

const KNOWN_ROLES = ['super_admin', 'org_admin', 'manager', 'employee', 'security'];

const normalizeRole = (value) =>
  typeof value === 'string' ? value.trim().toLowerCase().replace(/[\s-]+/g, '_') : '';

const asKnownRole = (value) => {
  const key = normalizeRole(value);
  return KNOWN_ROLES.includes(key) ? key : '';
};

// The backend sends role as a string, or as { id, name }. Depending on the
// seed, `id` is either the role key ("super_admin") or a UUID, so pick
// whichever field actually holds a known role key.
export const getRoleKey = (user) => {
  const role = user?.role;
  if (!role) return '';
  if (typeof role === 'string') return asKnownRole(role) || role;
  return asKnownRole(role.name) || asKnownRole(role.id) || role.name || '';
};

/**
 * @param {Object} user - authenticated user (may be null)
 * @param {string} [roleOverride] - role identifier to use instead of user.role;
 *   ignored when it isn't a known role key (e.g. a role UUID)
 * @returns {string} dashboard path, or '/' when the role is unknown
 */
export const getDashboardRoute = (user, roleOverride) => {
  switch (asKnownRole(roleOverride) || getRoleKey(user)) {
    case 'super_admin':
      return '/super-admin/dashboard';
    case 'org_admin':
      return user?.organization_id
        ? `/admin-panel/organizations/${user.organization_id}`
        : '/org-admin/dashboard';
    case 'manager':
      return '/manager/dashboard';
    case 'employee':
      return '/employee/dashboard';
    case 'security':
      return '/security/gate';
    default:
      return '/';
  }
};
