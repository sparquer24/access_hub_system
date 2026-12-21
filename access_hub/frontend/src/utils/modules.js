/**
 * Organization modules — mirrors backend/app/utils/modules.py.
 *
 * Every organization picks any combination of:
 *   employee_attendance  Employee Management (attendance, shifts, leaves, reports)
 *   visitor_management   Visitor Management (check-in, passes, kiosk)
 *   access_control       Access Control (unauthorized-person alerts, floor logs, on-site roster)
 *   lpr_integration      License Plate Recognition
 *   event_management     Event Management (events, registrations, QR check-in)
 *
 * The API returns the enforced result as `organization.modules` (and
 * `user.organization_modules`); use that when present so the UI never shows
 * something the backend would refuse.
 */

export const MODULES = {
  EMPLOYEE: 'employee_attendance',
  VISITOR: 'visitor_management',
  ACCESS: 'access_control',
  LPR: 'lpr_integration',
  EVENTS: 'event_management',
};

export const MODULE_LABELS = {
  employee_attendance: 'Employee Management',
  visitor_management: 'Visitor Management',
  access_control: 'Access Control',
  lpr_integration: 'License Plate Recognition',
  event_management: 'Event Management',
};

const MISSING_KEY_DEFAULT = {
  employee_attendance: true,
  visitor_management: false,
  access_control: false,
  lpr_integration: false,
  event_management: false,
};

// Never-configured organizations get the original modules, not ones added later
const ALL_ON = {
  employee_attendance: true,
  visitor_management: true,
  access_control: true,
  lpr_integration: true,
  event_management: false,
};

/** {module: bool} from an enabled_features object (same rules as the backend). */
export const modulesFromFeatures = (enabledFeatures) => {
  const features = enabledFeatures && typeof enabledFeatures === 'object' ? enabledFeatures : {};
  if (Object.keys(features).length === 0) return { ...ALL_ON };
  return Object.fromEntries(
    Object.keys(MISSING_KEY_DEFAULT).map((key) => [
      key,
      key in features ? Boolean(features[key]) : MISSING_KEY_DEFAULT[key],
    ]),
  );
};

/** Modules of an organization object from the API. */
export const getOrgModules = (organization) => {
  if (!organization || organization.is_active === false) return { ...MISSING_KEY_DEFAULT, employee_attendance: false };
  if (organization.modules && typeof organization.modules === 'object') {
    return { ...MISSING_KEY_DEFAULT, ...organization.modules };
  }
  return modulesFromFeatures(organization.enabled_features);
};

/** Modules of the signed-in user's organization (null = unknown, e.g. super admin). */
export const getUserModules = (user) => {
  if (!user) return null;
  if (user.organization_modules && typeof user.organization_modules === 'object') {
    return { ...MISSING_KEY_DEFAULT, ...user.organization_modules };
  }
  return null;
};

/** Which people an organization's floor log may show (backend: visible_person_types). */
export const visiblePersonTypes = (modules) => {
  if (!modules) return [];
  const types = new Set();
  if (modules.access_control) ['employee', 'visitor', 'unknown'].forEach((t) => types.add(t));
  if (modules.visitor_management) ['visitor', 'unknown'].forEach((t) => types.add(t));
  if (modules.employee_attendance) types.add('employee');
  return ['employee', 'visitor', 'unknown'].filter((t) => types.has(t));
};

/** Employee directory: needed by attendance and by access control (authorized faces). */
export const hasEmployeeDirectory = (modules) =>
  Boolean(modules?.employee_attendance || modules?.access_control);

/** Cameras serve every module that uses them. */
export const usesCameras = (modules) =>
  Boolean(modules?.employee_attendance || modules?.visitor_management || modules?.access_control || modules?.lpr_integration);

/** Unauthorized-entry alerts: raised with Visitor Management or Access Control. */
export const hasAlerts = (modules) => Boolean(modules?.visitor_management || modules?.access_control);

/** Any module that tracks people on site. */
export const hasPeopleModule = (modules) =>
  Boolean(modules?.employee_attendance || modules?.visitor_management || modules?.access_control);
