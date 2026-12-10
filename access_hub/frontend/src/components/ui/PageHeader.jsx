import React from 'react';
import { useAuth } from '../../contexts/AuthContext';
import { getThemeClasses } from '../../utils/roleBasedTheme';
import renderIcon from './renderIcon';

/**
 * Page title bar shared by the OrgAdmin / LPR pages: white surface, navy
 * title, optional subtitle and right-aligned actions.
 * `icon` may be a lucide icon component, an element, or text.
 *
 * Usage:
 *   <PageHeader icon={Users} title="Employees" subtitle="Manage employees for Acme Inc." />
 *   <PageHeader icon="👥" title="Employees" actions={<Button>New employee</Button>} />
 */
const PageHeader = ({ icon: Icon, title, subtitle, actions, themeClasses: themeClassesProp }) => {
  const { user } = useAuth();
  const themeClasses = themeClassesProp || getThemeClasses(user);

  return (
    <div className={`sticky top-0 z-40 ${themeClasses.header}`}>
      <div className="w-full px-4 sm:px-6 lg:px-8 py-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-center gap-4 min-w-0">
          {Icon && (
            <span className="shrink-0 w-11 h-11 rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100 flex items-center justify-center text-xl" aria-hidden="true">
              {renderIcon(Icon, { className: 'w-5 h-5 text-brand-600' })}
            </span>
          )}
          <div className="min-w-0">
            <h1 className="font-display text-xl sm:text-2xl font-bold tracking-tight text-fg truncate">{title}</h1>
            {subtitle && <p className="mt-0.5 text-sm text-fg-muted truncate">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </div>
    </div>
  );
};

export default PageHeader;
