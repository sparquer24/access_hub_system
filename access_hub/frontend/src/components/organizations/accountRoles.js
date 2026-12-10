/**
 * Roles an organization sign-in account can hold. Must match ASSIGNABLE_ROLES
 * in backend/app/services/account_service.py.
 */
export const ACCOUNT_ROLES = [
  { value: 'org_admin', label: 'Organization admin', hint: 'Everything in this organization', tone: 'brand' },
  { value: 'manager', label: 'Manager', hint: 'Team attendance, leave approvals, reports', tone: 'iris' },
  { value: 'team_lead', label: 'Team lead', hint: 'Employee access plus team attendance', tone: 'iris' },
  { value: 'security', label: 'Security / gate', hint: 'Vehicle and visitor entry only', tone: 'warning' },
  { value: 'employee', label: 'Employee', hint: 'Own attendance, leaves and profile', tone: 'neutral' },
];

export const roleMeta = (value) =>
  ACCOUNT_ROLES.find((r) => r.value === value) || { value, label: value || 'No role', hint: '', tone: 'neutral' };
