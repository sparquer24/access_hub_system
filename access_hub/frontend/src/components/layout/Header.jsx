import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { useTheme } from '../../contexts/ThemeContext';
import { ChevronDown, User, Settings, LogOut, Menu, X, Moon, Sun, Globe } from 'lucide-react';
import BrandLogo from '../brand/BrandMark';
import NotificationBell from '../notifications/NotificationBell';
import HelpButton from '../help/HelpButton';
import { isChromelessRoute } from './chromelessRoutes';
import { getDashboardRoute } from '../../utils/dashboardRoute';
import { MODULES, getUserModules } from '../../utils/modules';

const getUserRole = (user) => {
  if (!user) return '';
  if (typeof user.role === 'string') return user.role;
  return user.role?.name || user.role?.id || '';
};

// `modules`: the item needs any of these organization modules (utils/modules.js)
const getNavigationItems = (role, user) => {
  switch (role.toLowerCase().replaceAll(' ', '_')) {
    case 'super_admin':
      return [
        { name: 'Dashboard', href: '/super-admin/dashboard' },
        { name: 'Organizations', href: '/super-admin/organizations' },
      ];
    case 'org_admin':
      return [
        { name: 'Organization', href: getDashboardRoute(user, 'org_admin') },
      ];
    case 'manager':
      return [
        { name: 'Dashboard', href: '/manager/dashboard' },
        { name: 'My Team', href: '/manager/team', modules: [MODULES.EMPLOYEE] },
        { name: 'Leaves', href: '/manager/leaves', modules: [MODULES.EMPLOYEE] },
        { name: 'Reports', href: '/manager/reports', modules: [MODULES.EMPLOYEE] },
      ];
    case 'security':
      return [
        { name: 'Gate', href: '/security/gate', modules: [MODULES.VISITOR, MODULES.ACCESS, MODULES.LPR] },
        { name: 'Event check-in', href: '/security/events', modules: [MODULES.EVENTS] },
        { name: 'Vehicle access', href: '/org-admin/lpr/dashboard', modules: [MODULES.LPR] },
        { name: 'Plate search', href: '/org-admin/lpr/search', modules: [MODULES.LPR] },
        { name: 'Alerts', href: '/org-admin/lpr/alerts', modules: [MODULES.LPR] },
      ];
    case 'employee':
      return [
        { name: 'Dashboard', href: '/employee/dashboard' },
        { name: 'Attendance', href: '/employee/attendance', modules: [MODULES.EMPLOYEE] },
        { name: 'Leaves', href: '/employee/leaves', modules: [MODULES.EMPLOYEE] },
        { name: 'Profile', href: '/employee/profile' },
      ];
    default:
      return [];
  }
};

/** Drop menu items for modules the user's organization doesn't have. */
const allowedByModules = (items, user) => {
  const modules = getUserModules(user);
  if (!modules) return items; // unknown (e.g. super admin): show everything
  return items.filter((item) => !item.modules || item.modules.some((key) => modules[key]));
};

const displayName = (user) =>
  user.first_name && user.last_name ? `${user.first_name} ${user.last_name}` : user.email;

const initials = (user) =>
  (user.first_name ? user.first_name.charAt(0) : user.email?.charAt(0) || 'U').toUpperCase();

const iconButton =
  'inline-flex items-center justify-center w-9 h-9 rounded-xl text-fg-subtle hover:text-fg hover:bg-ink-100 dark:hover:bg-white/5 transition-colors';

