import React, { useState, useEffect, useMemo } from 'react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Cell, AreaChart, Area, Legend,
} from 'recharts';
import {
  Users, MapPin, CalendarDays, Copy, Check, Globe, Mail, Phone,
  Building2, TrendingUp, UserCheck, Activity, Clock,
  ArrowRight, CheckCircle2, Circle, ChevronDown, ShieldAlert,
  HelpCircle, Info, AlertTriangle, Wifi, WifiOff, User, Car, Video, BarChart3, Shield, Layers as LayersIcon,
  UserRoundCheck, ShieldCheck, LayoutDashboard,
} from 'lucide-react';
import {
  organizationsService, camerasService, locationsService, CAMERA_STATUS,
} from '../../../services/organizationsService';
import { useToast } from '../../../contexts/ToastContext';
import { getOrgModules, hasAlerts, hasEmployeeDirectory, usesCameras } from '../../../utils/modules';
import { CHART_COLORS, STATUS_SCALE, chartTooltipStyle } from '../../../utils/chartTheme';
import { Panel, ChartBox, SummaryStrip, axisProps, chartCursor } from '../../common/analytics/AnalyticsKit';

// Matches the page size the Cameras / Locations tabs request
const LIST_LIMIT = 100;

const DetailRow = ({ label, children, onCopy, copied }) => (
  <div className="flex items-start justify-between gap-4 py-2.5">
    <dt className="text-xs text-ink-500 shrink-0 pt-0.5">{label}</dt>
    <dd className="flex items-center gap-1.5 min-w-0 text-sm text-ink-900 text-right">
      <span className="min-w-0 break-words">{children}</span>
      {onCopy && (
        <button
          type="button"
          onClick={onCopy}
          className="shrink-0 w-6 h-6 inline-flex items-center justify-center rounded-md text-ink-400 hover:text-ink-600 hover:bg-ink-100 transition-colors"
          aria-label={`Copy ${label}`}
          title="Copy"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-green-600" /> : <Copy className="w-3.5 h-3.5" />}
        </button>
      )}
    </dd>
  </div>
);

