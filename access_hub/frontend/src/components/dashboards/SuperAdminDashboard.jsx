import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { useTheme } from '../../contexts/ThemeContext';
import { statsAPI } from '../../services/api';
import Loader from '../common/Loader';
import { useToast } from '../../contexts/ToastContext';
import '../../styles/Dashboard.css';
import { getThemeClasses } from '../../utils/roleBasedTheme';

import {
  BarChart, Bar, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer
} from 'recharts';
import {
  AlertCircle,
  CheckSquare,
  Users2,
  TrendingUp,
  Smartphone,
  Lock,
  AlertTriangle,
  CheckCircle,
  Activity,
  BarChart3,
  Building2,
  ScanFace,
  UserCheck,
  Video
} from 'lucide-react';

import DashboardHeader from '../common/dashboard/DashboardHeader';
import StatCard from '../common/dashboard/StatCard';
import { CHART_COLORS, chartTooltipStyle } from '../../utils/chartTheme';

const SuperAdminDashboard = () => {
  const { user, logout } = useAuth();
  const { isDarkMode } = useTheme();
  const navigate = useNavigate();
  const { success, error: showError } = useToast();
  
  // Role-based theming
  const themeClasses = getThemeClasses(user, isDarkMode);

  // State for dashboard data
  const [loading, setLoading] = useState(true);
  const [statsData, setStatsData] = useState(null);
  const [error, setError] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [analyticsMetrics, setAnalyticsMetrics] = useState(null);

  // Calculate organization health score
  const calculateOrganizationHealth = (data) => {
    let healthScore = 100;
    
    if (data.organizations?.total > 0) {
      const activeRate = data.organizations.active / data.organizations.total;
      if (activeRate < 0.8) healthScore -= 10;
    }
    
    if (data.cameras?.total > 0) {
      const onlineRate = data.cameras.online / data.cameras.total;
      if (onlineRate < 0.9) healthScore -= 15;
    }
    
    if (data.presence_events?.anomalies > 0) {
      healthScore -= Math.min(10, Math.floor(data.presence_events.anomalies / 10));
    }
    
    return Math.max(0, Math.min(100, healthScore));
  };

  // Calculate derived metrics
  useEffect(() => {
    if (!statsData) return;

    const metrics = {
      organizationHealth: calculateOrganizationHealth(statsData),
      cameraUtilization: statsData.cameras?.total > 0 
        ? Math.round((statsData.cameras.online / statsData.cameras.total) * 100)
        : 0,
      employeeEngagement: statsData.employees?.total > 0
        ? Math.round((statsData.employees.active / statsData.employees.total) * 100)
        : 0,
      faceQuality: statsData.face_embeddings?.avg_quality 
        ? Math.round(statsData.face_embeddings.avg_quality * 100)
        : 0,
      anomalyRate: statsData.presence_events?.total > 0
        ? Math.round((statsData.presence_events.anomalies / statsData.presence_events.total) * 100)
        : 0,
      unknownFaceRate: statsData.presence_events?.total > 0
        ? Math.round((statsData.presence_events.unknown_faces / statsData.presence_events.total) * 100)
        : 0,
    };

    setAnalyticsMetrics(metrics);
  }, [statsData]);

  // Generate trend data for charts
  const getTrendData = () => {
    if (!statsData) return [];
    
    return [
      {
        name: 'Org',
        value: statsData.organizations?.total || 0,
        active: statsData.organizations?.active || 0,
      },
      {
        name: 'Emp',
        value: statsData.employees?.total || 0,
        active: statsData.employees?.active || 0,
      },
      {
        name: 'Cam',
        value: statsData.cameras?.total || 0,
        active: statsData.cameras?.online || 0,
      },
      {
        name: 'Face',
        value: statsData.face_embeddings?.total || 0,
        primary: statsData.face_embeddings?.primary || 0,
      },
      {
        name: 'Events',
        value: statsData.presence_events?.total || 0,
        normal: (statsData.presence_events?.total || 0) - (statsData.presence_events?.anomalies || 0),
      }
    ];
  };

  // Get system health distribution
  const getHealthMetrics = () => {
    if (!statsData) return [];
    
    const healthyCount = Math.max(0, 
      (statsData.cameras?.online || 0) + 
      (statsData.employees?.active || 0) + 
      (statsData.organizations?.active || 0)
    );
    
    return [
      {
        name: 'Healthy',
        value: healthyCount,
        color: '#22c55e',
      },
      {
        name: 'Warning',
        value: statsData.cameras?.total - statsData.cameras?.online || 0,
        color: '#f59e0b',
      },
      {
        name: 'Critical',
        value: statsData.presence_events?.anomalies || 0,
        color: '#ef4444',
      }
    ];
  };

  const getStatusColor = (value, threshold = 70) => {
    if (value >= threshold) return 'text-green-600';
    if (value >= 50) return 'text-amber-600';
    return 'text-red-600';
  };

  // Fetch dashboard statistics
  const fetchDashboardStats = useCallback(async (showRefreshMessage = false) => {
    try {
      if (showRefreshMessage) {
        setRefreshing(true);
      }

      const response = await statsAPI.overview();
      setStatsData(response.data);
      setError(null);

      if (showRefreshMessage) {
        success('Dashboard data refreshed successfully');
      }
    } catch (err) {
      console.error('Error fetching dashboard stats:', err);
      setError(err.response?.data?.message || 'Failed to fetch dashboard statistics');
      showError('Failed to load dashboard data. Please try again.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [success, showError]);

  // Load data on component mount
  useEffect(() => {
    fetchDashboardStats();

    // Optional: Set up auto-refresh every 30 seconds
    const refreshInterval = setInterval(() => {
      fetchDashboardStats(false);
    }, 30000);

    return () => clearInterval(refreshInterval);
  }, [fetchDashboardStats]);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  // Render loading state
  if (loading) {
    return (
      <div className="min-h-screen bg-canvas flex items-center justify-center">
        <Loader size="large" text="Initializing Super Admin Panel..." />
      </div>
    );
  }

  // Render error state
  if (error && !statsData) {
    return (
      <div className="min-h-screen bg-canvas flex items-center justify-center p-4">
        <div className="max-w-md w-full ah-panel p-8 text-center">
          <div className="mx-auto mb-5 w-12 h-12 rounded-2xl bg-red-50 text-red-600 ring-1 ring-inset ring-red-100 flex items-center justify-center">
            <AlertCircle size={18} />
          </div>
          <h2 className="font-display text-xl font-bold text-fg mb-2">Couldn't load the dashboard</h2>
          <p className="text-sm text-fg-muted mb-6">{error}</p>
          <button
            onClick={() => fetchDashboardStats()}
            className="ah-btn ah-btn-primary ah-btn-md w-full"
          >
            <TrendingUp size={13.5} />
            Retry
          </button>
        </div>
      </div>
    );
  }


  // Tolerate an empty stats payload instead of crashing the page
  const stats = statsData || {};

  const healthTiles = analyticsMetrics ? [
    { label: 'Platform health', value: analyticsMetrics.organizationHealth, threshold: 70, note: 'Overall system status' },
    { label: 'Camera utilization', value: analyticsMetrics.cameraUtilization, threshold: 80, note: `${stats.cameras?.online || 0}/${stats.cameras?.total || 0} online` },
    { label: 'Engagement', value: analyticsMetrics.employeeEngagement, threshold: 85, note: `${stats.employees?.active || 0} active employees` },
    { label: 'Face quality', value: analyticsMetrics.faceQuality, threshold: 75, note: 'Recognition accuracy' },
  ] : [];

  const anomalyTone = !analyticsMetrics ? 'text-fg'
    : analyticsMetrics.anomalyRate < 5 ? 'text-green-600'
      : analyticsMetrics.anomalyRate < 15 ? 'text-amber-600' : 'text-red-600';

  const recognitionMetrics = [
    { label: 'Face embeddings', value: stats.face_embeddings?.total || 0, note: `${stats.face_embeddings?.primary || 0} primary` },
    { label: 'Presence events', value: stats.presence_events?.total || 0, note: `${stats.presence_events?.pending_reviews || 0} pending review` },
    { label: 'Unknown faces', value: stats.presence_events?.unknown_faces || 0, note: `${analyticsMetrics?.unknownFaceRate}% of events` },
    { label: 'Critical anomalies', value: stats.presence_events?.anomalies || 0, note: `${analyticsMetrics?.anomalyRate}% rate` },
  ];

  const modules = [
    { icon: CheckSquare, title: 'Attendance management', description: 'Track employee attendance across all organizations.', stat: `${stats.employees?.active || 0} active employees`, live: true },
    { icon: Users2, title: 'Visitor management', description: 'Visitor entries and logs across all organizations.', stat: `${stats.visitors?.total || 0} registered visitors`, live: true },
    { icon: Smartphone, title: 'License plate recognition', description: 'Vehicle tracking and security alerts.' },
    { icon: CheckSquare, title: 'Leave management', description: 'Centralized leave request processing.' },
    { icon: TrendingUp, title: 'Advanced analytics', description: 'Detailed insights and reporting.' },
  ];

  return (
    <div className={`${themeClasses.page} min-h-full h-screen overflow-y-auto`}>
      <DashboardHeader
        title="Super Admin Dashboard"
        subtitle="Platform overview and management"
        onRefresh={() => fetchDashboardStats(true)}
        refreshing={refreshing}
        user={user}
        onLogout={handleLogout}
      />

      <div className="w-full px-4 sm:px-6 lg:px-8 py-6 space-y-8 pb-16">
        {/* Platform totals */}
        <section aria-label="Platform totals" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <StatCard
            title="Organizations"
            value={stats.organizations?.total || 0}
            icon={Building2}
            subtitle={`${stats.organizations?.active || 0} active`}
            onClick={() => navigate('/super-admin/organizations')}
          />
          <StatCard
            title="Employees"
            value={stats.employees?.total || 0}
            icon={Users2}
            color="iris"
            subtitle={`${stats.employees?.active || 0} active`}
            onClick={() => navigate('/super-admin/employees')}
          />
          <StatCard
            title="Cameras"
            value={stats.cameras?.total || 0}
            icon={Video}
            subtitle={`${stats.cameras?.online || 0} online`}
            onClick={() => navigate('/super-admin/cameras')}
          />
          <StatCard
            title="Visitors"
            value={stats.visitors?.total || 0}
            icon={UserCheck}
            color="iris"
            subtitle="Registered"
            onClick={() => navigate('/super-admin/visitors')}
          />
        </section>

        {/* Health */}
        {analyticsMetrics && (
          <section aria-labelledby="health-heading">
            <h2 id="health-heading" className="ah-section-title mb-3"><Activity /> Platform health</h2>
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
              {healthTiles.map((tile) => (
                <div key={tile.label} className="ah-card p-5">
                  <div className="flex items-center justify-between mb-3">
                    <span className="ah-kpi-label">{tile.label}</span>
                    {tile.value >= tile.threshold
                      ? <CheckCircle size={12} className="text-green-600" />
                      : <AlertTriangle size={12} className="text-amber-600" />}
                  </div>
                  <p className={`font-display text-[2rem] leading-none font-bold tabular ${getStatusColor(tile.value, tile.threshold)}`}>
                    {tile.value}%
                  </p>
                  <p className="text-xs text-fg-subtle mt-2">{tile.note}</p>
                </div>
              ))}
              <div className="ah-card p-5">
                <div className="flex items-center justify-between mb-3">
                  <span className="ah-kpi-label">Anomaly rate</span>
                  {analyticsMetrics.anomalyRate < 5
                    ? <CheckCircle size={12} className="text-green-600" />
                    : <AlertTriangle size={12} className={analyticsMetrics.anomalyRate < 15 ? 'text-amber-600' : 'text-red-600'} />}
                </div>
                <p className={`font-display text-[2rem] leading-none font-bold tabular ${anomalyTone}`}>
                  {analyticsMetrics.anomalyRate}%
                </p>
                <p className="text-xs text-fg-subtle mt-2">{stats.presence_events?.anomalies || 0} detected</p>
              </div>
            </div>
          </section>
        )}

        {/* Charts */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="ah-card overflow-hidden">
            <div className="ah-card-header">
              <h3 className="ah-section-title"><BarChart3 /> Resource distribution</h3>
            </div>
            <div className="p-5 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={getTrendData()} margin={{ top: 10, right: 10, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={CHART_COLORS.grid} />
                  <XAxis dataKey="name" stroke={CHART_COLORS.muted} tickLine={false} axisLine={false} />
                  <YAxis stroke={CHART_COLORS.muted} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: 'rgba(219, 39, 119, 0.06)' }} contentStyle={chartTooltipStyle} />
                  <Legend iconType="circle" iconSize={10.5} wrapperStyle={{ fontSize: 9 }} />
                  <Bar dataKey="value" fill={CHART_COLORS.navy} name="Total" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="active" fill={CHART_COLORS.pink} name="Active" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="ah-card overflow-hidden">
            <div className="ah-card-header">
              <h3 className="ah-section-title"><Activity /> System health status</h3>
            </div>
            <div className="p-5 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={getHealthMetrics()}
                    cx="50%"
                    cy="50%"
                    innerRadius={44}
                    outerRadius={65}
                    paddingAngle={2}
                    dataKey="value"
                    stroke="none"
                  >
                    {getHealthMetrics().map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={chartTooltipStyle} />
                  <Legend verticalAlign="bottom" height={27} iconType="circle" iconSize={10.5} wrapperStyle={{ fontSize: 9 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>
        </section>

        {/* Recognition metrics */}
        <section className="ah-card overflow-hidden">
          <div className="ah-card-header">
            <h3 className="ah-section-title"><ScanFace /> Recognition & presence</h3>
          </div>
          <dl className="grid grid-cols-2 lg:grid-cols-4 divide-x divide-y lg:divide-y-0 divide-ink-100">
            {recognitionMetrics.map((item) => (
              <div key={item.label} className="p-5">
                <dt className="ah-kpi-label">{item.label}</dt>
                <dd className="font-display text-2xl font-bold text-fg tabular mt-1">{item.value}</dd>
                <dd className="text-xs text-fg-subtle mt-1">{item.note}</dd>
              </div>
            ))}
          </dl>
        </section>

        {/* Modules */}
        <section aria-labelledby="modules-heading">
          <h2 id="modules-heading" className="ah-section-title mb-3"><CheckSquare /> Modules</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
            {modules.map(({ icon: Icon, title, description, stat, live }) => (
              <div
                key={title}
                className={`rounded-2xl p-5 ${live ? 'ah-card' : 'border border-dashed border-line-strong bg-transparent'}`}
              >
                <div className="flex items-center justify-between mb-4">
                  <span className={`w-10 h-10 rounded-xl flex items-center justify-center ${live ? 'bg-brand-50 text-brand-600' : 'bg-ink-100 text-ink-500'}`}>
                    <Icon size={15} strokeWidth={1.75} />
                  </span>
                  <span className={`ah-badge ${live ? 'bg-green-50 text-green-700 ring-green-200' : 'bg-ink-50 text-fg-subtle ring-line'}`}>
                    {live ? 'Live' : (<><Lock size={8.25} /> Coming soon</>)}
                  </span>
                </div>
                <h3 className={`text-[1.0714rem] font-semibold ${live ? 'text-fg' : 'text-fg-muted'}`}>{title}</h3>
                <p className="text-sm text-fg-subtle mt-1 leading-relaxed">{description}</p>
                {stat && <p className="text-xs font-medium text-fg-muted mt-4 pt-4 border-t border-line">{stat}</p>}
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
};

export default SuperAdminDashboard;
