import React from 'react';
import { RotateCw, LogOut } from 'lucide-react';

/**
 * Sticky page title bar used by the dashboards and list pages.
 */
const DashboardHeader = ({
  title,
  subtitle,
  user,
  onLogout,
  onRefresh,
  refreshing = false,
}) => (
  <div className="ah-glass border-b border-line sticky top-0 z-30">
    <div className="w-full px-4 sm:px-6 lg:px-8 py-3">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-display text-xl sm:text-[1.5714rem] font-bold tracking-tight text-fg leading-tight truncate">
            {title}
          </h1>
          {subtitle ? (
            <p className="mt-0.5 text-sm text-fg-muted truncate">{subtitle}</p>
          ) : (
            user && (
              <p className="mt-0.5 text-sm text-fg-muted truncate">
                Welcome back, <span className="font-semibold text-fg">{user.username || 'Admin'}</span>
              </p>
            )
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing}
              className="ah-btn ah-btn-secondary ah-btn-sm"
              aria-label="Refresh"
            >
              <RotateCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">{refreshing ? 'Refreshing…' : 'Refresh'}</span>
            </button>
          )}

          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="ah-btn ah-btn-sm bg-red-50 text-red-600 hover:bg-red-100 dark:bg-red-500/10 dark:hover:bg-red-500/20"
            >
              <LogOut className="w-4 h-4" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          )}
        </div>
      </div>
    </div>
  </div>
);

export default DashboardHeader;
