import React, { useState, useEffect, useCallback } from 'react';
import { statsAPI } from '../../../services/api';
import { useToast } from '../../../contexts/ToastContext';
import {
  BarChart, Bar, PieChart, Pie, AreaChart, Area,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend, Cell
} from 'recharts';
import {
  BarChart3, RefreshCw, Camera, Users, ScanFace, UserX, ClipboardCheck, AlertTriangle,
  TrendingUp, CalendarDays, Briefcase,
} from 'lucide-react';
import { CHART_COLORS, NAVY_SCALE, STATUS_SCALE, chartTooltipStyle } from '../../../utils/chartTheme';
import { Panel, ChartBox, SummaryStrip, SegmentBar, axisProps, chartCursor } from '../../common/analytics/AnalyticsKit';

const RANGES = ['week', 'month', 'year'];

const OrganizationStatistics = ({ organization, organizationId = null }) => {
  const { error: showError } = useToast();
  const [timeRange, setTimeRange] = useState('month');
  const [analyticsData, setAnalyticsData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchAnalytics = useCallback(async () => {
    if (!organizationId) return;
    try {
      setLoading(true);
      setError(null);
      const response = await statsAPI.organizationAnalytics(organizationId);
      setAnalyticsData(response.data);
    } catch (err) {
      console.error('Error fetching analytics:', err);
      const errorMsg = err.message || 'Failed to load analytics data';
      setError(errorMsg);
      showError(errorMsg);
      setAnalyticsData(null);
    } finally {
      setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    fetchAnalytics();
  }, [fetchAnalytics]);

  // Only what the API reports — no generated or proportional filler
  const trendData = analyticsData?.trends?.[timeRange] || [];
  const attendanceData = Array.isArray(analyticsData?.attendance) ? analyticsData.attendance : [];
  const employeeTypeData = analyticsData?.employees?.by_type
    ? Object.entries(analyticsData.employees.by_type).map(([type, count]) => ({
      name: type.replaceAll('_', '-').replace(/\b\w/g, (l) => l.toUpperCase()),
      value: count,
    }))
    : [];

  const totalCameras = analyticsData?.cameras?.total ?? organization?.cameras_count ?? 0;
  const onlineCameras = analyticsData?.cameras?.online;
  const quality = analyticsData?.face_embeddings?.avg_quality;
  const events = analyticsData?.presence_events || {};

  const summary = [
    {
      icon: Camera, label: 'Cameras', value: totalCameras,
      hint: onlineCameras != null ? `${onlineCameras} online` : undefined,
    },
    { icon: Users, label: 'Visitors', value: analyticsData?.visitors?.total ?? organization?.visitors_count ?? 0, hint: 'Registered' },
    {
      icon: ScanFace, label: 'Face embeddings', value: analyticsData?.face_embeddings?.total ?? 0,
      hint: quality ? `${(quality * 100).toFixed(1)}% avg. quality` : `${analyticsData?.face_embeddings?.primary || 0} primary`,
    },
    { icon: UserX, label: 'Unknown faces', value: events.unknown_faces || 0 },
    { icon: ClipboardCheck, label: 'Pending reviews', value: events.pending_reviews || 0 },
    { icon: AlertTriangle, label: 'Anomalies', value: events.anomalies || 0 },
  ];

  return (
    <div className="space-y-4 animate-fadeIn">
      {/* Header & controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <h2 className="ah-section-title text-base"><BarChart3 /> Analytics overview</h2>
          {error && <span className="ah-badge bg-red-50 text-red-700 ring-red-200 truncate">{error}</span>}
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={fetchAnalytics} disabled={loading} className="ah-btn ah-btn-ghost ah-btn-sm">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
          <div className="ah-segmented" role="tablist" aria-label="Time range">
            {RANGES.map((range) => (
              <button
                key={range}
                type="button"
                role="tab"
                aria-selected={timeRange === range}
                onClick={() => setTimeRange(range)}
                className={`ah-segment ${timeRange === range ? 'ah-segment-active' : 'ah-segment-idle'}`}
              >
                {range.charAt(0).toUpperCase() + range.slice(1)}
              </button>
            ))}
          </div>
        </div>
      </div>

      <SummaryStrip cells={summary} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <Panel icon={TrendingUp} title="Traffic trends">
          <ChartBox loading={loading} hasData={trendData.length > 0} emptyText={`No ${timeRange}ly trend data reported yet`}>
            <AreaChart data={trendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
              <defs>
                <linearGradient id="os-visitors" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={CHART_COLORS.pink} stopOpacity={0.16} />
                  <stop offset="100%" stopColor={CHART_COLORS.pink} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
              <XAxis dataKey="name" {...axisProps} />
              <YAxis {...axisProps} allowDecimals={false} />
              <Tooltip contentStyle={chartTooltipStyle} />
              <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
              <Area type="monotone" dataKey="visitors" name="Visitors" stroke={CHART_COLORS.pink} strokeWidth={2.5} fill="url(#os-visitors)" />
              <Area type="monotone" dataKey="employees" name="Employees" stroke={CHART_COLORS.navy} strokeWidth={2} fill="none" />
            </AreaChart>
          </ChartBox>
        </Panel>

        <Panel icon={CalendarDays} title="Weekly attendance">
          <ChartBox loading={loading} hasData={attendanceData.length > 0} emptyText="No attendance breakdown reported yet">
            <BarChart data={attendanceData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
              <XAxis dataKey="name" {...axisProps} />
              <YAxis {...axisProps} allowDecimals={false} />
              <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
              <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
              <Bar dataKey="onTime" name="On time" stackId="a" fill={STATUS_SCALE.good} />
              <Bar dataKey="late" name="Late" stackId="a" fill={STATUS_SCALE.watch} />
              <Bar dataKey="absent" name="Absent" stackId="a" fill={STATUS_SCALE.problem} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ChartBox>
        </Panel>

        <Panel icon={Briefcase} title="Workforce composition">
          <ChartBox loading={loading} hasData={employeeTypeData.length > 0} emptyText="Employment types haven't been reported" height="h-52">
            <PieChart>
              <Pie data={employeeTypeData} cx="50%" cy="50%" innerRadius={39} outerRadius={59} paddingAngle={2} dataKey="value" stroke="none">
                {employeeTypeData.map((entry, index) => (
                  <Cell key={`type-${index}`} fill={NAVY_SCALE[index % NAVY_SCALE.length]} />
                ))}
              </Pie>
              <Tooltip contentStyle={chartTooltipStyle} />
              <Legend verticalAlign="middle" align="right" layout="vertical" iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
            </PieChart>
          </ChartBox>
        </Panel>

        <Panel icon={Camera} title="Camera status">
          {loading ? (
            <div className="space-y-3"><div className="ah-skeleton h-2 w-full rounded-full" /><div className="ah-skeleton h-16 w-full" /></div>
          ) : totalCameras === 0 ? (
            <p className="text-sm text-fg-subtle">No cameras have been added yet.</p>
          ) : onlineCameras == null ? (
            <p className="text-sm text-fg-subtle">{totalCameras} cameras · live status not reported.</p>
          ) : (
            <SegmentBar
              label={`${onlineCameras} of ${totalCameras} cameras online`}
              total={totalCameras}
              segments={[
                { label: 'Online', value: onlineCameras, color: STATUS_SCALE.good },
                { label: 'Offline', value: Math.max(0, totalCameras - onlineCameras), color: STATUS_SCALE.problem },
              ]}
            />
          )}
        </Panel>
      </div>
    </div>
  );
};

export default OrganizationStatistics;