// One big, clickable number on the Home page
const GlanceTile = ({ icon: Icon, label, value, hint, tone = 'neutral', onClick }) => {
  const tones = {
    neutral: 'bg-white border-ink-200 hover:border-brand-300',
    good: 'bg-white border-ink-200 hover:border-brand-300',
    warn: 'bg-amber-50 border-amber-200 hover:border-amber-300',
    bad: 'bg-red-50 border-red-200 hover:border-red-300',
  };
  const valueTone = tone === 'bad' ? 'text-red-700' : tone === 'warn' ? 'text-amber-800' : 'text-ink-900';
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`text-left rounded-2xl border p-4 shadow-sm transition-all min-w-0 ${tones[tone]} ${onClick ? 'cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500' : ''}`}
    >
      <div className="flex items-center gap-2 text-ink-500">
        {Icon && <Icon className="w-4 h-4 shrink-0" />}
        <span className="text-sm font-medium truncate">{label}</span>
      </div>
      <p className={`mt-2 font-display text-4xl font-bold tabular leading-none ${valueTone}`}>{value}</p>
      {hint && <p className="mt-2 text-xs text-ink-500">{hint}</p>}
    </Tag>
  );
};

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
      }
    };
    fetchAllData();
  }, [orgId, showError]);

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
  }, [orgId]);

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

  // ── Today at a glance: a few big, plain numbers ────────────────────────
  const glance = [];
  if (hasAttendanceFeature) {
    glance.push({
      key: 'employees', icon: UserCheck, label: 'Employees at work today',
      value: dash(activeToday),
      hint: organization.employees_count ? `out of ${organization.employees_count} employees` : undefined,
      onClick: () => go('employees', 'list'),
    });
  }
  if (hasVisitorFeature) {
    glance.push({
      key: 'visitors', icon: UserRoundCheck, label: 'Visitors inside now',
      value: dash(activeVisitors),
      hint: totalVisitorsToday !== null ? `${totalVisitorsToday} visited today` : undefined,
      onClick: () => go('visitors', 'activeVisitors'),
    });
  }
  if (alertsOn) {
    glance.push({
      key: 'alerts', icon: ShieldAlert, label: 'Alerts to review',
      value: alertCount,
      hint: alertCount > 0 ? 'Tap to see who and where' : 'Nothing to review',
      tone: alertCount > 0 ? 'bad' : 'good',
      onClick: onOpenAlerts,
    });
  }
  if (camerasOn) {
    const problems = cameraStats ? cameraStats.offline + cameraStats.error : 0;
    glance.push({
      key: 'cameras', icon: Video, label: 'Cameras working',
      value: cameraStats ? `${cameraStats.online} of ${cameraStats.total}` : assetsLoading ? '…' : '—',
      hint: cameraStats
        ? (cameraStats.total === 0 ? 'No cameras added yet' : problems > 0 ? `${problems} not working` : 'All working')
        : undefined,
      tone: problems > 0 ? 'warn' : 'good',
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
      text: 'No employees added yet. Attendance tracking won&rsquo;t work until you add your team.',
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
    { icon: Users, label: 'Employees', value: organization.employees_count || 0, hint: 'in your directory' },
    { icon: LayersIcon, label: 'Departments', value: organization.departments_count || 0, hint: 'teams' },
    {
      icon: MapPin, label: 'Sites & areas', value: organization.locations_count || 0,
      hint: cameraStats?.locationsWithoutCameras ? `${cameraStats.locationsWithoutCameras} without a camera` : 'places you cover',
    },
    {
      icon: Video, label: 'Cameras', value: organization.cameras_count || 0,
      hint: cameraStats ? `${cameraStats.online} working` : assetsLoading ? 'Checking…' : 'Status unavailable',
    },
  ];

  const hasCharts = hasAttendanceFeature || hasVisitorFeature;

  return (
    <div className="space-y-6 animate-fade-in overflow-y-auto pr-1 pb-4">
      {/* 1. Today at a glance */}
      {glance.length > 0 && (
        <section aria-labelledby="home-glance">
          <div className="flex items-center justify-between mb-3">
            <h2 id="home-glance" className="font-display text-lg font-bold text-ink-900 flex items-center gap-2">
              <LayoutDashboard className="w-5 h-5 text-brand-600" />
              Today at a Glance
            </h2>
            <p className="text-sm text-ink-500">How things are going right now. Tap a number to see details.</p>
          </div>
          <div className={`grid grid-cols-1 sm:grid-cols-2 ${glance.length >= 4 ? 'xl:grid-cols-4' : glance.length === 3 ? 'xl:grid-cols-3' : ''} gap-3`}>
            {glance.map(({ key, ...tile }) => <GlanceTile key={key} {...tile} />)}
          </div>
        </section>
      )}

      {/* 2. What needs attention */}
      <section aria-labelledby="home-attention">
        <h2 id="home-attention" className="font-display text-lg font-bold text-ink-900 mb-3 flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-amber-600" />
          Needs Your Attention
        </h2>
        <div className="space-y-2">
          {attention.length === 0 ? (
            <div className="flex items-center gap-3 rounded-2xl border border-green-200 bg-green-50 px-4 py-3.5 text-green-800">
              <CheckCircle2 className="w-5 h-5 shrink-0" />
              <p className="text-sm font-medium">All good. Nothing needs your attention right now.</p>
            </div>
          ) : attention.map(({ key, icon: Icon, tone, text, action, onClick }) => (
            <div
              key={key}
              className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 ${tone === 'bad' ? 'border-red-200 bg-red-50 text-red-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}
            >
              <div className="flex items-start gap-3 min-w-0">
                <Icon className="w-5 h-5 shrink-0 mt-0.5" />
                <p className="text-sm font-medium">{text}</p>
              </div>
              <button type="button" onClick={onClick} className="ah-btn ah-btn-secondary ah-btn-sm shrink-0">
                {action} <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* 3. Getting started (new organizations) */}
      {showSetup && (
        <section aria-labelledby="home-setup" className="ah-card p-4">
          <div className="flex items-baseline justify-between gap-3 mb-3">
            <h2 id="home-setup" className="font-display text-lg font-bold text-ink-900 flex items-center gap-2">
              <HelpCircle className="w-5 h-5 text-brand-600" />
              Get Started
            </h2>
            <span className="text-xs font-semibold text-ink-500">{setupDone} of {setupSteps.length} done</span>
          </div>
          <p className="text-sm text-ink-500 mb-3">A few quick steps to get everything running. Do them in order.</p>
          <ol className="divide-y divide-ink-200">
            {setupSteps.map((step) => (
              <li key={step.key} className="flex items-center justify-between gap-3 py-3">
                <span className={`flex items-center gap-2.5 text-sm ${step.done ? 'text-ink-500 line-through' : 'text-ink-900 font-medium'}`}>
                  {step.done
                    ? <CheckCircle2 className="w-5 h-5 text-green-600 shrink-0" />
                    : <Circle className="w-5 h-5 text-ink-300 shrink-0" />}
                  {step.text}
                </span>
                {!step.done && (
                  <button type="button" onClick={() => go(step.tab)} className="ah-btn ah-btn-primary ah-btn-sm shrink-0">
                    {step.action}
                  </button>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* 4. Setup in numbers */}
      <section aria-labelledby="home-numbers">
        <h2 id="home-numbers" className="font-display text-lg font-bold text-ink-900 mb-3 flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-brand-600" />
          Your Organization in Numbers
        </h2>
        <SummaryStrip cells={summary} />
      </section>

      {/* 5. Trends and organization details */}
      <div>
        <h2 className="font-display text-lg font-bold text-ink-900 mb-3 flex items-center gap-2">
          <TrendingUp className="w-5 h-5 text-brand-600" />
          Trends
        </h2>
        <p className="text-sm text-ink-500 mb-4">How attendance and visits have changed over time.</p>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
        {/* Main column: activity charts */}
        <div className="xl:col-span-2 space-y-4">
          {hasAttendanceFeature && (
            <>
              <Panel icon={CalendarDays} title="Employees Who Came to Work" aside={attendanceRate !== null ? `Today: ${attendanceRate}%` : undefined}>
                <ChartBox loading={loading} hasData={attendanceTrendData.length > 0} emptyText="No attendance history yet">
                  <AreaChart data={attendanceTrendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <defs>
                      <linearGradient id="ov-attendance" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={CHART_COLORS.pink} stopOpacity={0.16} />
                        <stop offset="100%" stopColor={CHART_COLORS.pink} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                    <XAxis dataKey="name" {...axisProps} />
                    <YAxis {...axisProps} domain={[0, 100]} />
                    <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value}%`, 'Attendance']} />
                    <Area type="monotone" dataKey="value" stroke={CHART_COLORS.pink} strokeWidth={2.5} fill="url(#ov-attendance)" />
                  </AreaChart>
                </ChartBox>
              </Panel>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Panel icon={Clock} title="On Time, Late or Absent">
                  <ChartBox loading={loading} hasData={punctualityData.length > 0} emptyText="No arrival data yet" height="h-52">
                    <BarChart data={punctualityData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                      <XAxis dataKey="name" {...axisProps} />
                      <YAxis {...axisProps} />
                      <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
                      <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
                      <Bar dataKey="onTime" name="On Time" stackId="p" fill={STATUS_SCALE.good} />
                      <Bar dataKey="late" name="Late" stackId="p" fill={STATUS_SCALE.watch} />
                      <Bar dataKey="absent" name="Absent" stackId="p" fill={STATUS_SCALE.problem} radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ChartBox>
                </Panel>

                <Panel icon={LayersIcon} title="Attendance by Department">
                  <ChartBox loading={loading} hasData={departmentAttendanceData.length > 0} emptyText="No department data yet" height="h-52">
                    <BarChart data={departmentAttendanceData} layout="vertical" margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
                      <CartesianGrid horizontal={false} stroke={CHART_COLORS.grid} />
                      <XAxis type="number" domain={[0, 100]} {...axisProps} />
                      <YAxis dataKey="name" type="category" width={69} {...axisProps} />
                      <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [`${value}%`, 'Attendance']} />
                      <Bar dataKey="rate" radius={[0, 4, 4, 0]} barSize={10.5}>
                        {departmentAttendanceData.map((entry, index) => (
                          <Cell key={`dept-${index}`} fill={entry.rate >= 85 ? STATUS_SCALE.good : STATUS_SCALE.problem} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ChartBox>
                </Panel>
              </div>

              {employeeTrendData.length > 0 && (
                <Panel icon={Users} title="Number of Employees Over Time">
                  <ChartBox loading={loading} hasData height="h-44">
                    <AreaChart data={employeeTrendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                      <defs>
                        <linearGradient id="ov-headcount" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={CHART_COLORS.navy} stopOpacity={0.14} />
                          <stop offset="100%" stopColor={CHART_COLORS.navy} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                      <XAxis dataKey="name" {...axisProps} />
                      <YAxis {...axisProps} />
                      <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value} employees`, 'Headcount']} />
                      <Area type="monotone" dataKey="value" stroke={CHART_COLORS.navy} strokeWidth={2} fill="url(#ov-headcount)" />
                    </AreaChart>
                  </ChartBox>
                </Panel>
              )}
            </>
          )}

          {hasVisitorFeature && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Panel icon={UserRoundCheck} title="Visitors This Week">
                <ChartBox loading={loading} hasData={visitorWeeklyData.length > 0} emptyText="No visitor activity this week" height="h-52">
                  <BarChart data={visitorWeeklyData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                    <XAxis dataKey="name" {...axisProps} />
                    <YAxis {...axisProps} allowDecimals={false} />
                    <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [`${value} visitors`, 'Visitors']} />
                    <Bar dataKey="value" fill={CHART_COLORS.navy} radius={[4, 4, 0, 0]} barSize={13.5} />
                  </BarChart>
                </ChartBox>
              </Panel>

              <Panel icon={TrendingUp} title="Visitors Over Recent Months">
                <ChartBox loading={loading} hasData={visitorTrendData.length > 0} emptyText="No visitor history yet" height="h-52">
                  <AreaChart data={visitorTrendData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                    <defs>
                      <linearGradient id="ov-visitors" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={CHART_COLORS.pink} stopOpacity={0.16} />
                        <stop offset="100%" stopColor={CHART_COLORS.pink} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                    <XAxis dataKey="name" {...axisProps} />
                    <YAxis {...axisProps} allowDecimals={false} />
                    <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value} visitors`, 'Visitors']} />
                    <Area type="monotone" dataKey="value" stroke={CHART_COLORS.pink} strokeWidth={2.5} fill="url(#ov-visitors)" />
                  </AreaChart>
                </ChartBox>
              </Panel>
            </div>
          )}

          {!hasCharts && (
            <Panel icon={Activity} title="Activity">
              <div className="text-center py-8">
                <Activity className="w-12 h-12 text-ink-300 mx-auto mb-3" />
                <p className="text-sm text-ink-500">Charts appear here once Employee Attendance or Visitors are switched on for your organization.</p>
                <button
                  type="button"
                  onClick={() => go('employees', 'list')}
                  className="mt-3 ah-btn ah-btn-primary ah-btn-sm"
                >
                  Enable Employee Attendance
                </button>
              </div>
            </Panel>
          )}
        </div>

        {/* Side column: cameras, profile, features */}
        <div className="space-y-4">
          <Panel
            icon={Video}
            title="Camera Health"
            aside={cameraStats?.truncated ? `First ${LIST_LIMIT} cameras` : undefined}
          >
            {assetsLoading ? (
              <div className="space-y-3">
                <div className="ah-skeleton h-8 w-24" />
                <div className="ah-skeleton h-2 w-full rounded-full" />
                <div className="ah-skeleton h-20 w-full" />
              </div>
            ) : !cameraStats ? (
              <p className="text-sm text-ink-500">We could not check your cameras just now. Please refresh in a moment.</p>
            ) : cameraStats.total === 0 ? (
              <div className="text-center py-4">
                <Video className="w-12 h-12 text-ink-300 mx-auto mb-3" />
                <p className="text-sm text-ink-500">No cameras added yet.</p>
                <button type="button" onClick={() => go('cameras')} className="mt-3 ah-btn ah-btn-primary ah-btn-sm">
                  Add Your First Camera
                </button>
              </div>
            ) : (
              <>
                <div className="flex items-baseline gap-2">
                  <span className="font-display text-3xl font-bold text-ink-900 tabular leading-none">{cameraStats.online}</span>
                  <span className="text-sm text-ink-500">of {cameraStats.total} cameras working</span>
                </div>

                <div className="mt-3 flex h-2 rounded-full overflow-hidden bg-ink-100" role="img"
                  aria-label={`${cameraStats.online} online, ${cameraStats.offline} offline, ${cameraStats.error} with errors`}>
                  {[
                    [cameraStats.online, STATUS_SCALE.good],
                    [cameraStats.offline, STATUS_SCALE.watch],
                    [cameraStats.error, STATUS_SCALE.problem],
                  ].map(([value, color], i) => value > 0 && (
                    <span key={i} style={{ width: `${(value / cameraStats.total) * 100}%`, backgroundColor: color }} />
                  ))}
                </div>

                <ul className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                  {[
                    ['Working', cameraStats.online, STATUS_SCALE.good, Wifi],
                    ['Not connected', cameraStats.offline, STATUS_SCALE.watch, WifiOff],
                    ['Problem', cameraStats.error, STATUS_SCALE.problem, AlertTriangle],
                  ].map(([label, value, color, Icon]) => (
                    <li key={label} className="flex items-center gap-1.5 text-ink-500">
                      <Icon className="w-3 h-3" style={{ color }} />
                      {label} <span className="font-semibold text-ink-900 tabular">{value}</span>
                    </li>
                  ))}
                </ul>

                <dl className="mt-4 pt-1 border-t border-ink-200 divide-y divide-ink-200">
                  <DetailRow label="Placed in a site">{cameraStats.linked} of {cameraStats.total}</DetailRow>
                  <DetailRow label="Not placed in a site">
                    <span className={cameraStats.unlinked > 0 ? 'text-brand-600 font-semibold' : ''}>{cameraStats.unlinked}</span>
                  </DetailRow>
                  {cameraStats.locationsWithoutCameras !== null && (
                    <DetailRow label="Sites without a camera">
                      <span className={cameraStats.locationsWithoutCameras > 0 ? 'text-brand-600 font-semibold' : ''}>{cameraStats.locationsWithoutCameras}</span>
                    </DetailRow>
                  )}
                  {cameraStats.disabled > 0 && <DetailRow label="Disabled">{cameraStats.disabled}</DetailRow>}
                </dl>
              </>
            )}
          </Panel>

          <Panel icon={Building2} title="About Your Organization" bodyClassName="px-4 py-1">
            <dl className="divide-y divide-ink-200">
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
            <details className="group border-t border-ink-200">
              <summary className="flex items-center justify-between gap-2 py-3 cursor-pointer list-none text-sm font-medium text-ink-500 hover:text-ink-900">
                <span className="flex items-center gap-2">
                  <Info className="w-4 h-4" />
                  More Details (for support)
                </span>
                <ChevronDown className="w-4 h-4 transition-transform group-open:rotate-180" />
              </summary>
              <dl className="divide-y divide-ink-200 pb-2">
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
                  {organization.created_by_username && <span className="block text-xs text-ink-500">by {organization.created_by_username}</span>}
                </DetailRow>
                <DetailRow label="Last updated">
                  <span>{formatDate(organization.updated_at)}</span>
                  {organization.updated_by_username && <span className="block text-xs text-ink-500">by {organization.updated_by_username}</span>}
                </DetailRow>
                <DetailRow label="Using the system for">{getDaysActive()} days</DetailRow>
                <DetailRow
                  label="Reference ID (for support)"
                  onCopy={() => copyToClipboard(organization.id || organization.uuid, 'uuid')}
                  copied={copiedField === 'uuid'}
                >
                  <span className="font-mono text-xs text-ink-500" title={organization.id || organization.uuid}>
                    {String(organization.id || organization.uuid || '—').slice(0, 13)}…
                  </span>
                </DetailRow>
              </dl>
              <div className="pt-1 pb-3">
                <p className="text-xs font-medium text-ink-500 mb-2">What's switched on for you</p>
                <ul className="flex flex-wrap gap-2">
                  {featureList.map((feature) => (
                    <li
                      key={feature.key}
                      className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full text-xs font-medium ${feature.enabled
                        ? 'bg-white text-ink-900 ring-1 ring-ink-200'
                        : 'text-ink-400 border border-dashed border-ink-300'
                        }`}
                    >
                      {feature.enabled
                        ? <Check className="w-3 h-3 text-brand-600" />
                        : <span className="w-1.5 h-1.5 rounded-full bg-ink-300" />}
                      <span className="truncate max-w-[8.5714rem]">{feature.label}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          </Panel>
        </div>
      </div>
    </div>
  );
};

export default OrganizationInfo;