import React, { useState, useEffect, useMemo } from 'react';
import moment from 'moment';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Cell, AreaChart, Area, Legend,
} from 'recharts';
import {
  Users, MapPin, CalendarDays, Copy, Check, Globe, Mail, Phone,
  Building2, TrendingUp, UserCheck, Activity, Clock,
  ArrowRight, CheckCircle2, ChevronDown, ShieldAlert,
  HelpCircle, Info, AlertTriangle, Wifi, WifiOff, User, Car, Video, BarChart3, Shield, Layers as LayersIcon,
  UserRoundCheck, ShieldCheck, RefreshCw, Radio,
} from 'lucide-react';
import {
  organizationsService, camerasService, locationsService, CAMERA_STATUS,
} from '../../../services/organizationsService';
import { useToast } from '../../../contexts/ToastContext';
import { getOrgModules, hasAlerts, hasEmployeeDirectory, hasPeopleModule, usesCameras } from '../../../utils/modules';
import { CHART_COLORS, chartTooltipStyle } from '../../../utils/chartTheme';
import { ChartBox, axisProps, chartCursor } from '../../common/analytics/AnalyticsKit';

// Matches the page size the Cameras / Locations tabs request
const LIST_LIMIT = 100;

// ── Look and feel: the same family as the Who's Here Now tab ─────────────
// Each kind of thing keeps one color across the page:
// employees green, visitors amber, cameras blue, totals indigo, problems red.

const HOME_COLORS = {
  employees: '#10B981', // emerald-500
  visitors: '#F59E0B', // amber-500
  total: '#6366F1', // indigo-500
  good: '#10B981',
  watch: '#F59E0B',
  problem: '#EF4444', // red-500
};

const TINTS = {
  indigo: {
    card: 'bg-gradient-to-br from-indigo-50/70 to-purple-50/50 dark:from-indigo-950/20 dark:to-purple-950/10 border-indigo-100/60 dark:border-indigo-900/30',
    hover: 'hover:border-indigo-200 dark:hover:border-indigo-800',
    label: 'text-indigo-700 dark:text-indigo-400',
  },
  emerald: {
    card: 'bg-gradient-to-br from-emerald-50/70 to-teal-50/50 dark:from-emerald-950/20 dark:to-teal-950/10 border-emerald-100/60 dark:border-emerald-900/30',
    hover: 'hover:border-emerald-200 dark:hover:border-emerald-800',
    label: 'text-emerald-700 dark:text-emerald-400',
  },
  amber: {
    card: 'bg-gradient-to-br from-amber-50/70 to-orange-50/50 dark:from-amber-950/20 dark:to-orange-950/10 border-amber-100/60 dark:border-amber-900/30',
    hover: 'hover:border-amber-200 dark:hover:border-amber-800',
    label: 'text-amber-700 dark:text-amber-400',
  },
  blue: {
    card: 'bg-gradient-to-br from-blue-50/70 to-sky-50/50 dark:from-blue-950/20 dark:to-sky-950/10 border-blue-100/60 dark:border-blue-900/30',
    hover: 'hover:border-blue-200 dark:hover:border-blue-800',
    label: 'text-blue-700 dark:text-blue-400',
  },
  red: {
    card: 'bg-gradient-to-br from-red-50 to-rose-50/70 dark:from-red-950/30 dark:to-rose-950/20 border-red-200 dark:border-red-900/50',
    hover: 'hover:border-red-300 dark:hover:border-red-800',
    label: 'text-red-700 dark:text-red-400',
  },
  slate: {
    card: 'bg-gray-50/80 dark:bg-white/5 border-gray-200/80 dark:border-white/10',
    hover: 'hover:border-gray-300 dark:hover:border-white/20',
    label: 'text-gray-600 dark:text-gray-300',
  },
};

const PILL_TONES = {
  emerald: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-400 dark:border-emerald-800',
  amber: 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/50 dark:text-amber-400 dark:border-amber-800',
  red: 'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/50 dark:text-red-400 dark:border-red-800',
  indigo: 'bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-950/50 dark:text-indigo-400 dark:border-indigo-800',
  gray: 'bg-gray-50 text-gray-600 border-gray-200 dark:bg-white/5 dark:text-gray-300 dark:border-white/10',
};

const NOTE_TONES = {
  bad: {
    row: 'bg-red-50 border-red-200 text-red-800 dark:bg-red-950/30 dark:border-red-900/40 dark:text-red-300',
    icon: 'bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-400',
  },
  warn: {
    row: 'bg-amber-50 border-amber-200 text-amber-900 dark:bg-amber-950/30 dark:border-amber-900/40 dark:text-amber-300',
    icon: 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-400',
  },
  good: {
    row: 'bg-emerald-50 border-emerald-200 text-emerald-800 dark:bg-emerald-950/30 dark:border-emerald-900/40 dark:text-emerald-300',
    icon: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400',
  },
};

const BTN = 'inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-gray-700 dark:text-gray-200 bg-gray-50 dark:bg-white/5 border border-gray-200 dark:border-white/10 rounded-xl hover:bg-gray-100 dark:hover:bg-white/10 transition shadow-sm shrink-0 disabled:opacity-60';
const BTN_DANGER = 'inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold text-white bg-red-600 rounded-xl hover:bg-red-700 transition shadow-sm shadow-red-500/20 shrink-0';
const BTN_PRIMARY = 'inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold text-white bg-brand-600 rounded-xl hover:bg-brand-700 transition shadow-sm shadow-brand-500/20 shrink-0';

