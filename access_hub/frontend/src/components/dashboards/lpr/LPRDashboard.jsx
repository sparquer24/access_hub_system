import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Car, LogIn, ShieldAlert, Crown, Timer, Video, Search, ShieldCheck, PencilLine, LogOut as LuLogOut,
} from 'lucide-react';
import DashboardHeader from '../../common/dashboard/DashboardHeader';
import StatCard from '../../common/dashboard/StatCard';
import { Button, EmptyState } from '../../ui';
import { useToast } from '../../../contexts/ToastContext';
import { lprService } from '../../../services/lprService';
import {
  useLprContext, StatusBadge, Plate, NoOrganization, formatTime, fromNow, formatDuration, minutesOnSite,
} from './lprShared';

const REFRESH_MS = 30000;

const LPRDashboard = () => {
  const navigate = useNavigate();
  const { user, orgId, entryPath } = useLprContext();
  const { success, error: showError } = useToast();

  const [stats, setStats] = useState(null);
  const [onSite, setOnSite] = useState([]);
  const [recent, setRecent] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [exitingId, setExitingId] = useState(null);

  const load = useCallback(async (quiet = false) => {
    if (!orgId) return;
    if (!quiet) setRefreshing(true);
    try {
      const [s, site, rec] = await Promise.all([
        lprService.getStats(orgId),
        lprService.getLogs(orgId, { on_site: true, per_page: 8 }),
        lprService.getLogs(orgId, { per_page: 8 }),
      ]);
      setStats(s.data?.data || null);
      setOnSite(site.data?.data || []);
      setRecent(rec.data?.data || []);
    } catch (err) {
      if (!quiet) showError(err.response?.data?.message || 'Could not load vehicle activity');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [orgId, showError]);

  useEffect(() => {
    load();
    const t = setInterval(() => load(true), REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  const markExit = async (log) => {
    setExitingId(log.id);
    try {
      await lprService.processExit(orgId, log.id);
      success(`${log.vehicle_number} marked as left`);
      load(true);
    } catch (err) {
      showError(err.response?.data?.message || 'Could not record exit');
    } finally {
      setExitingId(null);
    }
  };

  const gateEntry = () => entryPath && navigate(entryPath);

  return (
    <div className="min-h-full bg-canvas">
      <DashboardHeader
        title="Vehicle access"
        subtitle="Number plate register, vehicles on site and gate alerts"
        user={user}
        onRefresh={orgId ? () => load() : undefined}
        refreshing={refreshing}
      />

      <div className="w-full px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {!orgId ? <NoOrganization /> : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {entryPath && (
                <Button icon={PencilLine} iconPosition="left" onClick={gateEntry}>Record vehicle entry</Button>
              )}
              <Button variant="secondary" icon={Search} iconPosition="left" onClick={() => navigate('/org-admin/lpr/search')}>
                Search plates
              </Button>
              <Button variant="secondary" icon={ShieldCheck} iconPosition="left" onClick={() => navigate('/org-admin/lpr/alerts')}>
                Alerts &amp; lists
              </Button>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
              <StatCard title="Entries today" value={stats?.entries_today ?? 0} icon={LogIn} loading={loading} />
              <StatCard title="On site now" value={stats?.vehicles_on_site ?? 0} icon={Car} color="iris" loading={loading} />
              <StatCard
                title="Blocked-list hits today"
                value={stats?.security_alerts ?? 0}
                icon={ShieldAlert}
                color={stats?.security_alerts ? 'red' : 'green'}
                loading={loading}
                onClick={() => navigate('/org-admin/lpr/alerts')}
              />
              <StatCard title="VIP movements today" value={stats?.vip_movements ?? 0} icon={Crown} color="iris" loading={loading} />
              <StatCard
                title="Overstaying"
                value={stats?.overstaying ?? 0}
                subtitle="On site 8h+"
                icon={Timer}
                color={stats?.overstaying ? 'orange' : 'green'}
                loading={loading}
              />
              <StatCard title="Active cameras" value={stats?.active_cameras ?? 0} icon={Video} loading={loading} />
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
              {/* On site now */}
              <section className="ah-card overflow-hidden">
                <div className="ah-card-header">
                  <h2 className="ah-section-title"><Car /> On site now</h2>
                  <span className="text-xs text-fg-subtle">Updates every 30s</span>
                </div>
                {onSite.length === 0 ? (
                  <EmptyState icon={Car} title="No vehicles on site" description="Vehicles appear here from entry until their exit is recorded." />
                ) : (
                  <ul className="divide-y divide-line">
                    {onSite.map((log) => {
                      const mins = minutesOnSite(log.timestamp);
                      return (
                        <li key={log.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                          <Plate value={log.vehicle_number} />
                          <div className="min-w-0 flex-1">
                            <p className="text-sm text-fg truncate">{log.driver_name || 'Driver not recorded'} · {log.gate_name || 'Gate'}</p>
                            <p className="text-xs text-fg-subtle">In since {formatTime(log.timestamp)} · {formatDuration(mins)}</p>
                          </div>
                          <StatusBadge log={{ ...log, is_overstay: mins > 480 }} />
                          <Button
                            size="sm"
                            variant="secondary"
                            icon={LuLogOut}
                            iconPosition="left"
                            loading={exitingId === log.id}
                            onClick={() => markExit(log)}
                          >
                            Mark exit
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>

              {/* Recent activity */}
              <section className="ah-card overflow-hidden">
                <div className="ah-card-header">
                  <h2 className="ah-section-title"><LogIn /> Recent activity</h2>
                  <button type="button" onClick={() => navigate('/org-admin/lpr/search')} className="text-sm font-semibold text-brand-600 hover:text-brand-700">
                    Full register
                  </button>
                </div>
                {recent.length === 0 ? (
                  <EmptyState
                    icon={LogIn}
                    title="No vehicle entries yet"
                    description="Record vehicles at the gate to build your register."
                    action={entryPath && <Button size="sm" onClick={gateEntry}>Record vehicle entry</Button>}
                  />
                ) : (
                  <ul className="divide-y divide-line">
                    {recent.map((log) => (
                      <li key={log.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                        <Plate value={log.vehicle_number} />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm text-fg truncate">{log.gate_name || 'Gate'}</p>
                          <p className="text-xs text-fg-subtle">
                            {fromNow(log.timestamp)}
                            {log.exit_time ? ` · left after ${formatDuration(log.duration_minutes)}` : ''}
                          </p>
                        </div>
                        <StatusBadge log={log} />
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export default LPRDashboard;
