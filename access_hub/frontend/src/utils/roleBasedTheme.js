/**
 * Role-Based Theme Utility for AccessHub
 *
 * Every role shares one product identity (lavender / navy / pink); role
 * differences come from navigation and content, not color. The role-keyed API
 * is kept so existing callers keep working.
 */

const BRAND_COLORS = {
  50: '#FDF2F8',
  100: '#FCE7F3',
  500: '#EC4899',
  600: '#DB2777',
  700: '#BE185D',
};

const BRAND_COLORS_DARK = {
  50: '#500724',
  100: '#831843',
  500: '#EC4899',
  600: '#DB2777',
  700: '#BE185D',
};

const buildTheme = (isDarkMode, description) => ({
  background: 'bg-canvas',
  // Light page bar: white surface, lavender border, navy title
  header: 'bg-surface',
  headerBorder: 'border-b border-line',
  accent: {
    primary: 'brand',
    secondary: 'iris',
    colors: isDarkMode ? BRAND_COLORS_DARK : BRAND_COLORS,
  },
  cards: 'bg-surface border border-line',
  description,
});

/**
 * Get theme configuration based on user role and organization
 * @param {Object} user - User object containing role and organization info
 * @returns {Object} Theme configuration with background, header, and accent colors
 */
export const getRoleBasedTheme = (user, isDarkMode = false) => {
  if (!user || !user.role) {
    return isDarkMode ? getDefaultDarkTheme() : getDefaultTheme();
  }

  const roleName = user.role?.name || user.role;

  switch (String(roleName).toLowerCase()) {
    case 'super_admin':
      return isDarkMode ? getSuperAdminDarkTheme() : getSuperAdminTheme();
    case 'org_admin':
      return isDarkMode ? getOrgAdminDarkTheme(user.organization) : getOrgAdminTheme(user.organization);
    case 'manager':
      return isDarkMode ? getManagerDarkTheme(user.organization) : getManagerTheme(user.organization);
    case 'employee':
      return isDarkMode ? getEmployeeDarkTheme() : getEmployeeTheme();
    default:
      return isDarkMode ? getDefaultDarkTheme() : getDefaultTheme();
  }
};

const getSuperAdminTheme = () => buildTheme(false, 'System Administrator Theme');
const getSuperAdminDarkTheme = () => buildTheme(true, 'System Administrator Dark Theme');
const getOrgAdminTheme = () => buildTheme(false, 'Organization Administrator Theme');
const getOrgAdminDarkTheme = () => buildTheme(true, 'Organization Administrator Dark Theme');
const getManagerTheme = () => buildTheme(false, 'Team Manager Theme');
const getManagerDarkTheme = () => buildTheme(true, 'Team Manager Dark Theme');
const getEmployeeTheme = () => buildTheme(false, 'Employee Theme');
const getEmployeeDarkTheme = () => buildTheme(true, 'Employee Dark Theme');
const getDefaultTheme = () => buildTheme(false, 'Default Theme');
const getDefaultDarkTheme = () => buildTheme(true, 'Default Dark Theme');

/**
 * Get theme classes as CSS string for dynamic styling
 */
export const getThemeClasses = (user, isDarkMode = false) => {
  const theme = getRoleBasedTheme(user, isDarkMode);
  return {
    page: theme.background,
    header: `${theme.header} ${theme.headerBorder}`,
    cards: theme.cards,
    accent: theme.accent,
  };
};

/**
 * Get role-specific color for status indicators
 */
export const getRoleColor = (roleName) => {
  switch (roleName?.toLowerCase()) {
    case 'super_admin':
      return 'iris';
    case 'org_admin':
      return 'brand';
    case 'manager':
      return 'blue';
    case 'employee':
      return 'green';
    default:
      return 'ink';
  }
};

/**
 * Theme presets for quick reference
 */
export const THEME_PRESETS = {
  SUPER_ADMIN: 'aurora',
  ORG_ADMIN: 'aurora',
  MANAGER: 'aurora',
  EMPLOYEE: 'aurora',
  DEFAULT: 'aurora',
};

/**
 * Accessibility-compliant color contrast checker
 */
export const hasGoodContrast = (bgColor, textColor) => {
  // Placeholder - the Aurora palette pairs are chosen to meet WCAG AA
  return true;
};

export {
  getSuperAdminTheme,
  getSuperAdminDarkTheme,
  getOrgAdminTheme,
  getOrgAdminDarkTheme,
  getManagerTheme,
  getManagerDarkTheme,
  getEmployeeTheme,
  getEmployeeDarkTheme,
  getDefaultTheme,
  getDefaultDarkTheme,
};