const Header = () => {
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const { user, logout } = useAuth();
  const { isDarkMode, updateSetting } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const userMenuRef = useRef(null);

  useEffect(() => {
    const handleOutsideClick = (event) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target)) {
        setIsUserMenuOpen(false);
      }
    };
    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        setIsUserMenuOpen(false);
        setIsMenuOpen(false);
      }
    };

    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('touchstart', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('touchstart', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
    };
  }, []);

  useEffect(() => {
    setIsUserMenuOpen(false);
    setIsMenuOpen(false);
  }, [location.pathname]);

  if (isChromelessRoute(location.pathname)) {
    return null;
  }

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const toggleTheme = () => updateSetting('appearance', 'theme', isDarkMode ? 'light' : 'dark');

  const isActive = (path) => location.pathname === path || location.pathname.startsWith(`${path}/`);
  const navigation = allowedByModules(getNavigationItems(getUserRole(user), user), user);
  // Signed-in users treat the logo as "home" = their workspace
  const logoTarget = user ? getDashboardRoute(user) : '/';
  const roleLabel = (getUserRole(user) || 'User').replaceAll('_', ' ');
  const ownOrgOnly = ['org admin', 'admin'].includes(roleLabel.toLowerCase());

  return (
    <header className="ah-glass sticky top-0 z-50 border-b border-line">
      <div className="w-full px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between gap-4 h-16">
          <div className="flex items-center gap-8 min-w-0">
            <Link to={logoTarget} className="shrink-0 rounded-xl" aria-label={user ? 'Go to your dashboard' : 'AccessHub home'}>
              <BrandLogo size="md" />
            </Link>

            {user && navigation.length > 0 && (
              <nav className="hidden md:flex items-center gap-1 self-stretch" aria-label="Primary">
                {navigation.map((item) => {
                  const active = isActive(item.href);
                  return (
                    <Link
                      key={item.name}
                      to={item.href}
                      aria-current={active ? 'page' : undefined}
                      className={`relative px-3 h-16 inline-flex items-center text-sm transition-colors duration-200 ${
                        active ? 'text-fg font-semibold' : 'font-medium text-fg-muted hover:text-fg'
                      }`}
                    >
                      {item.name}
                      <span
                        className={`absolute left-3 right-3 bottom-0 h-0.5 rounded-full bg-brand-600 transition-opacity duration-200 ${active ? 'opacity-100' : 'opacity-0'}`}
                        aria-hidden="true"
                      />
                    </Link>
                  );
                })}
              </nav>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            <HelpButton />
            <button
              type="button"
              onClick={toggleTheme}
              className={iconButton}
              aria-label={isDarkMode ? 'Switch to light mode' : 'Switch to dark mode'}
              title={isDarkMode ? 'Light mode' : 'Dark mode'}
            >
              {isDarkMode ? <Sun className="w-[1.2857rem] h-[1.2857rem]" /> : <Moon className="w-[1.2857rem] h-[1.2857rem]" />}
            </button>

            {user ? (
              <>
                <NotificationBell />
                <span className="hidden sm:block w-px h-6 bg-line mx-1.5" aria-hidden="true" />

                <div className="relative" ref={userMenuRef}>
                  <button
                    type="button"
                    className="flex items-center gap-2.5 pl-1 pr-2 py-1 rounded-xl hover:bg-ink-100 dark:hover:bg-white/5 transition-colors min-w-0"
                    onClick={() => {
                      setIsUserMenuOpen((prev) => !prev);
                      setIsMenuOpen(false);
                    }}
                    aria-haspopup="menu"
                    aria-expanded={isUserMenuOpen}
                    aria-label="Open user menu"
                  >
                    <span className="flex items-center justify-center w-8 h-8 rounded-full bg-ink-900 text-white text-sm font-semibold">
                      {initials(user)}
                    </span>
                    <span className="hidden lg:block text-left min-w-0 max-w-[12rem]">
                      <span className="block text-sm font-semibold truncate text-fg leading-tight">{displayName(user)}</span>
                      <span className="block text-xs capitalize truncate text-fg-subtle leading-tight">{roleLabel}</span>
                    </span>
                    <ChevronDown className={`hidden sm:block w-4 h-4 text-fg-subtle transition-transform duration-200 ${isUserMenuOpen ? 'rotate-180' : ''}`} />
                  </button>

                  <div
                    role="menu"
                    className={`absolute right-0 mt-2 w-[calc(100vw-2rem)] max-w-xs sm:w-64 rounded-2xl border border-line bg-surface shadow-xl p-1.5 origin-top-right transition-all duration-150 z-50 ${
                      isUserMenuOpen ? 'opacity-100 scale-100 visible' : 'opacity-0 scale-95 invisible pointer-events-none'
                    }`}
                  >
                    <div className="px-3 py-2.5 mb-1 border-b border-line">
                      <p className="text-sm font-semibold truncate text-fg">{displayName(user)}</p>
                      <p className="text-xs truncate text-fg-subtle">{user.email}</p>
                    </div>
                    {!ownOrgOnly && <>
                    <Link to="/profile" role="menuitem" className="flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-fg-muted hover:bg-ink-100 dark:hover:bg-white/5 hover:text-fg transition-colors">
                      <User className="w-4 h-4" /> Profile
                    </Link>
                    <Link to="/" role="menuitem" className="flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-fg-muted hover:bg-ink-100 dark:hover:bg-white/5 hover:text-fg transition-colors">
                      <Globe className="w-4 h-4" /> Homepage
                    </Link>
                    <Link to="/settings" role="menuitem" className="flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-fg-muted hover:bg-ink-100 dark:hover:bg-white/5 hover:text-fg transition-colors">
                      <Settings className="w-4 h-4" /> Settings
                    </Link>
                    </>}
                    <div className="h-px bg-line my-1" />
                    <button
                      type="button"
                      role="menuitem"
                      onClick={handleLogout}
                      className="w-full flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-red-600 hover:bg-red-50 dark:hover:bg-red-500/10 transition-colors"
                    >
                      <LogOut className="w-4 h-4" /> Sign out
                    </button>
                  </div>
                </div>
              </>
            ) : (
              <div className="flex items-center gap-1.5 sm:gap-2">
                <Link to="/login" className="hidden sm:inline-flex ah-btn ah-btn-ghost ah-btn-sm">Sign in</Link>
                <Link to="/login" className="ah-btn ah-btn-primary ah-btn-sm">Get started</Link>
              </div>
            )}

            {user && navigation.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setIsMenuOpen((prev) => !prev);
                  setIsUserMenuOpen(false);
                }}
                className={`md:hidden ${iconButton}`}
                aria-label="Toggle navigation menu"
                aria-expanded={isMenuOpen}
              >
                {isMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
              </button>
            )}
          </div>
        </div>

        {isMenuOpen && (
          <nav className="md:hidden border-t border-line py-3 space-y-1 animate-fadeIn" aria-label="Mobile">
            {navigation.map((item) => {
              const active = isActive(item.href);
              return (
                <Link
                  key={item.name}
                  to={item.href}
                  aria-current={active ? 'page' : undefined}
                  className={`flex items-center px-3 h-10 rounded-xl text-sm font-medium transition-colors ${
                    active ? 'bg-brand-50 text-fg font-semibold border-l-2 border-brand-600' : 'text-fg-muted hover:text-fg hover:bg-ink-100'
                  }`}
                >
                  {item.name}
                </Link>
              );
            })}
          </nav>
        )}
      </div>
    </header>
  );
};

export default Header;
