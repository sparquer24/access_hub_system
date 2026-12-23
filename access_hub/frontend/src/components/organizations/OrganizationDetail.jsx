import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { Dropdown, message, Modal } from 'antd';
import { organizationsService } from '../../services/organizationsService';
import OrganizationInfo from './tabs/OrganizationInfo';
import Loader from '../common/Loader';
import OrganizationEmployees from './tabs/OrganizationEmployees';
import OrganizationCameras from './tabs/OrganizationCameras';
import OrganizationLocations from './tabs/OrganizationLocations';
import OrganizationRules from './tabs/OrganizationRules';
import OrganizationAlerts from './tabs/OrganizationAlerts';
import OrganizationAlertsTab from './tabs/OrganizationAlertsTab';
import OrganizationStatistics from './tabs/OrganizationStatistics';
import OrganizationVisitors from './tabs/OrganizationVisitors';
import OrganizationLPR from './tabs/OrganizationLPR';
import OnSiteRoster from './tabs/OnSiteRoster';
import OrganizationAccessControl from './tabs/OrganizationAccessControl';
import OrganizationAccounts from './tabs/OrganizationAccounts';
import OrganizationEvents from '../events/OrganizationEvents';
import OrganizationHelp from './OrganizationHelp';
import { useAuth } from '../../contexts/AuthContext';
import { useTheme } from '../../contexts/ThemeContext';
import { visitorService } from '../../services/visitorService';
import { socketService } from '../../services/socketService';
import { getOrgModules, hasEmployeeDirectory, hasAlerts, hasPeopleModule, usesCameras } from '../../utils/modules';
import {
  ArrowLeft, Edit2, Ban, CheckCircle, Building2, Bell, Users, UserRoundCheck, CarFront, Camera, MapPin, ShieldCheck, Radio,
  HelpCircle, LayoutDashboard, LayoutGrid, AlertTriangle, MoreVertical, X, ChevronRight, XCircle, CalendarDays, KeyRound
} from 'lucide-react';

// Plain-language menu. The ids are the URL segments (kept so old links still work);
// only the words and the grouping are for people.
const NAV_META = {
  info: { label: 'Home', hint: 'Today at a glance, and what needs your attention', icon: LayoutDashboard, group: 'today', shortLabel: 'Home' },
  onsite: { label: "Who's Here Now", hint: 'Everyone currently inside, live', icon: Radio, group: 'today', shortLabel: "Who's Here" },
  access: { label: 'Entry Log', hint: 'Everyone who came in, went out, or was seen by a camera', icon: ShieldCheck, group: 'today', shortLabel: 'Entry Log' },
  alerts: { label: 'Alerts', hint: 'Review alerts, bulk actions, and assign unknown people as visitors or employees', icon: AlertTriangle, group: 'today', shortLabel: 'Alerts' },
  employees: { label: 'Employees', hint: 'Your team, their attendance and shifts', icon: Users, group: 'people', shortLabel: 'Employees' },
  visitors: { label: 'Visitors', hint: 'Check visitors in and out, and expect guests', icon: UserRoundCheck, group: 'people', shortLabel: 'Visitors' },
  lpr: { label: 'Vehicles', hint: 'Vehicles that came in or left, read from number plates', icon: CarFront, group: 'people', shortLabel: 'Vehicles' },
  events: { label: 'Events', hint: 'Events, registrations and QR check-in', icon: CalendarDays, group: 'people', shortLabel: 'Events' },
  cameras: { label: 'Cameras', hint: 'Add cameras, their door lines and security zones, and check they are working', icon: Camera, group: 'setup', shortLabel: 'Cameras' },
  locations: { label: 'Sites & Areas', hint: 'Gates, floors, and rooms your cameras watch', icon: MapPin, group: 'setup', shortLabel: 'Sites' },
  accounts: { label: 'Sign-in Accounts', hint: 'Usernames, passwords and roles of everyone who can sign in', icon: KeyRound, group: 'setup', shortLabel: 'Accounts' },
};

const NAV_GROUPS = [
  { id: 'today', label: 'Today' },
  { id: 'people', label: 'People & Vehicles' },
  { id: 'setup', label: 'Setup' },
];

