/**
 * Frame for the public event pages (no sign-in): a light header (logo back to
 * the landing page, Events, Sign in / Dashboard) and the page's scroll area.
 */
import React from 'react';
import { Link, NavLink } from 'react-router-dom';
import { CalendarDays, LogIn } from 'lucide-react';
import BrandLogo from '../../components/brand/BrandMark';
import { useAuth } from '../../contexts/AuthContext';
import { getDashboardRoute } from '../../utils/dashboardRoute';
import HelpButton from '../../components/help/HelpButton';

const PublicShell = ({ children, narrow = false, bottomBar = null }) => {
  const { user, isAuthenticated } = useAuth();
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-canvas" id="public-scroll">
      <header className="ah-glass sticky top-0 z-30 border-b border-line">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:h-16 lg:px-8">
          <Link to="/" aria-label="AccessHub home" className="shrink-0 rounded-xl"><BrandLogo size="md" /></Link>
          <nav className="flex items-center gap-1" aria-label="Events">
            <HelpButton />
            <NavLink to="/events" end
              className={({ isActive }) => `inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-semibold transition-colors ${isActive ? 'bg-brand-50 text-brand-700' : 'text-fg-muted hover:bg-surface-muted hover:text-fg'}`}>
              <CalendarDays className="h-4 w-4" aria-hidden="true" /> Events
            </NavLink>
            {isAuthenticated ? (
              <Link to={getDashboardRoute(user)} className="ah-btn ah-btn-sm ah-btn-secondary">Dashboard</Link>
            ) : (
              <Link to="/login" className="ah-btn ah-btn-sm ah-btn-ghost" aria-label="Sign in">
                <LogIn className="h-4 w-4 sm:hidden" aria-hidden="true" /><span className="hidden sm:inline">Sign in</span>
              </Link>
            )}
          </nav>
        </div>
      </header>
      {/* Not a <main>: App.css styles main.flex-1 as the app's fixed shell */}
      <div className={`mx-auto w-full flex-1 px-4 py-6 sm:py-8 lg:px-8 ${narrow ? 'max-w-3xl' : 'max-w-6xl'}`}>{children}</div>
      <footer className={`border-t border-line py-6 text-center text-xs text-fg-subtle ${bottomBar ? 'pb-24 lg:pb-6' : ''}`}>
        <Link to="/" className="hover:text-brand-700">AccessHub</Link> · Event registration and QR check-in
      </footer>
      {bottomBar}
    </div>
  );
};

export default PublicShell;
