import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Users,
  UserCheck,
  Car,
  Search,
  RefreshCw,
  Printer,
  AlertTriangle,
  ShieldCheck,
  MapPin,
} from 'lucide-react';
import moment from 'moment';
import { onsiteService } from '../../../services/onsiteService';
import { useToast } from '../../../contexts/ToastContext';
import { socketService } from '../../../services/socketService';

export const OnSiteRoster = ({ organizationId, onOpenEntryLog }) => {
  const { error: showError, success } = useToast();
  const [data, setData] = useState({
    summary: {
      total_people: 0,
      employees_count: 0,
      employees_checked_in_count: 0,
      employees_seen_only_count: 0,
      visitors_count: 0,
      vehicles_count: 0,
      unknown_sightings_today: 0,
      department_breakdown: {},
      floor_breakdown: {},
    },
    employees: [],
    visitors: [],
    vehicles: [],
  });
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState('all'); // 'all' | 'employees' | 'visitors' | 'vehicles'
  const [searchTerm, setSearchTerm] = useState('');
  const [lastRefreshed, setLastRefreshed] = useState(new Date());

  const fetchRoster = useCallback(async (silent = false) => {
    if (!organizationId) return;
    try {
      if (!silent) setLoading(true);
      const res = await onsiteService.getOnsiteRoster(organizationId);
      if (res?.data) {
        setData(res.data);
        setLastRefreshed(new Date());
      }
    } catch (err) {
      console.error('Failed to fetch on-site roster:', err);
      if (!silent) showError('Failed to load on-site roster');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    fetchRoster();
    const interval = setInterval(() => fetchRoster(true), 30000); // 30s auto-refresh
    return () => clearInterval(interval);
  }, [fetchRoster]);

  // Realtime: entries, exits and check-ins anywhere refresh the roster (at most every 3 s)
  useEffect(() => {
    if (!organizationId) return undefined;
    socketService.ensureOrganization(organizationId);
    let timer = null;
    const handleUpdate = (payload) => {
      if (payload?.organization_id && String(payload.organization_id) !== String(organizationId)) return;
      if (payload?.direction === 'SEEN' && payload?.person_type !== 'employee') return;
      if (timer) return;
      timer = setTimeout(() => { timer = null; fetchRoster(true); }, 3000);
    };

    socketService.on('floor_log', handleUpdate);
    socketService.on('visitor_checkin', handleUpdate);
    socketService.on('visitor_checkout', handleUpdate);
    socketService.on('lpr_alert', handleUpdate);

    return () => {
      socketService.off('floor_log', handleUpdate);
      socketService.off('visitor_checkin', handleUpdate);
      socketService.off('visitor_checkout', handleUpdate);
      socketService.off('lpr_alert', handleUpdate);
      if (timer) clearTimeout(timer);
    };
  }, [organizationId, fetchRoster]);

  // Sections follow the organization's modules (sent by the API)
  const sections = data.sections || { employees: true, visitors: true, vehicles: true };

  // Combined and filtered roster
  const filteredRoster = useMemo(() => {
    const term = searchTerm.toLowerCase().trim();

    const emps = (data.employees || []).map((e) => ({
      ...e,
      category: 'Employee',
      searchKey: `${e.name} ${e.employee_code || ''} ${e.department || ''} ${e.designation || ''}`.toLowerCase(),
    }));

    const vis = (data.visitors || []).map((v) => ({
      ...v,
      category: 'Visitor',
      searchKey: `${v.name} ${v.phone || ''} ${v.pass_code || ''} ${v.host_name || ''} ${v.purpose_of_visit || ''}`.toLowerCase(),
    }));

    const veh = (data.vehicles || []).map((v) => ({
      ...v,
      category: 'Vehicle',
      searchKey: `${v.vehicle_number} ${v.driver_name || ''} ${v.category || ''} ${v.gate_name || ''}`.toLowerCase(),
    }));

    let result = [];
    if (activeTab === 'all') {
      result = [...emps, ...vis];
    } else if (activeTab === 'employees') {
      result = emps;
    } else if (activeTab === 'visitors') {
      result = vis;
    } else if (activeTab === 'vehicles') {
      result = veh;
    }

    if (term) {
      result = result.filter((item) => item.searchKey.includes(term));
    }

    return result;
  }, [data, activeTab, searchTerm]);

  // Format minutes on site
  const formatDuration = (mins) => {
    if (!mins || mins <= 0) return 'Just arrived';
    if (mins < 60) return `${mins}m`;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return `${h}h ${m}m`;
  };

  // Emergency Roll-Call CSV Export
  const handleExportEmergencyRollCall = () => {
    const nowStr = moment().format('YYYY-MM-DD_HH-mm');
    let csv = 'Roll Call List - People Currently On Site\n';
    csv += `Generated: ${moment().format('YYYY-MM-DD HH:mm:ss')}\n`;
    csv += `Total People: ${data.summary?.total_people || 0} (Employees: ${data.summary?.employees_count || 0}, Visitors: ${data.summary?.visitors_count || 0})\n\n`;
    csv += 'Type,Name,Identifier / Pass Code,Department / Host,Check-In / First Seen,Duration,Contact Phone,Source\n';

    (data.employees || []).forEach((e) => {
      const sourceLabel = e.source === 'floor_log' ? (e.re_entered ? 'Re-entered (camera)' : 'Camera sighting') : 'Checked in';
      csv += `Employee,"${e.name}","${e.employee_code || ''}","${e.department || ''}","${e.check_in_time || ''}","${formatDuration(e.duration_minutes)}","${e.phone || ''}","${sourceLabel}"\n`;
    });

    (data.visitors || []).forEach((v) => {
      csv += `Visitor,"${v.name}","${v.pass_code || ''}","Host: ${v.host_name || ''} (${v.purpose_of_visit || ''})","${v.check_in_time || ''}","${formatDuration(v.duration_minutes)}","${v.phone || ''}","Checked in"\n`;
    });

    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `EMERGENCY_ROLL_CALL_${nowStr}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    success('Emergency roll-call CSV downloaded');
  };

  const handlePrintRollCall = () => {
    window.print();
  };

  return (
    <div className="space-y-6">
      {/* Top Banner with Live Beacon and Quick Actions */}
      <div className="bg-white dark:bg-canvas rounded-2xl border border-ink-200 dark:border-white/10 p-5 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="relative flex h-4 w-4">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-4 w-4 bg-emerald-500"></span>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-xl font-bold text-gray-900 dark:text-white">Who&apos;s Here Now</h2>
                <span className="bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-400 text-xs font-semibold px-2.5 py-0.5 rounded-full border border-emerald-200 dark:border-emerald-800">
                  Live Roster
                </span>
              </div>
              <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
                Everyone currently inside, employees and visitors. Handy as a head count in an emergency.
                Last updated {moment(lastRefreshed).format('HH:mm:ss')}.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => fetchRoster()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-gray-700 dark:text-gray-200 bg-gray-50 dark:bg-white/5 border border-gray-200 dark:border-white/10 rounded-xl hover:bg-gray-100 transition shadow-sm"
              title="Refresh roster"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              onClick={handlePrintRollCall}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-gray-700 dark:text-gray-200 bg-gray-50 dark:bg-white/5 border border-gray-200 dark:border-white/10 rounded-xl hover:bg-gray-100 transition shadow-sm"
              title="Print current roster"
            >
              <Printer className="w-3.5 h-3.5" />
              Print
            </button>
            <button
              onClick={handleExportEmergencyRollCall}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold text-white bg-red-600 rounded-xl hover:bg-red-700 transition shadow-sm shadow-red-500/20"
              title="Download roll call CSV for evacuation"
            >
              <AlertTriangle className="w-3.5 h-3.5" />
              Evacuation Roll Call
            </button>
          </div>
        </div>

        {/* 4 Metric Cards */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-5 pt-5 border-t border-gray-100 dark:border-white/5">
          <div className="p-3.5 rounded-xl bg-gradient-to-br from-indigo-50/70 to-purple-50/50 dark:from-indigo-950/20 dark:to-purple-950/10 border border-indigo-100/60 dark:border-indigo-900/30">
            <div className="flex items-center justify-between text-indigo-700 dark:text-indigo-400">
              <span className="text-xs font-semibold uppercase tracking-wider">Total On Site</span>
              <Users className="w-4 h-4" />
            </div>
            <div className="mt-2 text-2xl font-black text-gray-900 dark:text-white">
              {data.summary?.total_people || 0}
            </div>
            <p className="text-[0.7857rem] text-gray-500 dark:text-gray-400 mt-0.5">Employees + Visitors</p>
          </div>

          {sections.employees && (
          <div className="p-3.5 rounded-xl bg-gradient-to-br from-emerald-50/70 to-teal-50/50 dark:from-emerald-950/20 dark:to-teal-950/10 border border-emerald-100/60 dark:border-emerald-900/30">
            <div className="flex items-center justify-between text-emerald-700 dark:text-emerald-400">
              <span className="text-xs font-semibold uppercase tracking-wider">Employees</span>
              <UserCheck className="w-4 h-4" />
            </div>
            <div className="mt-2 text-2xl font-black text-gray-900 dark:text-white">
              {data.summary?.employees_count || 0}
            </div>
            <p className="text-[0.7857rem] text-gray-500 dark:text-gray-400 mt-0.5">
              {data.summary?.employees_seen_only_count > 0
                ? data.summary?.employees_checked_in_count > 0
                  ? `${data.summary.employees_checked_in_count} checked in · ${data.summary.employees_seen_only_count} seen`
                  : 'Seen on camera today'
                : 'Inside right now'}
            </p>
          </div>
          )}

          {sections.visitors && (
          <div className="p-3.5 rounded-xl bg-gradient-to-br from-amber-50/70 to-orange-50/50 dark:from-amber-950/20 dark:to-orange-950/10 border border-amber-100/60 dark:border-amber-900/30">
            <div className="flex items-center justify-between text-amber-700 dark:text-amber-400">
              <span className="text-xs font-semibold uppercase tracking-wider">Active Visitors</span>
              <ShieldCheck className="w-4 h-4" />
            </div>
            <div className="mt-2 text-2xl font-black text-gray-900 dark:text-white">
              {data.summary?.visitors_count || 0}
            </div>
            <p className="text-[0.7857rem] text-gray-500 dark:text-gray-400 mt-0.5">Guests on premises</p>
          </div>
          )}

          {sections.vehicles && (
          <div className="p-3.5 rounded-xl bg-gradient-to-br from-blue-50/70 to-sky-50/50 dark:from-blue-950/20 dark:to-sky-950/10 border border-blue-100/60 dark:border-blue-900/30">
            <div className="flex items-center justify-between text-blue-700 dark:text-blue-400">
              <span className="text-xs font-semibold uppercase tracking-wider">Vehicles (LPR)</span>
              <Car className="w-4 h-4" />
            </div>
            <div className="mt-2 text-2xl font-black text-gray-900 dark:text-white">
              {data.summary?.vehicles_count || 0}
            </div>
            <p className="text-[0.7857rem] text-gray-500 dark:text-gray-400 mt-0.5">Inside gates right now</p>
          </div>
          )}
        </div>

        {data.summary?.unknown_sightings_today > 0 && (
          <div className="mt-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-gray-50 dark:bg-white/5 border border-gray-200/80 dark:border-white/10 text-xs text-gray-600 dark:text-gray-300">
            <span>
              <span className="font-semibold text-gray-900 dark:text-white tabular-nums">
                {data.summary.unknown_sightings_today}
              </span>{' '}
              unknown {data.summary.unknown_sightings_today === 1 ? 'sighting' : 'sightings'} today — not counted in Total On Site because cameras cannot deduplicate unrecognized faces.
            </span>
            {onOpenEntryLog && (
              <button
                type="button"
                onClick={onOpenEntryLog}
                className="shrink-0 font-semibold text-brand-600 dark:text-brand-400 hover:underline text-left sm:text-right"
              >
                View Entry Log →
              </button>
            )}
          </div>
        )}
      </div>

      {/* Roster Controls: Tabs and Search */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 p-1 bg-gray-100 dark:bg-white/5 rounded-xl w-fit">
          <button
            onClick={() => setActiveTab('all')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === 'all'
                ? 'bg-white dark:bg-canvas text-gray-900 dark:text-white shadow-sm'
                : 'text-gray-600 dark:text-gray-400 hover:text-gray-900'
            }`}
          >
            All People ({data.summary?.total_people || 0})
          </button>
          {sections.employees && (
          <button
            onClick={() => setActiveTab('employees')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === 'employees'
                ? 'bg-white dark:bg-canvas text-gray-900 dark:text-white shadow-sm'
                : 'text-gray-600 dark:text-gray-400 hover:text-gray-900'
            }`}
          >
            Staff ({data.summary?.employees_count || 0})
          </button>
          )}
          {sections.visitors && (
          <button
            onClick={() => setActiveTab('visitors')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === 'visitors'
                ? 'bg-white dark:bg-canvas text-gray-900 dark:text-white shadow-sm'
                : 'text-gray-600 dark:text-gray-400 hover:text-gray-900'
            }`}
          >
            Visitors ({data.summary?.visitors_count || 0})
          </button>
          )}
          {sections.vehicles && (
          <button
            onClick={() => setActiveTab('vehicles')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === 'vehicles'
                ? 'bg-white dark:bg-canvas text-gray-900 dark:text-white shadow-sm'
                : 'text-gray-600 dark:text-gray-400 hover:text-gray-900'
            }`}
          >
            Vehicles ({data.summary?.vehicles_count || 0})
          </button>
          )}
        </div>

        <div className="relative max-w-xs w-full">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            placeholder="Search name, code, pass..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-3.5 py-2 text-xs rounded-xl border border-gray-200 dark:border-white/10 bg-white dark:bg-canvas focus:outline-none focus:ring-2 focus:ring-brand-500 shadow-sm"
          />
        </div>
      </div>

      {/* Roster Table */}
      <div className="bg-white dark:bg-canvas rounded-2xl border border-gray-200 dark:border-white/10 overflow-hidden shadow-sm">
        {loading ? (
          <div className="py-16 text-center text-xs text-gray-400">Loading on-site roster...</div>
        ) : filteredRoster.length === 0 ? (
          <div className="py-16 text-center">
            <Users className="w-10 h-10 text-gray-300 dark:text-gray-600 mx-auto mb-2" />
            <p className="text-sm font-semibold text-gray-700 dark:text-gray-300">No active persons found</p>
            <p className="text-xs text-gray-400 mt-1">
              {searchTerm ? 'No matches found for your search term.' : 'Nobody is currently checked in on site.'}
            </p>
          </div>
        ) : activeTab === 'vehicles' ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-gray-50/75 dark:bg-white/5 border-b border-gray-100 dark:border-white/5 text-gray-500 dark:text-gray-400 font-semibold uppercase text-[0.7857rem]">
                <tr>
                  <th className="py-3 px-4">Vehicle Number</th>
                  <th className="py-3 px-4">Driver Details</th>
                  <th className="py-3 px-4">Gate / Entry Point</th>
                  <th className="py-3 px-4">Entry Time</th>
                  <th className="py-3 px-4">Duration On Site</th>
                  <th className="py-3 px-4">Category</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-white/5">
                {filteredRoster.map((veh) => (
                  <tr key={veh.id} className="hover:bg-gray-50/50 dark:hover:bg-white/5 transition">
                    <td className="py-3 px-4 font-mono font-bold text-gray-900 dark:text-white">
                      {veh.vehicle_number}
                    </td>
                    <td className="py-3 px-4">
                      <p className="font-semibold text-gray-800 dark:text-gray-200">{veh.driver_name}</p>
                      {veh.driver_phone && (
                        <p className="text-[0.7857rem] text-gray-400">{veh.driver_phone}</p>
                      )}
                    </td>
                    <td className="py-3 px-4 text-gray-600 dark:text-gray-400">{veh.gate_name}</td>
                    <td className="py-3 px-4 text-gray-600 dark:text-gray-400">
                      {veh.entry_time ? moment(veh.entry_time).format('HH:mm:ss') : 'N/A'}
                    </td>
                    <td className="py-3 px-4">
                      <span className="font-semibold text-brand-600 dark:text-brand-400">
                        {formatDuration(veh.duration_minutes)}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      <span className="capitalize px-2 py-0.5 rounded-full text-[0.7143rem] font-semibold bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-400 border border-blue-200 dark:border-blue-800">
                        {veh.category}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-gray-50/75 dark:bg-white/5 border-b border-gray-100 dark:border-white/5 text-gray-500 dark:text-gray-400 font-semibold uppercase text-[0.7857rem]">
                <tr>
                  <th className="py-3 px-4">Person</th>
                  <th className="py-3 px-4">Type</th>
                  <th className="py-3 px-4">Department / Host</th>
                  <th className="py-3 px-4">Location / Floor</th>
                  <th className="py-3 px-4">Check-In Time</th>
                  <th className="py-3 px-4">Duration On Site</th>
                  <th className="py-3 px-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-white/5">
                {filteredRoster.map((item) => {
                  const isEmp = item.category === 'Employee';
                  return (
                    <tr key={item.id} className="hover:bg-gray-50/50 dark:hover:bg-white/5 transition">
                      <td className="py-3 px-4">
                        <div className="flex items-center gap-2.5">
                          <div
                            className={`w-7 h-7 rounded-full flex items-center justify-center font-bold text-[0.7857rem] shrink-0 ${
                              isEmp
                                ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-400'
                                : 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-400'
                            }`}
                          >
                            {item.name?.charAt(0) || '?'}
                          </div>
                          <div className="min-w-0">
                            <p className="font-semibold text-gray-900 dark:text-white truncate">{item.name}</p>
                            <p className="text-[0.7857rem] text-gray-400 font-mono">
                              {isEmp ? item.employee_code || item.designation : item.pass_code || 'Visitor Pass'}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-[0.7143rem] font-semibold border ${
                            isEmp
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-400'
                              : 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-400'
                          }`}
                        >
                          {item.category}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-gray-700 dark:text-gray-300">
                        {isEmp ? (
                          <span>{item.department || 'General'}</span>
                        ) : (
                          <div>
                            <p className="font-medium text-gray-900 dark:text-white">Host: {item.host_name || 'Staff'}</p>
                            <p className="text-[0.7857rem] text-gray-400 truncate">{item.purpose_of_visit}</p>
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-gray-600 dark:text-gray-400">
                        <div className="flex items-center gap-1">
                          <MapPin className="w-3.5 h-3.5 text-gray-400 shrink-0" />
                          <span>{isEmp ? item.location || 'Building Gate' : item.allowed_floor || 'Ground Floor'}</span>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-gray-600 dark:text-gray-400">
                        {item.check_in_time ? moment(item.check_in_time).format('HH:mm:ss') : 'N/A'}
                      </td>
                      <td className="py-3 px-4">
                        <span className="font-semibold text-gray-900 dark:text-white">
                          {formatDuration(item.duration_minutes)}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        {isEmp && item.source === 'floor_log' ? (
                          <div
                            title={item.re_entered ? 'Re-entered through an entry camera after checking out' : 'Spotted by camera today without an attendance check-in'}
                          >
                            <span className="inline-flex items-center gap-1 text-[0.7857rem] font-semibold text-sky-700 dark:text-sky-400">
                              <span className="w-1.5 h-1.5 rounded-full bg-sky-500"></span>
                              {item.re_entered ? 'Re-entered' : 'Seen on site'}
                            </span>
                            <p className="text-[0.7143rem] text-gray-400">Camera sighting</p>
                          </div>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[0.7857rem] font-semibold text-emerald-600 dark:text-emerald-400">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                            On Site
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default OnSiteRoster;