const OrganizationDetail = ({
  backPath = '/super-admin/organizations',
  dashboardPath = '/super-admin/dashboard'
}) => {
  const { id, '*': tabPath = '' } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { isDarkMode } = useTheme();
  const [organization, setOrganization] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isAlertSidebarOpen, setIsAlertSidebarOpen] = useState(false);
  // Alert to point out in the panel (opened from a notification)
  const [focusAlertId, setFocusAlertId] = useState(null);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const scrollRef = useRef(null);
  const [alertCount, setAlertCount] = useState(0);
  const { user, hasRole } = useAuth();
  const isSuperAdmin = hasRole('super_admin');

  // What this organization has switched on (enforced by the backend too)
  const modules = useMemo(() => getOrgModules(organization), [organization]);
  const alertsOn = hasAlerts(modules);

  const refreshAlertCount = useCallback(async () => {
    if (!id || !alertsOn) return;

    try {
      const response = await visitorService.getVisitorAlertsNew(id, {
        unacknowledged_only: true,
        count_only: true
      });
      const count = Number(response?.data?.count) || 0;
      setAlertCount(count);
    } catch (error) {
      console.error('Error loading alert count:', error);
      setAlertCount(0);
    }
  }, [id, alertsOn]);

  useEffect(() => {
    if (!alertsOn) {
      setAlertCount(0);
      setIsAlertSidebarOpen(false);
      return undefined;
    }
    refreshAlertCount();
    const onReview = (payload) => {
      if (payload?.organization_id === id) refreshAlertCount();
    };
    socketService.on('alert_handled', onReview);
    const intervalId = setInterval(refreshAlertCount, 30000);
    return () => {
      clearInterval(intervalId);
      socketService.off('alert_handled', onReview);
    };
  }, [refreshAlertCount, alertsOn, id]);

  // ?alerts=open[&alert=<id>] (from a desktop alert, the bell or its pop-up) opens the
  // Alerts panel on that alert, once the organization has loaded and has alerts; the
  // parameters are then dropped from the URL
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('alerts') !== 'open' || !alertsOn) return;
    setIsAlertSidebarOpen(true);
    setFocusAlertId(params.get('alert') || null);
    refreshAlertCount();
    params.delete('alerts');
    params.delete('alert');
    const rest = params.toString();
    navigate(`${location.pathname}${rest ? `?${rest}` : ''}`, { replace: true });
  }, [location.search, location.pathname, alertsOn, navigate, refreshAlertCount]);

  const handleAlertCountChange = useCallback((count) => {
    setAlertCount(count);
  }, []);

  // Verify user has access to this organization
  useEffect(() => {
    const isOrgAdmin = hasRole('org_admin');
    const userOrgId = user?.organization_id;

    if (!isSuperAdmin && isOrgAdmin && userOrgId && String(userOrgId) !== String(id)) {
      message.error('Access denied. You can only view your own organization.');
      navigate(dashboardPath);
    }
  }, [user, id, navigate, dashboardPath, hasRole, isSuperAdmin]);

  const tabPathSegments = tabPath.split('/').filter(Boolean);
  const legacyTabParam = new URLSearchParams(location.search).get('tab');
  const requestedTab = tabPathSegments[0] || legacyTabParam || 'info';
  const requestedSubTab = tabPathSegments[1] || '';

  const getOrganizationBasePath = useCallback(() => {
    const pathSegments = location.pathname.split('/').filter(Boolean);
    const orgIdIndex = pathSegments.findIndex((segment) => segment === String(id));

    if (orgIdIndex === -1) {
      return location.pathname;
    }

    return `/${pathSegments.slice(0, orgIdIndex + 1).join('/')}`;
  }, [location.pathname, id]);

  const tabSubTabConfig = useMemo(() => ({
    employees: {
      valid: ['list', 'onboarding', 'analytics', 'logs', 'records', 'calendar', 'departments', 'shifts'],
      default: 'list'
    },
    visitors: {
      // Must list every tab OrganizationVisitors offers, or clicking it bounces back to the default
      valid: ['activeVisitors', 'visitors', 'preRegistration', 'floorLogs', 'overview', 'checkin'],
      default: 'activeVisitors'
    },
    access: {
      valid: ['floorLogs', 'unauthorized'],
      default: 'floorLogs'
    },
    lpr: {
      valid: ['overview', 'logs', 'manualEntry'],
      default: 'logs'
    }
  }), []);

  const navigateToTab = useCallback((tabId, subTabId, options = {}) => {
    const basePath = getOrganizationBasePath();
    const tabConfig = tabSubTabConfig[tabId];

    if (tabConfig) {
      const nextSubTab = tabConfig.valid.includes(subTabId) ? subTabId : tabConfig.default;
      navigate(`${basePath}/${tabId}/${nextSubTab}`, options);
      return;
    }

    navigate(`${basePath}/${tabId}`, options);
  }, [getOrganizationBasePath, navigate, tabSubTabConfig]);

  // Function to update tab in URL
  const setActiveTab = (tabId, subTabId) => {
    navigateToTab(tabId, subTabId);
    setIsMobileMenuOpen(false);
  };

  // Tabs follow the organization's modules (any combination works on its own):
  //  - Employee Directory: Employee Management, or Access Control (whose faces are authorized)
  //  - Visitor Management / Access Control / License Plate Recognition: their module
  //  - On Site Now: any module that tracks people
  //  - Cameras: any module that uses cameras; Locations: always (cameras and visits need them)
  const enabledFeatures = organization?.enabled_features || {};
  const getAvailableTabs = () => {
    const tabs = [{ id: 'info' }];

    if (hasPeopleModule(modules)) tabs.push({ id: 'onsite' });
    if (hasPeopleModule(modules)) tabs.push({ id: 'access' });
    if (alertsOn) tabs.push({ id: 'alerts' });
    if (hasEmployeeDirectory(modules)) tabs.push({ id: 'employees' });
    if (modules.visitor_management) tabs.push({ id: 'visitors' });
    if (modules.lpr_integration) tabs.push({ id: 'lpr' });
    if (modules.event_management) tabs.push({ id: 'events' });
    if (usesCameras(modules) && enabledFeatures.camera_integration !== false) tabs.push({ id: 'cameras' });
    if (enabledFeatures.multi_location !== false) tabs.push({ id: 'locations' });
    // Always: every organization, whatever its modules, needs at least an admin login
    if (isSuperAdmin || hasRole('org_admin')) tabs.push({ id: 'accounts' });

    return tabs;
  };

  const availableTabs = getAvailableTabs();

  const activeTabExists = availableTabs.some((tab) => tab.id === requestedTab);
  const activeTab = activeTabExists ? requestedTab : 'info';

  const tabConfig = tabSubTabConfig[activeTab];
  const activeSubTab = tabConfig
    ? (tabConfig.valid.includes(requestedSubTab) ? requestedSubTab : tabConfig.default)
    : '';

  const fetchOrganization = useCallback(async () => {
    try {
      setLoading(true);
      const response = await organizationsService.getById(id);
      setOrganization(response.data);
    } catch (error) {
      console.error('Error fetching organization:', error);
      message.error(error.response?.data?.message || 'Failed to load organization details');
      navigate(backPath);
    } finally {
      setLoading(false);
    }
  }, [id, navigate, backPath]);

  useEffect(() => {
    fetchOrganization();
  }, [fetchOrganization]);

  // Moving to another section or sub-tab always starts at the top of the page
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 });
  }, [activeTab, activeSubTab]);

  useEffect(() => {
    if (!organization) return;

    if (!tabPathSegments[0] && legacyTabParam) {
      navigateToTab(legacyTabParam, requestedSubTab || undefined, { replace: true });
      return;
    }

    if (!activeTabExists) {
      navigateToTab('info', undefined, { replace: true });
      return;
    }

    if (tabConfig) {
      if (!requestedSubTab || !tabConfig.valid.includes(requestedSubTab)) {
        navigateToTab(activeTab, tabConfig.default, { replace: true });
      }
    }
  }, [organization, tabPathSegments, legacyTabParam, activeTabExists, tabConfig, requestedSubTab, activeTab, navigateToTab]);

  const handleEdit = () => {
    if (!isSuperAdmin) return;
    navigate(`${getOrganizationBasePath()}/edit`);
  };

  const handleDisable = () => {
    const disabling = organization.is_active;
    Modal.confirm({
      title: disabling ? `Turn off ${organization.name}?` : `Turn ${organization.name} back on?`,
      content: disabling
        ? 'This stops access for organization users, cameras and alerts. Settings will be preserved.'
        : 'This organization will be marked Active again.',
      okText: disabling ? 'Yes, turn off' : 'Yes, turn on',
      okButtonProps: disabling ? { danger: true } : undefined,
      cancelText: 'Cancel',
      onOk: async () => {
        try {
          await organizationsService.update(id, { is_active: !disabling });
          message.success(disabling ? 'Organization turned off' : 'Organization turned on');
          fetchOrganization();
        } catch (error) {
          console.error('Error updating organization:', error);
          message.error(error.response?.data?.message || 'Could not change the organization status. Please try again.');
        }
      },
    });
  };

  if (loading) {
    return (
      <div className={`flex flex-col items-center justify-center min-h-screen ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
        <Loader size="large" text="Loading organization details..." />
      </div>
    );
  }

  if (!organization) {
    return null;
  }

  if (!organization.is_active) {
    return (
      <section className="mx-auto max-w-xl p-6 text-center">
        <h1 className="text-xl font-semibold">{organization.name} is inactive</h1>
        <p className="my-4">Organization access, cameras and alerts are paused.</p>
        <button className="ah-btn" onClick={() => navigate(backPath)}>Back</button>
        {isSuperAdmin && <button className="ah-btn ah-btn-primary ml-2" onClick={handleDisable}>Turn on organization</button>}
      </section>
    );
  }

  const getStatusConfig = (isActive) => ({
    active: { label: 'Active', icon: CheckCircle, dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' },
    inactive: { label: 'Inactive', icon: XCircle, dotColor: 'bg-orange-500', textColor: isDarkMode ? 'text-orange-400' : 'text-orange-700', bgColor: isDarkMode ? 'bg-orange-900/30' : 'bg-orange-100' },
  })[organization.is_active ? 'active' : 'inactive'];

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur-sm shadow-sm">
        <div className="w-full px-3 sm:px-4 lg:px-6">
          <div className="flex items-center justify-between gap-3 py-3">
            {/* Left: Back + Organization Info */}
            <div className="flex items-center gap-2.5 sm:gap-3 min-w-0 flex-1">
              {isSuperAdmin && (
                <button
                  type="button"
                  onClick={() => navigate(backPath)}
                  className="ah-btn ah-btn-secondary ah-btn-sm w-9 px-0 shrink-0"
                  aria-label="Back to all organizations"
                  title="Back to all organizations"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
              )}
              <div className="hidden sm:flex w-10 h-10 shrink-0 rounded-xl bg-brand-100 text-brand-600 ring-1 ring-inset ring-brand-100 items-center justify-center">
                <Building2 className="w-[1.4286rem] h-[1.4286rem]" />
              </div>
              <div className="min-w-0 flex-1">
                <h1 className="font-display text-base sm:text-xl font-bold tracking-tight text-fg truncate leading-tight">
                  {organization.name}
                </h1>
                <div className="mt-0.5 flex items-center gap-1.5 sm:gap-2 text-xs min-w-0">
                  <span className={`inline-flex items-center gap-1.5 font-semibold shrink-0 ${getStatusConfig().textColor}`}>
                    <span className={`w-2 h-2 rounded-full ${getStatusConfig().dotColor}`} />
                    {getStatusConfig().label}
                  </span>
                  {isSuperAdmin && organization.code && (
                    <>
                      <span className="w-1 h-1 rounded-full bg-ink-300 shrink-0" aria-hidden="true" />
                      <span className="font-mono font-semibold text-fg-muted truncate">{organization.code}</span>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Right: Actions */}
            <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
              {/* Alerts Button (all sizes) */}
              {alertsOn && (
                <button
                  type="button"
                  onClick={() => setIsAlertSidebarOpen((open) => !open)}
                  className={`relative inline-flex items-center gap-1.5 sm:gap-2 h-9 px-2.5 sm:px-3 rounded-xl text-sm font-medium border transition-colors ${
                    alertCount > 0
                      ? 'bg-red-50 text-red-700 border-red-200 hover:bg-red-100'
                      : isAlertSidebarOpen
                      ? 'bg-brand-50 text-brand-700 border-brand-200'
                      : 'bg-surface text-ink-600 border-ink-200 hover:text-ink-900 hover:border-ink-300'
                  }`}
                  aria-label={alertCount > 0 ? `Alerts: ${alertCount} to review` : 'Alerts: nothing to review'}
                  title={alertCount > 0 ? `${alertCount} to review` : 'No alerts to review'}
                >
                  <Bell className={`w-4 h-4 ${alertCount > 0 ? 'animate-heartbeat' : ''}`} />
                  <span className="hidden md:inline">Alerts</span>
                  {alertCount > 0 && (
                    <span className="min-w-[1.2857rem] h-[1.2857rem] px-1 rounded-full bg-red-600 text-white text-[0.7857rem] font-semibold flex items-center justify-center leading-none">
                      {alertCount}
                    </span>
                  )}
                </button>
              )}

              {/* Mobile Overflow Menu (Help, Edit, Turn off) */}
              <div className="sm:hidden">
                <Dropdown
                  trigger={['click']}
                  placement="bottomRight"
                  menu={{
                    items: [
                      ...(isSuperAdmin ? [{ key: 'edit', label: 'Edit organization', icon: <Edit2 className="w-4 h-4" /> }] : []),
                      { key: 'help', label: showHelp ? 'Hide help' : 'Help & guide', icon: <HelpCircle className="w-4 h-4" /> },
                      ...(isSuperAdmin
                        ? [{
                            key: 'toggle',
                            label: organization.is_active ? 'Turn off organization' : 'Turn on organization',
                            icon: organization.is_active ? <Ban className="w-4 h-4" /> : <CheckCircle className="w-4 h-4" />,
                            danger: organization.is_active,
                          }]
                        : []),
                    ],
                    onClick: ({ key }) => {
                      if (key === 'edit') handleEdit();
                      else if (key === 'help') setShowHelp((v) => !v);
                      else if (key === 'toggle') handleDisable();
                    },
                  }}
                >
                  <button
                    type="button"
                    className="ah-btn ah-btn-secondary ah-btn-sm w-9 h-9 px-0"
                    aria-label="Organization actions"
                  >
                    <MoreVertical className="w-4 h-4" />
                  </button>
                </Dropdown>
              </div>

              {/* Desktop / Tablet Actions */}
              <div className="hidden sm:flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowHelp(!showHelp)}
                  className="ah-btn ah-btn-secondary ah-btn-sm w-9 h-9 px-0"
                  aria-label={showHelp ? 'Hide help' : 'Show help'}
                  title={showHelp ? 'Hide help' : 'Show help'}
                >
                  <HelpCircle className={`w-5 h-5 ${showHelp ? 'text-brand-600' : 'text-ink-500'}`} />
                </button>

                {isSuperAdmin && <button
                  type="button"
                  className="ah-btn ah-btn-secondary ah-btn-sm"
                  onClick={handleEdit}
                  title="Change name, contact details, working hours"
                >
                  <Edit2 className="w-4 h-4" />
                  <span>Edit</span>
                </button>}

                {isSuperAdmin && (
                  <button
                    type="button"
                    className={`ah-btn ah-btn-sm border ${organization.is_active
                      ? 'bg-surface text-red-600 border-red-200 hover:bg-red-50 hover:border-red-300'
                      : 'bg-green-600 text-white border-green-600 hover:bg-green-700'
                    }`}
                    onClick={handleDisable}
                  >
                    {organization.is_active ? <Ban className="w-4 h-4" /> : <CheckCircle className="w-4 h-4" />}
                    <span>{organization.is_active ? 'Turn off' : 'Turn on'}</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </header>

      {/* Mobile Navigation Drawer */}
      {isMobileMenuOpen && (
        <>
          <div
            className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px] lg:hidden"
            onClick={() => setIsMobileMenuOpen(false)}
            aria-hidden="true"
          />
          <aside className="fixed inset-y-0 left-0 z-50 w-[calc(100vw-3rem)] max-w-sm lg:hidden bg-surface border-r border-line shadow-xl animate-slide-in-right" role="dialog" aria-label="Navigation">
          <div className="flex flex-col h-full">
            <div className="p-4 border-b border-ink-200 flex items-center justify-between">
              <h2 className="font-display text-lg font-bold text-ink-900">Sections</h2>
              <button
                type="button"
                onClick={() => setIsMobileMenuOpen(false)}
                className="w-9 h-9 rounded-xl hover:bg-ink-100 flex items-center justify-center"
                aria-label="Close menu"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="flex-1 overflow-y-auto p-3 space-y-4" aria-label="Sections">
              {NAV_GROUPS.map((group) => {
                const items = availableTabs.filter((tab) => NAV_META[tab.id].group === group.id);
                if (items.length === 0) return null;
                return (
                  <div key={group.id}>
                    <div className="flex items-center gap-2 px-3 py-2 text-[0.7857rem] font-semibold uppercase tracking-wider text-ink-500">
                      {group.label}
                    </div>
                    <ul className="space-y-1">
                      {items.map((tab) => {
                        const meta = NAV_META[tab.id];
                        const Icon = meta.icon;
                        const active = activeTab === tab.id;
                        return (
                          <li key={tab.id}>
                            <button
                              type="button"
                              aria-current={active ? 'page' : undefined}
                              onClick={() => setActiveTab(tab.id)}
                              className={`w-full flex items-center gap-3 h-11 px-3 rounded-xl text-sm text-left transition-colors ${active
                                ? 'bg-brand-50 text-brand-700 font-semibold ring-1 ring-inset ring-brand-100'
                                : 'text-ink-600 font-medium hover:text-ink-900 hover:bg-ink-100'
                              }`}
                            >
                              <Icon className={`w-5 h-5 shrink-0 ${active ? 'text-brand-600' : 'text-ink-400'}`} />
                              <span className="truncate">{meta.label}</span>
                              {tab.id === 'alerts' && alertCount > 0 && (
                                <span className="ml-auto min-w-[1.2857rem] h-[1.2857rem] px-1 rounded-full bg-red-600 text-white text-[0.7143rem] font-semibold flex items-center justify-center leading-none">
                                  {alertCount}
                                </span>
                              )}
                              {active && !(tab.id === 'alerts' && alertCount > 0) && <ChevronRight className="w-4 h-4 text-brand-500 ml-auto" />}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                );
              })}
            </nav>
          </div>
        </aside>
        </>
      )}

      {/* Help Panel (all screen sizes) */}
      <OrganizationHelp
        open={showHelp}
        onClose={() => setShowHelp(false)}
        activeTab={activeTab}
        tabs={availableTabs}
        navMeta={NAV_META}
        onNavigate={(tabId) => setActiveTab(tabId)}
        onEdit={isSuperAdmin ? handleEdit : undefined}
      />

      {/* Desktop Left Navigation + Content (+ Alert panel on the right) */}
      <div className="lg:flex lg:items-start w-full">
      <div className="flex-1 min-w-0 px-3 sm:px-4 lg:px-6 py-3 pb-24 lg:pb-4">
        <div className="flex gap-4">
          {/* Left Sidebar Navigation */}
          <nav className="hidden lg:block w-56 shrink-0" aria-label="Sections">
            <div className="sticky top-20 space-y-5">
              {NAV_GROUPS.map((group) => {
                const items = availableTabs.filter((tab) => NAV_META[tab.id].group === group.id);
                if (items.length === 0) return null;
                return (
                  <div key={group.id}>
                    <p className="px-3 mb-1.5 text-[0.7857rem] font-semibold uppercase tracking-wider text-ink-500 flex items-center gap-1.5">
                      {group.label}
                    </p>
                    <ul className="space-y-0.5">
                      {items.map((tab) => {
                        const meta = NAV_META[tab.id];
                        const Icon = meta.icon;
                        const active = activeTab === tab.id;
                        return (
                          <li key={tab.id}>
                            <button
                              type="button"
                              aria-current={active ? 'page' : undefined}
                              title={meta.hint}
                              onClick={() => setActiveTab(tab.id)}
                              className={`w-full flex items-center gap-2.5 h-10 px-3 rounded-xl text-sm text-left transition-colors ${active
                                ? 'bg-brand-50 text-brand-700 font-semibold ring-1 ring-inset ring-brand-100'
                                : 'text-ink-600 font-medium hover:text-ink-900 hover:bg-ink-100'
                              }`}
                            >
                              <Icon className={`w-[1.2857rem] h-[1.2857rem] shrink-0 ${active ? 'text-brand-600' : 'text-ink-400'}`} />
                              <span className="truncate">{meta.label}</span>
                              {tab.id === 'alerts' && alertCount > 0 && (
                                <span className="ml-auto min-w-[1.2857rem] h-[1.2857rem] px-1 rounded-full bg-red-600 text-white text-[0.7143rem] font-semibold flex items-center justify-center leading-none">
                                  {alertCount}
                                </span>
                              )}
                              {active && !(tab.id === 'alerts' && alertCount > 0) && <ChevronRight className="w-4 h-4 text-brand-500 ml-auto" />}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                );
              })}
            </div>
          </nav>

          {/* Main Content Area */}
          <div className="flex-1 min-w-0">
            {/* Alert Banner */}
            {alertsOn && alertCount > 0 && !isAlertSidebarOpen && activeTab !== 'alerts' && (
              <div role="status" className="flex flex-wrap items-center justify-between gap-2 sm:gap-3 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 sm:px-4 sm:py-3 mb-3 sm:mb-4 animate-fade-in">
                <p className="flex items-center gap-2 text-xs sm:text-sm font-medium text-red-800 min-w-0 flex-1">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span className="line-clamp-2">
                    {alertCount === 1
                      ? '1 alert needs your review.'
                      : `${alertCount} alerts need your review.`}
                  </span>
                </p>
                <div className="flex items-center gap-2 shrink-0">
                  <button type="button" className="ah-btn ah-btn-secondary ah-btn-sm shrink-0" onClick={() => setActiveTab('alerts')}>
                    Open Alerts
                  </button>
                  <button type="button" className="ah-btn ah-btn-sm bg-red-600 text-white border border-red-600 hover:bg-red-700 shrink-0" onClick={() => setIsAlertSidebarOpen(true)}>
                    Review
                  </button>
                </div>
              </div>
            )}

            {/* Tab Content */}
            <div className="ah-card flex flex-col">
              <div className="p-3 sm:p-4 flex-1 flex flex-col">
                {activeTab === 'info' && (
                  <OrganizationInfo
                    organization={organization}
                    onUpdate={fetchOrganization}
                    onNavigate={setActiveTab}
                    alertCount={alertsOn ? alertCount : 0}
                    onOpenAlerts={() => setIsAlertSidebarOpen(true)}
                  />
                )}
                {activeTab === 'employees' && (
                  <OrganizationEmployees
                    organizationId={id}
                    organization={organization}
                    modules={modules}
                    isAlertSidebarOpen={isAlertSidebarOpen}
                    activeSubTab={activeSubTab}
                    onSubTabChange={(subTabId) => setActiveTab('employees', subTabId)}
                  />
                )}
                {activeTab === 'cameras' && (
                  <OrganizationCameras
                    organizationId={id}
                    organization={organization}
                    modules={modules}
                  />
                )}
                {activeTab === 'locations' && (
                  <OrganizationLocations
                    organizationId={id}
                    organization={organization}
                  />
                )}
                {activeTab === 'rules' && (
                  <OrganizationRules
                    organizationId={id}
                    organization={organization}
                    onUpdate={fetchOrganization}
                  />
                )}
                {activeTab === 'statistics' && (
                  <OrganizationStatistics
                    organization={organization}
                  />
                )}
                {activeTab === 'visitors' && (
                  <OrganizationVisitors
                    organizationId={id}
                    organization={organization}
                    activeSubTab={activeSubTab}
                    onSubTabChange={(subTabId) => setActiveTab('visitors', subTabId)}
                    onOpenEntryLog={() => setActiveTab('access', 'floorLogs')}
                  />
                )}
                {activeTab === 'access' && (
                  <OrganizationAccessControl
                    organizationId={id}
                    organization={organization}
                    activeSubTab={activeSubTab}
                    onSubTabChange={(subTabId) => setActiveTab('access', subTabId)}
                  />
                )}
                {activeTab === 'alerts' && alertsOn && (
                  <OrganizationAlertsTab
                    key={`alerts-tab-${id}`}
                    organizationId={id}
                    canClean={isSuperAdmin || hasRole('org_admin')}
                    canAssign={isSuperAdmin || hasRole('org_admin') || hasRole('security') || hasRole('manager')}
                    onAlertCountChange={handleAlertCountChange}
                    focusAlertId={focusAlertId}
                    onFocusDone={() => setFocusAlertId(null)}
                  />
                )}
                {activeTab === 'onsite' && (
                  <OnSiteRoster
                    organizationId={id}
                    onOpenEntryLog={() => navigate(`${getOrganizationBasePath()}/access`)}
                  />
                )}
                {activeTab === 'events' && (
                  <OrganizationEvents
                    organization={organization}
                    orgId={id}
                    segments={tabPathSegments.slice(1)}
                    go={(sub, options) => navigate(`${getOrganizationBasePath()}/events${sub ? `/${sub}` : ''}`, options)}
                  />
                )}
                {activeTab === 'accounts' && (
                  <OrganizationAccounts
                    organizationId={id}
                    organization={organization}
                  />
                )}
                {activeTab === 'lpr' && (
                  <OrganizationLPR
                    organization={organization}
                    activeSubTab={activeSubTab}
                    onSubTabChange={(subTabId) => setActiveTab('lpr', subTabId)}
                  />
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Alert Sidebar: fixed popup on mobile, right-hand column on desktop */}
      {isAlertSidebarOpen && alertsOn && (
        <aside className="fixed right-3 bottom-20 z-40 w-[calc(100vw-1.5rem)] sm:w-96 shadow-2xl lg:sticky lg:right-auto lg:bottom-auto lg:top-20 lg:z-auto lg:shadow-none lg:shrink-0 lg:mr-6 lg:mt-3">
          <OrganizationAlerts
            key={id}
            canClean={isSuperAdmin || hasRole('org_admin')}
            organizationId={id}
            activeTab={activeTab}
            showActivityLog={false}
            onCloseSidebar={() => {
              setIsAlertSidebarOpen(false);
              setFocusAlertId(null);
            }}
            onOpenFullTab={() => {
              setIsAlertSidebarOpen(false);
              setActiveTab('alerts');
            }}
            onAlertCountChange={handleAlertCountChange}
            focusAlertId={focusAlertId}
            onFocusDone={() => setFocusAlertId(null)}
          />
        </aside>
      )}
      </div>

      {/* Mobile Bottom Navigation — fixed 5-slot grid (no half-cut-off items) */}
      {(() => {
        const showMore = availableTabs.length > 5;
        let pinnedTabs = availableTabs;
        if (showMore) {
          const firstThree = availableTabs.slice(0, 3);
          const activeObj = availableTabs.find((t) => t.id === activeTab);
          const fourth = activeObj && !firstThree.some((t) => t.id === activeObj.id) ? activeObj : availableTabs[3];
          pinnedTabs = [...firstThree, fourth];
        }
        const colsClass = showMore || availableTabs.length === 5
          ? 'grid-cols-5'
          : availableTabs.length === 4 ? 'grid-cols-4'
          : availableTabs.length === 3 ? 'grid-cols-3'
          : availableTabs.length === 2 ? 'grid-cols-2' : 'grid-cols-1';
        return (
          <nav
            className="lg:hidden fixed bottom-0 left-0 right-0 z-40 border-t border-line bg-surface/95 backdrop-blur-sm shadow-lg"
            style={{ paddingBottom: 'max(0.25rem, env(safe-area-inset-bottom))' }}
            aria-label="Sections"
          >
            <div className={`grid ${colsClass} gap-1 px-1.5 pt-1.5`}>
              {pinnedTabs.map((tab) => {
                const meta = NAV_META[tab.id];
                const Icon = meta.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    aria-current={active ? 'page' : undefined}
                    onClick={() => setActiveTab(tab.id)}
                    className={`flex flex-col items-center justify-center gap-0.5 h-13 py-1.5 px-1 rounded-xl text-[0.7857rem] font-medium min-w-0 transition-colors ${active
                      ? 'bg-brand-50 text-brand-700 font-semibold'
                      : 'text-fg-muted hover:text-fg hover:bg-surface-muted'
                    }`}
                  >
                    <Icon className={`w-[1.2857rem] h-[1.2857rem] shrink-0 ${active ? 'text-brand-600' : 'text-fg-subtle'}`} />
                    <span className="w-full truncate text-center leading-tight">{meta.shortLabel}</span>
                  </button>
                );
              })}
              {showMore && (
                <button
                  type="button"
                  onClick={() => setIsMobileMenuOpen(true)}
                  aria-label="All sections"
                  className={`flex flex-col items-center justify-center gap-0.5 h-13 py-1.5 px-1 rounded-xl text-[0.7857rem] font-medium min-w-0 transition-colors ${isMobileMenuOpen
                    ? 'bg-brand-50 text-brand-700 font-semibold'
                    : 'text-fg-muted hover:text-fg hover:bg-surface-muted'
                  }`}
                >
                  <LayoutGrid className="w-[1.2857rem] h-[1.2857rem] shrink-0 text-brand-600" />
                  <span className="w-full truncate text-center leading-tight">More</span>
                </button>
              )}
            </div>
          </nav>
        );
      })()}

    </div>
  );
};

export default OrganizationDetail;