const Pill = ({ tone = 'emerald', children }) => (
  <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border whitespace-nowrap ${PILL_TONES[tone] || PILL_TONES.gray}`}>
    {children}
  </span>
);

// White card with a title row, like the roster card on Who's Here Now
const Card = ({
  icon: Icon, iconClass = 'text-indigo-600 dark:text-indigo-400', title, titleId, badge, subtitle, aside,
  bodyClassName = 'p-4', className = '', children,
}) => (
  <section
    aria-labelledby={titleId}
    className={`bg-white dark:bg-canvas rounded-2xl border border-gray-200 dark:border-white/10 shadow-sm overflow-hidden ${className}`}
  >
    <header className="flex items-center justify-between gap-3 px-4 py-3 border-b border-gray-100 dark:border-white/5">
      <div className="min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          {Icon && <Icon className={`w-4 h-4 shrink-0 ${iconClass}`} />}
          <h3 id={titleId} className="text-base font-bold text-gray-900 dark:text-white">{title}</h3>
          {badge}
        </div>
        {subtitle && <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">{subtitle}</p>}
      </div>
      {aside && <div className="shrink-0">{aside}</div>}
    </header>
    <div className={bodyClassName}>{children}</div>
  </section>
);

// One number, with the Who's Here Now card anatomy: small caps label, icon, big number, hint
const StatCard = ({ icon: Icon, iconClass, label, value, hint, hintTone, tint = 'indigo', onClick }) => {
  const t = TINTS[tint] || TINTS.indigo;
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`group text-left w-full min-w-0 p-3.5 rounded-xl border ${t.card} ${onClick ? `cursor-pointer transition hover:shadow-md hover:-translate-y-0.5 ${t.hover} focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500` : ''}`}
    >
      <div className={`flex items-center justify-between gap-2 ${t.label}`}>
        <span className="text-xs font-semibold uppercase tracking-wider truncate">{label}</span>
        {Icon && <Icon className={`w-4 h-4 shrink-0 ${iconClass || ''}`} />}
      </div>
      <div className="mt-2 flex items-center justify-between gap-2">
        <span className="text-2xl font-black text-gray-900 dark:text-white tabular-nums truncate">{value}</span>
        {onClick && <ArrowRight className={`w-3.5 h-3.5 shrink-0 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition ${t.label}`} />}
      </div>
      {hint && (
        <p className={`text-[0.7857rem] mt-0.5 truncate ${hintTone === 'warn' ? 'font-semibold text-amber-700 dark:text-amber-400' : 'text-gray-500 dark:text-gray-400'}`}>
          {hint}
        </p>
      )}
    </Tag>
  );
};

const DetailRow = ({ label, children, onCopy, copied }) => (
  <div className="flex items-start justify-between gap-4 py-2.5">
    <dt className="text-xs text-gray-500 dark:text-gray-400 shrink-0 pt-0.5">{label}</dt>
    <dd className="flex items-center gap-1.5 min-w-0 text-sm text-gray-900 dark:text-white text-right">
      <span className="min-w-0 break-words">{children}</span>
      {onCopy && (
        <button
          type="button"
          onClick={onCopy}
          className="shrink-0 w-6 h-6 inline-flex items-center justify-center rounded-md text-gray-400 hover:text-gray-600 hover:bg-gray-100 dark:hover:bg-white/10 transition-colors"
          aria-label={`Copy ${label}`}
          title="Copy"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
        </button>
      )}
    </dd>
  </div>
);

const OrganizationInfo = ({ organization, onNavigate, alertCount = 0, onOpenAlerts }) => {
  const { error: showError } = useToast();
  const [copiedField, setCopiedField] = useState(null);

  const [loading, setLoading] = useState(true);
  const [attendanceStats, setAttendanceStats] = useState(null);
  const [visitorStats, setVisitorStats] = useState(null);
  const [departmentStats, setDepartmentStats] = useState(null);

  const [assetsLoading, setAssetsLoading] = useState(true);
  const [cameras, setCameras] = useState(null);
  const [locations, setLocations] = useState(null);

  // Refresh button: bumping this reloads the numbers on this page
  const [refreshKey, setRefreshKey] = useState(0);
  const [lastRefreshed, setLastRefreshed] = useState(new Date());

  const orgId = organization?.id || organization?.uuid;

  // Attendance / visitor / department statistics
  useEffect(() => {
    const fetchAllData = async () => {
      if (!orgId) return;
      setLoading(true);
      try {
        const [attendanceData, visitorData, deptData] = await Promise.all([
          organizationsService.getAttendanceStats(orgId).catch((err) => {
            console.error('Error fetching attendance stats:', err);
            return { success: false };
          }),
          organizationsService.getVisitorStats(orgId).catch((err) => {
            console.error('Error fetching visitor stats:', err);
            return { success: false };
          }),
          organizationsService.getDepartmentAttendance(orgId).catch((err) => {
            console.error('Error fetching department stats:', err);
            return { success: false };
          }),
        ]);
        if (attendanceData.success) setAttendanceStats(attendanceData.data);
        if (visitorData.success) setVisitorStats(visitorData.data);
        if (deptData.success) setDepartmentStats(deptData.data);
      } catch (error) {
        console.error('Error fetching organization statistics:', error);
        showError('Failed to fetch organization statistics');
      } finally {
        setLoading(false);
        setLastRefreshed(new Date());
      }
    };
    fetchAllData();
  }, [orgId, showError, refreshKey]);

  // Cameras and locations, for real camera health and coverage
  useEffect(() => {
    const fetchAssets = async () => {
      if (!orgId) return;
      setAssetsLoading(true);
      const [cameraRes, locationRes] = await Promise.all([
        camerasService.list({ organization_id: orgId, per_page: LIST_LIMIT }).catch((err) => {
          console.error('Error fetching cameras:', err);
          return null;
        }),
        locationsService.list({ organization_id: orgId, per_page: LIST_LIMIT, is_active: true }).catch((err) => {
          console.error('Error fetching locations:', err);
          return null;
        }),
      ]);
      setCameras(cameraRes ? cameraRes.data?.items || [] : null);
      setLocations(locationRes ? locationRes.data?.items || [] : null);
      setAssetsLoading(false);
    };
    fetchAssets();
  }, [orgId, refreshKey]);

  const cameraStats = useMemo(() => {
    if (!cameras) return null;
    const count = (status) => cameras.filter((c) => c.status === status).length;
    const online = count(CAMERA_STATUS.ONLINE);
    const offline = count(CAMERA_STATUS.OFFLINE);
    const error = count(CAMERA_STATUS.ERROR);
    const linked = cameras.filter((c) => c.location_id).length;
    const coveredLocationIds = new Set(cameras.map((c) => c.location_id).filter(Boolean));
    return {
      total: cameras.length,
      online,
      offline,
      error,
      unknown: cameras.length - online - offline - error,
      disabled: cameras.filter((c) => c.is_active === false).length,
      linked,
      unlinked: cameras.length - linked,
      locationsWithoutCameras: locations ? locations.filter((l) => !coveredLocationIds.has(l.id)).length : null,
      truncated: cameras.length >= LIST_LIMIT,
    };
  }, [cameras, locations]);

  const copyToClipboard = (text, field) => {
    navigator.clipboard.writeText(text);
    setCopiedField(field);
    setTimeout(() => setCopiedField(null), 2000);
  };

  const formatDate = (dateString) => {
    if (!dateString) return '—';
    return new Date(dateString).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  };

  const getDaysActive = () => {
    if (!organization.created_at) return 0;
    return Math.floor((new Date() - new Date(organization.created_at)) / (1000 * 60 * 60 * 24));
  };

  const enabledFeatures = organization.enabled_features || {};
  const modules = getOrgModules(organization);
  const hasAttendanceFeature = modules.employee_attendance;
  const hasVisitorFeature = modules.visitor_management;

  // Real values only — null renders as "—" rather than an invented number
  const activeToday = attendanceStats?.active_today ?? organization.active_employees_today ?? null;
  const attendanceRate = attendanceStats?.attendance_rate ?? organization.attendance_rate ?? null;

  const asList = (data) => (Array.isArray(data) ? data : []);
  const attendanceTrendData = asList(attendanceStats?.trend_data);
  const punctualityData = asList(attendanceStats?.punctuality_data);
  const employeeTrendData = asList(attendanceStats?.employee_trend);
  const departmentAttendanceData = asList(departmentStats);
  const visitorTrendData = asList(visitorStats?.monthly_trend);
  const visitorWeeklyData = asList(visitorStats?.weekly_activity);
  const totalVisitorsToday = visitorStats?.visitors_today ?? null;
  const activeVisitors = visitorStats?.active_visitors ?? null;

  const featureList = [
    { key: 'employee_attendance', label: 'Employee attendance', enabled: modules.employee_attendance, icon: UserCheck },
    { key: 'visitor_management', label: 'Visitors', enabled: modules.visitor_management, icon: UserRoundCheck },
    { key: 'access_control', label: 'Entry log & alerts', enabled: modules.access_control, icon: ShieldCheck },
    { key: 'lpr_integration', label: 'Vehicle number plates', enabled: modules.lpr_integration, icon: Car },
    { key: 'camera_integration', label: 'Cameras', enabled: enabledFeatures.camera_integration, icon: Video },
    { key: 'multi_location', label: 'Multiple sites', enabled: enabledFeatures.multi_location, icon: Building2 },
    { key: 'advanced_analytics', label: 'Advanced reports', enabled: enabledFeatures.advanced_analytics, icon: BarChart3 },
    { key: 'security_alerts', label: 'Security alerts', enabled: enabledFeatures.security_alerts, icon: Shield },
  ];

  const hours = organization.working_hours || {};
  const workingHours = hours.start && hours.end ? `${hours.start} – ${hours.end}` : 'Not set';
  const workingDays = Array.isArray(hours.days) && hours.days.length
    ? hours.days.map((d) => ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d]).join(', ')
    : 'Not set';

  const dash = (v, suffix = '') => (v === null || v === undefined ? '—' : `${v}${suffix}`);

  const go = (tabId, subTabId) => { if (typeof onNavigate === 'function') onNavigate(tabId, subTabId); };

  // Which sections this organization actually has (so a button never leads nowhere)
  const alertsOn = hasAlerts(modules);
  const locationsOn = enabledFeatures.multi_location !== false;
  const camerasOn = usesCameras(modules) && enabledFeatures.camera_integration !== false;
  const employeesOn = hasEmployeeDirectory(modules);
  const peopleOn = hasPeopleModule(modules);

  const refreshing = loading || assetsLoading;

  // ── Today at a glance: a few big, plain numbers ────────────────────────
  const glance = [];
  if (hasAttendanceFeature) {
    glance.push({
      key: 'employees', icon: UserCheck, label: 'Employees at work today', tint: 'emerald',
      value: dash(activeToday),
      hint: organization.employees_count ? `out of ${organization.employees_count} employees` : undefined,
      onClick: () => go('employees', 'list'),
    });
  }
  if (hasVisitorFeature) {
    glance.push({
      key: 'visitors', icon: UserRoundCheck, label: 'Visitors inside now', tint: 'amber',
      value: dash(activeVisitors),
      hint: totalVisitorsToday !== null ? `${totalVisitorsToday} visited today` : undefined,
      onClick: () => go('visitors', 'activeVisitors'),
    });
  }
  if (alertsOn) {
    glance.push({
      key: 'alerts', icon: ShieldAlert, label: 'Alerts to review',
      tint: alertCount > 0 ? 'red' : 'indigo',
      value: alertCount,
      hint: alertCount > 0 ? 'Tap to see who and where' : 'Nothing to review',
      onClick: onOpenAlerts,
    });
  }
  if (camerasOn) {
    const problems = cameraStats ? cameraStats.offline + cameraStats.error : 0;
    glance.push({
      key: 'cameras', icon: Video, label: 'Cameras working', tint: 'blue',
      value: cameraStats ? `${cameraStats.online} of ${cameraStats.total}` : assetsLoading ? '…' : '—',
      hint: cameraStats
        ? (cameraStats.total === 0 ? 'No cameras added yet' : problems > 0 ? `${problems} not working` : 'All working')
        : undefined,
      hintTone: problems > 0 ? 'warn' : undefined,
      onClick: () => go('cameras'),
    });
  }

  // ── Needs your attention: only real problems, each with one button ─────
  const attention = [];
  if (alertsOn && alertCount > 0) {
    attention.push({
      key: 'alerts', icon: ShieldAlert, tone: 'bad',
      text: `${alertCount} ${alertCount === 1 ? 'alert' : 'alerts'} to review: ${alertCount === 1 ? 'someone was' : 'people were'} not recognised or not allowed in.`,
      action: 'Review', onClick: onOpenAlerts,
    });
  }
  if (camerasOn && cameraStats) {
    const down = cameraStats.offline + cameraStats.error;
    if (down > 0) {
      attention.push({
        key: 'cams-down', icon: WifiOff, tone: 'warn',
        text: `${down} ${down === 1 ? 'camera is' : 'cameras are'} not working, so people nearby may not be recorded.`,
        action: 'Check cameras', onClick: () => go('cameras'),
      });
    }
    if (cameraStats.locationsWithoutCameras > 0 && locationsOn) {
      attention.push({
        key: 'areas-nocam', icon: MapPin, tone: 'warn',
        text: `${cameraStats.locationsWithoutCameras} ${cameraStats.locationsWithoutCameras === 1 ? 'area has' : 'areas have'} no camera.`,
        action: 'Add a camera', onClick: () => go('cameras'),
      });
    }
  }
  if (employeesOn && (organization.employees_count || 0) === 0) {
    attention.push({
      key: 'no-employees', icon: User, tone: 'warn',
      text: 'No employees added yet. Attendance tracking won’t work until you add your team.',
      action: 'Add employees', onClick: () => go('employees', 'list'),
    });
  }
  if (camerasOn && locationsOn && (organization.locations_count || 0) === 0) {
    attention.push({
      key: 'no-locations', icon: MapPin, tone: 'warn',
      text: 'No sites or areas set up. Cameras need a location to work properly.',
      action: 'Add a site', onClick: () => go('locations'),
    });
  }

  // Header status: one dot and one pill that sum up the list above
  const urgent = attention.some((item) => item.tone === 'bad');
  const status = attention.length === 0
    ? { tone: 'emerald', dot: 'bg-emerald-500', label: 'All good' }
    : urgent
      ? { tone: 'red', dot: 'bg-red-500', ping: 'bg-red-400', label: `${attention.length} ${attention.length === 1 ? 'needs' : 'need'} attention` }
      : { tone: 'amber', dot: 'bg-amber-500', label: `${attention.length} ${attention.length === 1 ? 'thing' : 'things'} to check` };

  // ── Getting started: shown until the basics are in place ───────────────
  const setupSteps = [
    locationsOn && { key: 'loc', text: 'Add your sites or areas, such as gates, floors and rooms', done: (organization.locations_count || 0) > 0, tab: 'locations', action: 'Add Site' },
    camerasOn && { key: 'cam', text: 'Connect a camera to one of those areas', done: (organization.cameras_count || 0) > 0, tab: 'cameras', action: 'Add Camera' },
    employeesOn && { key: 'emp', text: 'Add your employees', done: (organization.employees_count || 0) > 0, tab: 'employees', action: 'Add Employee' },
  ].filter(Boolean);
  const setupDone = setupSteps.filter((step) => step.done).length;
  const showSetup = setupSteps.length > 0 && setupDone < setupSteps.length;

  // ── Your setup in numbers (small, secondary) ───────────────────────────
  const summary = [
    { icon: Users, iconClass: 'text-emerald-600 dark:text-emerald-400', label: 'Employees', value: organization.employees_count || 0, hint: 'in your directory' },
    { icon: LayersIcon, iconClass: 'text-purple-600 dark:text-purple-400', label: 'Departments', value: organization.departments_count || 0, hint: 'teams' },
    {
      icon: MapPin, iconClass: 'text-indigo-600 dark:text-indigo-400', label: 'Sites & areas', value: organization.locations_count || 0,
      hint: cameraStats?.locationsWithoutCameras ? `${cameraStats.locationsWithoutCameras} without a camera` : 'places you cover',
    },
    {
      icon: Video, iconClass: 'text-blue-600 dark:text-blue-400', label: 'Cameras', value: organization.cameras_count || 0,
      hint: cameraStats ? `${cameraStats.online} working` : assetsLoading ? 'Checking…' : 'Status unavailable',
    },
  ];

  const hasCharts = hasAttendanceFeature || hasVisitorFeature;

  return (
    <div className="space-y-6 animate-fade-in overflow-y-auto pr-1 pb-4">
      {/* 1. Today at a glance, with what needs attention underneath */}
      <section
        aria-labelledby="home-glance"
        className="bg-white dark:bg-canvas rounded-2xl border border-ink-200 dark:border-white/10 p-5 shadow-sm"
      >
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="relative flex h-4 w-4 shrink-0">
              {status.ping && <span className={`animate-ping absolute inline-flex h-full w-full rounded-full ${status.ping} opacity-75`} />}
              <span className={`relative inline-flex rounded-full h-4 w-4 ${status.dot}`} />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 id="home-glance" className="text-xl font-bold text-gray-900 dark:text-white">Today at a Glance</h2>
                <Pill tone={status.tone}>{status.label}</Pill>
              </div>
              <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
                How things are going right now. Tap a number to see details.
                Last updated {moment(lastRefreshed).format('HH:mm:ss')}.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => setRefreshKey((k) => k + 1)}
              disabled={refreshing}
              className={BTN}
              title="Load the latest numbers"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            {peopleOn && (
              <button type="button" onClick={() => go('onsite')} className={BTN} title="Everyone currently inside, live">
                <Radio className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                Who&apos;s Here Now
              </button>
            )}
          </div>
        </div>

        {glance.length > 0 && (
          <div className={`grid grid-cols-2 ${glance.length >= 4 ? 'md:grid-cols-4' : glance.length === 3 ? 'md:grid-cols-3' : ''} gap-4 mt-5 pt-5 border-t border-gray-100 dark:border-white/5`}>
            {glance.map(({ key, ...tile }) => <StatCard key={key} {...tile} />)}
          </div>
        )}

        <div className={glance.length > 0 ? 'mt-5' : 'mt-5 pt-5 border-t border-gray-100 dark:border-white/5'}>
          <h3 id="home-attention" className="text-xs font-semibold uppercase tracking-wider text-gray-500 dark:text-gray-400 mb-2">
            Needs Your Attention
          </h3>
          <div className="space-y-2" aria-labelledby="home-attention">
            {attention.length === 0 ? (
              <div className={`flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl border ${NOTE_TONES.good.row}`}>
                <span className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${NOTE_TONES.good.icon}`}>
                  <CheckCircle2 className="w-3.5 h-3.5" />
                </span>
                <p className="text-sm font-medium">All good. Nothing needs your attention right now.</p>
              </div>
            ) : attention.map(({ key, icon: Icon, tone, text, action, onClick }) => (
              <div
                key={key}
                className={`flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border ${NOTE_TONES[tone].row}`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${NOTE_TONES[tone].icon}`}>
                    <Icon className="w-3.5 h-3.5" />
                  </span>
                  <p className="text-sm font-medium">{text}</p>
                </div>
                <button type="button" onClick={onClick} className={`${tone === 'bad' ? BTN_DANGER : BTN} self-start sm:self-auto`}>
                  {action} <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 2. Getting started (new organizations) */}
      {showSetup && (
        <Card
          titleId="home-setup"
          icon={HelpCircle}
          iconClass="text-brand-600 dark:text-brand-400"
          title="Get Started"
          badge={<Pill tone="indigo">{setupDone} of {setupSteps.length} done</Pill>}
          subtitle="A few quick steps to get everything running. Do them in order."
          bodyClassName="px-4 pt-3 pb-1"
        >
          <div
            className="h-1.5 rounded-full bg-gray-100 dark:bg-white/5 overflow-hidden"
            role="progressbar"
            aria-label="Setup progress"
            aria-valuemin={0}
            aria-valuemax={setupSteps.length}
            aria-valuenow={setupDone}
          >
            <div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${(setupDone / setupSteps.length) * 100}%` }} />
          </div>
          <ol className="mt-1 divide-y divide-gray-100 dark:divide-white/5">
            {setupSteps.map((step, index) => (
              <li key={step.key} className="flex items-center justify-between gap-3 py-3">
                <span className="flex items-center gap-2.5 min-w-0">
                  <span
                    className={`w-7 h-7 rounded-full flex items-center justify-center font-bold text-[0.7857rem] shrink-0 ${step.done
                      ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400'
                      : 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-400'
                      }`}
                  >
                    {step.done ? <Check className="w-3.5 h-3.5" /> : index + 1}
                  </span>
                  <span className={`text-sm ${step.done ? 'text-gray-400 line-through' : 'font-medium text-gray-900 dark:text-white'}`}>
                    {step.text}
                  </span>
                </span>
                {step.done ? (
                  <Pill tone="emerald">Done</Pill>
                ) : (
                  <button type="button" onClick={() => go(step.tab)} className={BTN_PRIMARY}>
                    {step.action}
                  </button>
                )}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {/* 3. Setup in numbers */}
      <Card
        titleId="home-numbers"
        icon={BarChart3}
        title="Your Organization in Numbers"
        subtitle="What is set up so far: people, teams, places and cameras."
      >
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {summary.map((cell) => <StatCard key={cell.label} tint="slate" {...cell} />)}
        </div>
      </Card>

      {/* 4. Trends and organization details */}
      <section aria-labelledby="home-trends" className="space-y-3">
        <div>
          <h2 id="home-trends" className="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
            Trends
          </h2>
          <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">How attendance and visits have changed over time.</p>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
          {/* Main column: activity charts */}
          <div className="xl:col-span-2 space-y-4">
            {hasAttendanceFeature && (
              <>
                <Card
                  icon={CalendarDays}
                  iconClass="text-emerald-600 dark:text-emerald-400"
                  title="Employees Who Came to Work"
                  aside={attendanceRate !== null ? <Pill tone="emerald">Today: {attendanceRate}%</Pill> : undefined}
                >
                  <ChartBox loading={loading} hasData={attendanceTrendData.length > 0} emptyText="No attendance history yet">
                    <AreaChart data={attendanceTrendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                      <defs>
                        <linearGradient id="ov-attendance" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={HOME_COLORS.employees} stopOpacity={0.18} />
                          <stop offset="100%" stopColor={HOME_COLORS.employees} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                      <XAxis dataKey="name" {...axisProps} />
                      <YAxis {...axisProps} domain={[0, 100]} />
                      <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value}%`, 'Attendance']} />
                      <Area type="monotone" dataKey="value" stroke={HOME_COLORS.employees} strokeWidth={2.5} fill="url(#ov-attendance)" />
                    </AreaChart>
                  </ChartBox>
                </Card>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <Card icon={Clock} iconClass="text-emerald-600 dark:text-emerald-400" title="On Time, Late or Absent">
                    <ChartBox loading={loading} hasData={punctualityData.length > 0} emptyText="No arrival data yet" height="h-52">
                      <BarChart data={punctualityData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                        <XAxis dataKey="name" {...axisProps} />
                        <YAxis {...axisProps} />
                        <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
                        <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
                        <Bar dataKey="onTime" name="On Time" stackId="p" fill={HOME_COLORS.good} />
                        <Bar dataKey="late" name="Late" stackId="p" fill={HOME_COLORS.watch} />
                        <Bar dataKey="absent" name="Absent" stackId="p" fill={HOME_COLORS.problem} radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ChartBox>
                  </Card>

                  <Card icon={LayersIcon} iconClass="text-purple-600 dark:text-purple-400" title="Attendance by Department">
                    <ChartBox loading={loading} hasData={departmentAttendanceData.length > 0} emptyText="No department data yet" height="h-52">
                      <BarChart data={departmentAttendanceData} layout="vertical" margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
                        <CartesianGrid horizontal={false} stroke={CHART_COLORS.grid} />
                        <XAxis type="number" domain={[0, 100]} {...axisProps} />
                        <YAxis dataKey="name" type="category" width={69} {...axisProps} />
                        <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [`${value}%`, 'Attendance']} />
                        <Bar dataKey="rate" radius={[0, 4, 4, 0]} barSize={10.5}>
                          {departmentAttendanceData.map((entry, index) => (
                            <Cell key={`dept-${index}`} fill={entry.rate >= 85 ? HOME_COLORS.good : HOME_COLORS.watch} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ChartBox>
                  </Card>
                </div>

                {employeeTrendData.length > 0 && (
                  <Card icon={Users} title="Number of Employees Over Time">
                    <ChartBox loading={loading} hasData height="h-44">
                      <AreaChart data={employeeTrendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                        <defs>
                          <linearGradient id="ov-headcount" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={HOME_COLORS.total} stopOpacity={0.16} />
                            <stop offset="100%" stopColor={HOME_COLORS.total} stopOpacity={0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                        <XAxis dataKey="name" {...axisProps} />
                        <YAxis {...axisProps} />
                        <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value} employees`, 'Headcount']} />
                        <Area type="monotone" dataKey="value" stroke={HOME_COLORS.total} strokeWidth={2} fill="url(#ov-headcount)" />
                      </AreaChart>
                    </ChartBox>
                  </Card>
                )}
              </>
            )}

            {hasVisitorFeature && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Card icon={UserRoundCheck} iconClass="text-amber-600 dark:text-amber-400" title="Visitors This Week">
                  <ChartBox loading={loading} hasData={visitorWeeklyData.length > 0} emptyText="No visitor activity this week" height="h-52">
                    <BarChart data={visitorWeeklyData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                      <XAxis dataKey="name" {...axisProps} />
                      <YAxis {...axisProps} allowDecimals={false} />
                      <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [`${value} visitors`, 'Visitors']} />
                      <Bar dataKey="value" fill={HOME_COLORS.visitors} radius={[4, 4, 0, 0]} barSize={13.5} />
                    </BarChart>
                  </ChartBox>
                </Card>

                <Card icon={TrendingUp} iconClass="text-amber-600 dark:text-amber-400" title="Visitors Over Recent Months">
                  <ChartBox loading={loading} hasData={visitorTrendData.length > 0} emptyText="No visitor history yet" height="h-52">
                    <AreaChart data={visitorTrendData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id="ov-visitors" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={HOME_COLORS.visitors} stopOpacity={0.2} />
                          <stop offset="100%" stopColor={HOME_COLORS.visitors} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                      <XAxis dataKey="name" {...axisProps} />
                      <YAxis {...axisProps} allowDecimals={false} />
                      <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value} visitors`, 'Visitors']} />
                      <Area type="monotone" dataKey="value" stroke={HOME_COLORS.visitors} strokeWidth={2.5} fill="url(#ov-visitors)" />
                    </AreaChart>
                  </ChartBox>
                </Card>
              </div>
            )}

            {!hasCharts && (
              <Card icon={Activity} iconClass="text-gray-500 dark:text-gray-400" title="Activity">
                <div className="text-center py-8">
                  <Activity className="w-10 h-10 text-gray-300 dark:text-gray-600 mx-auto mb-2" />
                  <p className="text-sm text-gray-500 dark:text-gray-400">
                    Charts appear here once Employee Attendance or Visitors are switched on for your organization.
                  </p>
                  {employeesOn && (
                    <button type="button" onClick={() => go('employees', 'list')} className={`${BTN_PRIMARY} mt-3`}>
                      Enable Employee Attendance
                    </button>
                  )}
                </div>
              </Card>
            )}
          </div>

          {/* Side column: cameras, profile, features */}
          <div className="space-y-4">
            {camerasOn && (
              <Card
                icon={Video}
                iconClass="text-blue-600 dark:text-blue-400"
                title="Camera Health"
                aside={cameraStats?.truncated ? <Pill tone="gray">First {LIST_LIMIT} cameras</Pill> : undefined}
              >
                {assetsLoading ? (
                  <div className="space-y-3">
                    <div className="ah-skeleton h-8 w-24" />
                    <div className="ah-skeleton h-2 w-full rounded-full" />
                    <div className="ah-skeleton h-20 w-full" />
                  </div>
                ) : !cameraStats ? (
                  <p className="text-sm text-gray-500 dark:text-gray-400">We could not check your cameras just now. Please refresh in a moment.</p>
                ) : cameraStats.total === 0 ? (
                  <div className="text-center py-4">
                    <Video className="w-10 h-10 text-gray-300 dark:text-gray-600 mx-auto mb-2" />
                    <p className="text-sm font-semibold text-gray-700 dark:text-gray-300">No cameras added yet</p>
                    <button type="button" onClick={() => go('cameras')} className={`${BTN_PRIMARY} mt-3`}>
                      Add Your First Camera
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="flex items-baseline gap-2">
                      <span className="text-2xl font-black text-gray-900 dark:text-white tabular-nums">{cameraStats.online}</span>
                      <span className="text-xs text-gray-500 dark:text-gray-400">of {cameraStats.total} cameras working</span>
                    </div>

                    <div
                      className="mt-3 flex h-2 rounded-full overflow-hidden bg-gray-100 dark:bg-white/5"
                      role="img"
                      aria-label={`${cameraStats.online} online, ${cameraStats.offline} offline, ${cameraStats.error} with errors`}
                    >
                      {[
                        [cameraStats.online, HOME_COLORS.good],
                        [cameraStats.offline, HOME_COLORS.watch],
                        [cameraStats.error, HOME_COLORS.problem],
                      ].map(([value, color], i) => value > 0 && (
                        <span key={i} style={{ width: `${(value / cameraStats.total) * 100}%`, backgroundColor: color }} />
                      ))}
                    </div>

                    <ul className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                      {[
                        ['Working', cameraStats.online, HOME_COLORS.good, Wifi],
                        ['Not connected', cameraStats.offline, HOME_COLORS.watch, WifiOff],
                        ['Problem', cameraStats.error, HOME_COLORS.problem, AlertTriangle],
                      ].map(([label, value, color, Icon]) => (
                        <li key={label} className="flex items-center gap-1.5 text-gray-500 dark:text-gray-400">
                          <Icon className="w-3 h-3" style={{ color }} />
                          {label} <span className="font-semibold text-gray-900 dark:text-white tabular-nums">{value}</span>
                        </li>
                      ))}
                    </ul>

                    <dl className="mt-4 pt-1 border-t border-gray-100 dark:border-white/5 divide-y divide-gray-100 dark:divide-white/5">
                      <DetailRow label="Placed in a site">{cameraStats.linked} of {cameraStats.total}</DetailRow>
                      <DetailRow label="Not placed in a site">
                        <span className={cameraStats.unlinked > 0 ? 'text-amber-700 dark:text-amber-400 font-semibold' : ''}>{cameraStats.unlinked}</span>
                      </DetailRow>
                      {cameraStats.locationsWithoutCameras !== null && (
                        <DetailRow label="Sites without a camera">
                          <span className={cameraStats.locationsWithoutCameras > 0 ? 'text-amber-700 dark:text-amber-400 font-semibold' : ''}>
                            {cameraStats.locationsWithoutCameras}
                          </span>
                        </DetailRow>
                      )}
                      {cameraStats.disabled > 0 && <DetailRow label="Disabled">{cameraStats.disabled}</DetailRow>}
                    </dl>
                  </>
                )}
              </Card>
            )}

            <Card icon={Building2} title="About Your Organization" bodyClassName="px-4 py-1">
              <dl className="divide-y divide-gray-100 dark:divide-white/5">
                <DetailRow label="Working hours">{workingHours}</DetailRow>
                <DetailRow label="Working days">{workingDays}</DetailRow>
                {organization.contact_email && (
                  <DetailRow label={<span className="inline-flex items-center gap-1"><Mail className="w-3 h-3" />Email</span>}>
                    <a href={`mailto:${organization.contact_email}`} className="hover:text-brand-600 break-all">{organization.contact_email}</a>
                  </DetailRow>
                )}
                {organization.contact_phone && (
                  <DetailRow label={<span className="inline-flex items-center gap-1"><Phone className="w-3 h-3" />Phone</span>}>
                    {organization.contact_phone}
                  </DetailRow>
                )}
                {organization.address && (
                  <DetailRow label={<span className="inline-flex items-center gap-1"><MapPin className="w-3 h-3" />Address</span>}>
                    {organization.address}
                  </DetailRow>
                )}
                {organization.website && (
                  <DetailRow label={<span className="inline-flex items-center gap-1"><Globe className="w-3 h-3" />Website</span>}>
                    <a href={organization.website} target="_blank" rel="noopener noreferrer" className="hover:text-brand-600 break-all">
                      {organization.website}
                    </a>
                  </DetailRow>
                )}
              </dl>

              {/* Technical and account details: useful for support, not for daily use */}
              <details className="group border-t border-gray-100 dark:border-white/5">
                <summary className="flex items-center justify-between gap-2 py-3 cursor-pointer list-none text-sm font-medium text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white">
                  <span className="flex items-center gap-2">
                    <Info className="w-4 h-4" />
                    More Details (for support)
                  </span>
                  <ChevronDown className="w-4 h-4 transition-transform group-open:rotate-180" />
                </summary>
                <dl className="divide-y divide-gray-100 dark:divide-white/5 pb-2">
                  <DetailRow label="Organization code" onCopy={() => copyToClipboard(organization.code, 'code')} copied={copiedField === 'code'}>
                    <span className="font-mono font-semibold">{organization.code || '—'}</span>
                  </DetailRow>
                  <DetailRow label="Type">
                    <span className="capitalize">{organization.organization_type ? organization.organization_type.replaceAll('_', ' ') : '—'}</span>
                  </DetailRow>
                  <DetailRow label="Plan"><span className="capitalize">{organization.subscription_tier || '—'}</span></DetailRow>
                  <DetailRow label="Time zone">{organization.timezone || '—'}</DetailRow>
                  <DetailRow label="Created">
                    <span>{formatDate(organization.created_at)}</span>
                    {organization.created_by_username && <span className="block text-xs text-gray-500 dark:text-gray-400">by {organization.created_by_username}</span>}
                  </DetailRow>
                  <DetailRow label="Last updated">
                    <span>{formatDate(organization.updated_at)}</span>
                    {organization.updated_by_username && <span className="block text-xs text-gray-500 dark:text-gray-400">by {organization.updated_by_username}</span>}
                  </DetailRow>
                  <DetailRow label="Using the system for">{getDaysActive()} days</DetailRow>
                  <DetailRow
                    label="Reference ID (for support)"
                    onCopy={() => copyToClipboard(organization.id || organization.uuid, 'uuid')}
                    copied={copiedField === 'uuid'}
                  >
                    <span className="font-mono text-xs text-gray-500 dark:text-gray-400" title={organization.id || organization.uuid}>
                      {String(organization.id || organization.uuid || '—').slice(0, 13)}…
                    </span>
                  </DetailRow>
                </dl>
                <div className="pt-1 pb-3">
                  <p className="text-xs font-semibold uppercase tracking-wider text-gray-500 dark:text-gray-400 mb-2">What&apos;s switched on for you</p>
                  <ul className="flex flex-wrap gap-1.5">
                    {featureList.map((feature) => (
                      <li
                        key={feature.key}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[0.7857rem] font-semibold border ${feature.enabled
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-400 dark:border-emerald-800'
                          : 'text-gray-400 border-dashed border-gray-300 dark:border-white/15'
                          }`}
                      >
                        {feature.enabled
                          ? <Check className="w-3 h-3" />
                          : <span className="w-1.5 h-1.5 rounded-full bg-gray-300 dark:bg-white/20" />}
                        <span className="truncate max-w-[8.5714rem]">{feature.label}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </details>
            </Card>
          </div>
        </div>
      </section>
    </div>
  );
};

export default OrganizationInfo;
