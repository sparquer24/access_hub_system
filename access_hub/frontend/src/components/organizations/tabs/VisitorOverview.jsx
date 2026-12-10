import React, { useState, useEffect, useCallback } from 'react';
import { visitorService } from '../../../services/visitorService';
import { useToast } from '../../../contexts/ToastContext';
import { Users, BarChart3, Clock, LogIn, UserRound } from 'lucide-react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  BarChart,
  Bar
} from 'recharts';
import Loader from '../../common/Loader';
import { CHART_COLORS, chartTooltipStyle } from '../../../utils/chartTheme';
import { Panel, ChartBox, SummaryStrip, axisProps, chartCursor } from '../../common/analytics/AnalyticsKit';

const VisitorOverview = ({ organizationId, refreshTrigger }) => {
  const { error: showError } = useToast();
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [autoRefresh] = useState(true);
  const [monthlyTrend, setMonthlyTrend] = useState(null);
  const [weeklyTrend, setWeeklyTrend] = useState(null);
  const [hourlyData, setHourlyData] = useState(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [selectedPeriod, setSelectedPeriod] = useState('monthly');

  const fetchOverviewStats = useCallback(async () => {
    try {
      setLoading(true);
      console.log('📊 Fetching overview statistics for org:', organizationId);

      const response = await visitorService.getOverviewStats(organizationId);

      if (response.success) {
        const overviewData = response.data?.overview || response.data || null;
        setOverview(overviewData);
        console.log('✅ Overview stats received:', overviewData);
      } else {
        showError(response.message || 'Failed to fetch overview statistics');
      }
    } catch (error) {
      console.error('❌ Failed to fetch overview stats:', error);
      showError(
        error.response?.data?.message || 'Failed to load visitor overview'
      );
    } finally {
      setLoading(false);
    }
  }, [organizationId, showError]);

  const fetchAnalytics = useCallback(async (period = 'monthly') => {
    if (!organizationId) return;
    try {
      setAnalyticsLoading(true);
      // Fetch trend data for the active period and hourly data.
      const [trendRes, hourlyRes] = await Promise.all([
        visitorService.getAnalytics(organizationId, { period }),
        visitorService.getAnalytics(organizationId, { period: 'hourly' })
      ]);

      const safeData = (res) => res?.data || res?.data?.data || res || null;

      // Normalise common shapes. Many APIs return { success, data: { analytics: {...} } }
      const normalize = (res) => {
        if (!res) return null;
        if (res.analytics) return res.analytics;
        if (res.data && typeof res.data === 'object') return res.data;
        return res;
      };

      const trend = normalize(safeData(trendRes));
      const hourly = normalize(safeData(hourlyRes));

      // Attempt to pick likely fields: gender series or direct arrays
      // Preferred shape for charts: array of { label, male, female }
      const toSeries = (src) => {
        if (!src) return null;
        if (Array.isArray(src)) return src;
        // If object contains gender breakdown arrays
        if (src.monthly_gender) return src.monthly_gender;
        if (src.weekly_gender) return src.weekly_gender;
        if (src.hourly) return src.hourly;
        // If object contains keys we can map
        const keys = Object.keys(src);
        if (keys.length && Array.isArray(src[keys[0]])) {
          return src[keys[0]];
        }
        return null;
      };

      const trendSeries = toSeries(trend);
      if (period === 'monthly') {
        setMonthlyTrend(trendSeries);
      } else {
        setWeeklyTrend(trendSeries);
      }
      setHourlyData(toSeries(hourly));
    } catch (error) {
      console.error('Failed to fetch analytics:', error);
    } finally {
      setAnalyticsLoading(false);
    }
  }, [organizationId]);

  useEffect(() => {
    fetchOverviewStats();
    fetchAnalytics(selectedPeriod);

    // Auto-refresh every 30 seconds
    if (autoRefresh) {
      const interval = setInterval(() => {
        fetchOverviewStats();
        fetchAnalytics(selectedPeriod);
      }, 30000);
      return () => clearInterval(interval);
    }
  }, [organizationId, refreshTrigger, autoRefresh, selectedPeriod, fetchOverviewStats, fetchAnalytics]);

  if (loading && !overview) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader size="large" text="Loading overview..." />
      </div>
    );
  }

  if (!overview) {
    return (
      <div className="ah-card p-8 text-center">
        <p className="text-sm font-medium text-fg">Unable to load visitor statistics</p>
        <button
          onClick={fetchOverviewStats}
          className="ah-btn ah-btn-secondary ah-btn-sm mt-4"
        >
          Try Again
        </button>
      </div>
    );
  }

  const activeTrendData = selectedPeriod === 'monthly' ? monthlyTrend : weeklyTrend;
  const hasTrendData = Array.isArray(activeTrendData) && activeTrendData.length > 0;
  const hasHourlyData = Array.isArray(hourlyData) && hourlyData.length > 0;
  const hourlyHasCount = hasHourlyData && hourlyData.some((d) => d.count !== undefined);
  const visitorTypes = Object.entries(overview.visitor_types_breakdown || {});
  const visitorTypesTotal = visitorTypes.reduce((sum, [, count]) => sum + (count || 0), 0);

  return (
    <div className="space-y-4 overflow-y-auto pr-1">
      <SummaryStrip
        cells={[
          { icon: Users, label: 'On-site now', value: overview.active_visitors ?? 0, hint: 'Checked in, not yet out' },
          { icon: LogIn, label: 'Entries today', value: overview.total_entries_today ?? 0 },
          { icon: UserRound, label: 'Total visitors', value: overview.total_visitors ?? 0, hint: 'All time' },
        ]}
      />

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
        <Panel
          icon={BarChart3}
          title={selectedPeriod === 'monthly' ? 'Monthly trend' : 'Weekly trend'}
          className="xl:col-span-2"
          aside={(
            <div className="ah-segmented" role="tablist" aria-label="Trend period">
              {['monthly', 'weekly'].map((period) => (
                <button
                  key={period}
                  type="button"
                  role="tab"
                  aria-selected={selectedPeriod === period}
                  onClick={() => setSelectedPeriod(period)}
                  className={`ah-segment h-7 ${selectedPeriod === period ? 'ah-segment-active' : 'ah-segment-idle'}`}
                >
                  {period === 'monthly' ? 'Monthly' : 'Weekly'}
                </button>
              ))}
            </div>
          )}
        >
          <ChartBox loading={analyticsLoading && !hasTrendData} hasData={hasTrendData} emptyText="No visitor trend data yet" height="h-64">
            <LineChart data={activeTrendData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
              <XAxis dataKey="label" {...axisProps} />
              <YAxis {...axisProps} allowDecimals={false} />
              <Tooltip contentStyle={chartTooltipStyle} cursor={{ stroke: CHART_COLORS.grid, strokeWidth: 1.5 }} />
              <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
              <Line type="monotone" dataKey="male" name="Male" stroke={CHART_COLORS.navy} strokeWidth={2.5}
                dot={{ r: 3, strokeWidth: 2, fill: '#fff' }} activeDot={{ r: 5 }} />
              <Line type="monotone" dataKey="female" name="Female" stroke={CHART_COLORS.pink} strokeWidth={2.5}
                dot={{ r: 3, strokeWidth: 2, fill: '#fff' }} activeDot={{ r: 5 }} />
            </LineChart>
          </ChartBox>
        </Panel>

        <Panel icon={Users} title="Visitor types">
          {visitorTypes.length === 0 ? (
            <p className="text-sm text-fg-subtle">No visitor types recorded yet.</p>
          ) : (
            <ul className="space-y-3">
              {[...visitorTypes]
                .sort(([, a], [, b]) => b - a)
                .map(([type, count]) => (
                  <li key={type}>
                    <div className="flex items-center justify-between text-sm mb-1">
                      <span className="text-fg-muted capitalize">{type.replaceAll('_', ' ')}</span>
                      <span className="font-semibold text-fg tabular">{count}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-ink-100 overflow-hidden">
                      <div className="h-full rounded-full bg-ink-900" style={{ width: `${visitorTypesTotal ? (count / visitorTypesTotal) * 100 : 0}%` }} />
                    </div>
                  </li>
                ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel icon={Clock} title="Visitors by hour">
        <ChartBox loading={analyticsLoading && !hasHourlyData} hasData={hasHourlyData} emptyText="No hourly visitor data yet">
          <BarChart data={hourlyData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
            <XAxis dataKey="label" {...axisProps} />
            <YAxis {...axisProps} allowDecimals={false} />
            <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
            <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
            {hourlyHasCount && <Bar dataKey="count" name="Visitors" fill={CHART_COLORS.navy} radius={[4, 4, 0, 0]} />}
            {!hourlyHasCount && <Bar dataKey="male" name="Male" stackId="h" fill={CHART_COLORS.navy} />}
            {!hourlyHasCount && <Bar dataKey="female" name="Female" stackId="h" fill={CHART_COLORS.pink} radius={[4, 4, 0, 0]} />}
          </BarChart>
        </ChartBox>
      </Panel>

      <p className="text-right text-xs text-fg-subtle">
        Updated {new Date().toLocaleTimeString()} · refreshes every 30s
      </p>
    </div>
  );
};

export default VisitorOverview;
