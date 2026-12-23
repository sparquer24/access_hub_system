import React, { useState, useEffect, useCallback } from 'react';
import {
    BarChart, Bar, PieChart, Pie, AreaChart, Area,
    XAxis, YAxis, CartesianGrid, Tooltip, Legend, Cell
} from 'recharts';
import moment from 'moment';
import { employeesService, departmentsService } from '../../../services/organizationsService';
import api from '../../../services/api';
import {
    Users, UserCheck, UserX, UserPlus, CalendarDays, Clock, Timer, BarChart3,
    Layers, Briefcase, CalendarRange, ShieldCheck, Trophy,
} from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import { CHART_COLORS, NAVY_SCALE, STATUS_SCALE, chartTooltipStyle } from '../../../utils/chartTheme';
import { Panel, ChartBox, SummaryStrip, SegmentBar, axisProps, chartCursor } from '../../common/analytics/AnalyticsKit';

const LEAVE_TYPES = ['casual', 'sick', 'earned', 'unpaid'];

const formatTime = (timeStr) => {
    if (!timeStr) return '';
    const [hours, minutes] = timeStr.split(':');
    const hour = parseInt(hours, 10);
    return `${hour % 12 || 12}:${minutes} ${hour >= 12 ? 'PM' : 'AM'}`;
};

const capitalize = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

const EmployeeAnalytics = ({ organizationId }) => {
    const { error: showError } = useToast();
    const [loading, setLoading] = useState(true);
    const [performanceLoading, setPerformanceLoading] = useState(true);

    const [attendanceData, setAttendanceData] = useState([]);
    const [attendanceTrendData, setAttendanceTrendData] = useState([]);
    const [typeDistribution, setTypeDistribution] = useState([]);
    const [shiftData, setShiftData] = useState([]);
    const [departmentMetrics, setDepartmentMetrics] = useState([]);
    const [leaveData, setLeaveData] = useState(null);
    const [topEmployees, setTopEmployees] = useState([]);
    const [compliance, setCompliance] = useState(null);
    const [stats, setStats] = useState({ attendanceRate: null, onTimeRate: null, avgWorkHours: null });
    const [employeeStats, setEmployeeStats] = useState(null);
    const [selectedMonth, setSelectedMonth] = useState(moment().format('YYYY-MM'));

    // Shifts with their active-employee counts
    const fetchShiftData = useCallback(async (employeesRequest) => {
        try {
            const [shiftsResp, empResponse] = await Promise.all([
                api.get('/api/v2/shifts', { params: { organization_id: organizationId, per_page: 200 } }),
                employeesRequest,
            ]);
            const shifts = shiftsResp?.data?.success ? shiftsResp.data.data?.items || [] : [];
            const allEmployees = empResponse.data?.items || [];
            setShiftData(shifts.map((shift) => {
                const range = `${formatTime(shift.start_time)} – ${formatTime(shift.end_time)}`;
                const name = capitalize(shift.name) || 'Shift';
                return {
                    name,
                    label: `${name} (${range})`,
                    employees: allEmployees.filter((emp) => emp.shift_id === shift.id && emp.is_active === true).length,
                };
            }));
        } catch (error) {
            console.error('Error fetching shift data:', error);
            setShiftData([]);
        }
    }, [organizationId]);

    // 30-day attendance summary, daily series and employment types
    const fetchAnalyticsData = useCallback(async () => {
        setLoading(true);
        try {
            const resp = await api.get('/api/analytics/attendance', {
                params: {
                    organization_id: organizationId,
                    start_date: moment().subtract(29, 'days').format('YYYY-MM-DD'),
                    end_date: moment().format('YYYY-MM-DD'),
                }
            });
            if (resp?.data?.success) {
                const data = resp.data.data || {};
                setStats({
                    attendanceRate: data.summary?.avg_attendance_rate ?? null,
                    onTimeRate: data.summary?.on_time_rate ?? null,
                    avgWorkHours: data.summary?.avg_work_hours ?? null,
                });
                const series = data.series || [];
                setAttendanceData(series.slice(-7).map((d) => ({
                    name: moment(d.date).format('ddd'),
                    present: d.present,
                    late: d.late,
                    absent: d.absent,
                })));
                setAttendanceTrendData(series.map((d) => {
                    const total = (d.present || 0) + (d.absent || 0) + (d.late || 0);
                    return {
                        date: moment(d.date).format('MMM DD'),
                        attendance: total > 0 ? Math.round((d.present / total) * 100) : 0,
                        fullDate: d.date,
                    };
                }));
                setTypeDistribution((data.employment_type_distribution || []).map((e) => ({
                    name: capitalize((e.type || 'Unknown').replaceAll('_', ' ')),
                    value: e.count,
                })));
            }
        } catch (error) {
            console.error('Error fetching analytics data:', error);
            showError('Failed to fetch analytics data');
        } finally {
            setLoading(false);
        }
    }, [organizationId, showError]);

    // Headcount, gender, departments, new joiners
    const fetchEmployeeStats = useCallback(async (employeesRequest) => {
        try {
            const [empResponse, deptResponse] = await Promise.all([
                employeesRequest,
                departmentsService.list({ organization_id: organizationId, page: 1, per_page: 1000, is_active: true }),
            ]);
            const allEmployees = empResponse.data?.items || [];
            const allDepartments = deptResponse.data?.items || deptResponse.data || [];

            const isMale = (emp) => emp.gender?.toLowerCase() === 'male' || emp.gender === 'M';
            const isFemale = (emp) => emp.gender?.toLowerCase() === 'female' || emp.gender === 'F';
            const firstDayOfMonth = moment().startOf('month');
            const genders = (list) => ({ male: list.filter(isMale).length, female: list.filter(isFemale).length });

            const active = allEmployees.filter((e) => e.is_active);
            const inactive = allEmployees.filter((e) => !e.is_active);
            const joined = allEmployees.filter((e) => e.joining_date && moment(e.joining_date).isBetween(firstDayOfMonth, moment(), 'day', '[]'));

            const deptCounts = {};
            allEmployees.forEach((emp) => {
                if (emp.department?.name) deptCounts[emp.department.name] = (deptCounts[emp.department.name] || 0) + 1;
            });
            setDepartmentMetrics(allDepartments
                .map((dept) => ({ name: dept.name, value: deptCounts[dept.name] || 0 }))
                .sort((a, b) => b.value - a.value));

            setEmployeeStats({
                total: empResponse.data?.pagination?.total_items || allEmployees.length,
                all: genders(allEmployees),
                active: active.length,
                activeGender: genders(active),
                inactive: inactive.length,
                inactiveGender: genders(inactive),
                joined: joined.length,
                joinedGender: genders(joined),
            });
        } catch (error) {
            console.error('Error fetching employee stats:', error);
            showError('Failed to fetch employee statistics');
        }
    }, [organizationId, showError]);

    // Real leave requests, grouped by type and status
    const fetchLeaves = useCallback(async () => {
        try {
            const resp = await api.get('/api/v2/leaves', { params: { organization_id: organizationId, per_page: 500 } });
            const items = (resp?.data?.data?.items || []).filter((l) => !l.organization_id || l.organization_id === organizationId);
            const monthStart = moment().startOf('month');
            const byType = LEAVE_TYPES.map((type) => ({
                name: capitalize(type),
                pending: items.filter((l) => l.leave_type === type && l.status === 'pending').length,
                approved: items.filter((l) => l.leave_type === type && l.status === 'approved').length,
            })).filter((row) => row.pending + row.approved > 0);
            setLeaveData({
                total: items.length,
                pending: items.filter((l) => l.status === 'pending').length,
                approvedThisMonth: items.filter((l) => l.status === 'approved' && l.start_date && moment(l.start_date).isSameOrAfter(monthStart, 'day')).length,
                rejected: items.filter((l) => l.status === 'rejected').length,
                byType,
            });
        } catch (error) {
            console.error('Error fetching leaves:', error);
            setLeaveData(null);
        }
    }, [organizationId]);

    // Per-employee counts (90 days, one request for everyone) → compliance bands + top performers
    const calculatePerformance = useCallback(async (employeesRequest) => {
        setPerformanceLoading(true);
        try {
            const [response, summaryResp] = await Promise.all([
                employeesRequest,
                api.get('/api/v2/attendance/employee-summary', {
                    params: {
                        organization_id: organizationId,
                        start_date: moment().subtract(90, 'days').format('YYYY-MM-DD'),
                        end_date: moment().format('YYYY-MM-DD'),
                    },
                }),
            ]);
            const activeEmployees = (response.data?.items || []).filter((emp) => emp.is_active);
            const summaryByEmployee = new Map((summaryResp?.data?.data || []).map((s) => [s.employee_id, s]));

            const scored = activeEmployees.map((emp) => {
                const s = summaryByEmployee.get(emp.id);
                if (!s || s.days === 0) return { ...emp, hasRecords: false };
                // Half days count half; punctuality is over the days they came in
                const attended = s.present + s.half_day;
                const attendance = Math.round(((s.present + s.half_day * 0.5) / s.days) * 100);
                const punctuality = attended > 0 ? Math.round(((attended - s.late) / attended) * 100) : 0;
                return {
                    ...emp,
                    hasRecords: true,
                    days: s.days,
                    scores: { attendance, punctuality, overall: Math.round(attendance * 0.6 + punctuality * 0.4) },
                };
            });

            const withRecords = scored.filter((e) => e.hasRecords);
            setCompliance({
                excellent: withRecords.filter((e) => e.scores.attendance > 95).length,
                good: withRecords.filter((e) => e.scores.attendance >= 85 && e.scores.attendance <= 95).length,
                alert: withRecords.filter((e) => e.scores.attendance < 85).length,
                noRecords: scored.length - withRecords.length,
            });
            setTopEmployees([...withRecords].sort((a, b) => b.scores.overall - a.scores.overall).slice(0, 5));
        } catch (error) {
            console.error('Error calculating performance:', error);
            showError('Failed to calculate top employees');
        } finally {
            setPerformanceLoading(false);
        }
    }, [organizationId, showError]);

    useEffect(() => {
        // One employee list request, shared by the sections that need it
        const employeesRequest = employeesService.list({ organization_id: organizationId, page: 1, per_page: 1000 });
        employeesRequest.catch(() => {}); // each section reports its own failure
        fetchAnalyticsData();
        fetchEmployeeStats(employeesRequest);
        fetchLeaves();
        calculatePerformance(employeesRequest);
        fetchShiftData(employeesRequest);
    }, [organizationId, fetchAnalyticsData, fetchEmployeeStats, fetchLeaves, calculatePerformance, fetchShiftData]);

    const dash = (v, suffix = '') => (v === null || v === undefined ? '—' : `${v}${suffix}`);
    const genderHint = (g) => (g ? `${g.male} male · ${g.female} female` : undefined);
    const monthTrend = attendanceTrendData.filter((d) => moment(d.fullDate).format('YYYY-MM') === selectedMonth);

    const workforceCells = [
        { icon: Users, label: 'Total employees', value: employeeStats ? employeeStats.total : '—', hint: genderHint(employeeStats?.all) },
        { icon: UserCheck, label: 'Active', value: employeeStats ? employeeStats.active : '—', hint: genderHint(employeeStats?.activeGender) },
        { icon: UserX, label: 'Inactive', value: employeeStats ? employeeStats.inactive : '—', hint: genderHint(employeeStats?.inactiveGender) },
        { icon: UserPlus, label: 'Joined this month', value: employeeStats ? employeeStats.joined : '—', hint: genderHint(employeeStats?.joinedGender) },
    ];
    const attendanceCells = [
        { icon: CalendarDays, label: 'Attendance rate', value: dash(stats.attendanceRate, '%'), hint: 'Last 30 days · target 95%' },
        { icon: Clock, label: 'On-time arrivals', value: dash(stats.onTimeRate, '%'), hint: 'Last 30 days · target 90%' },
        { icon: Timer, label: 'Avg. work hours', value: dash(stats.avgWorkHours, 'h'), hint: 'First in to last out, breaks included · target 8h' },
    ];

    return (
        <div className="space-y-4 animate-fadeIn overflow-y-auto pr-1">
            {/* Summary */}
            <div className="grid grid-cols-1 2xl:grid-cols-[4fr_3fr] gap-4">
                <SummaryStrip cells={workforceCells} />
                <SummaryStrip cells={attendanceCells} />
            </div>

            {/* Attendance trend + compliance */}
            <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
                <Panel
                    icon={BarChart3}
                    title="Daily attendance rate"
                    className="xl:col-span-2"
                    aside={(
                        <select
                            value={selectedMonth}
                            onChange={(e) => setSelectedMonth(e.target.value)}
                            className="h-8 pl-2.5 pr-7 text-xs font-medium rounded-lg border border-line-strong bg-surface text-fg focus:outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                            aria-label="Month"
                        >
                            {[...Array(12)].map((_, i) => {
                                const month = moment().subtract(i, 'months');
                                return <option key={month.format('YYYY-MM')} value={month.format('YYYY-MM')}>{month.format('MMM YYYY')}</option>;
                            })}
                        </select>
                    )}
                >
                    <ChartBox loading={loading} hasData={monthTrend.length > 0} emptyText="No attendance recorded for this month">
                        <AreaChart data={monthTrend} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                            <defs>
                                <linearGradient id="ea-attendance" x1="0" y1="0" x2="0" y2="1">
                                    <stop offset="0%" stopColor={CHART_COLORS.pink} stopOpacity={0.16} />
                                    <stop offset="100%" stopColor={CHART_COLORS.pink} stopOpacity={0} />
                                </linearGradient>
                            </defs>
                            <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                            <XAxis dataKey="date" {...axisProps} minTickGap={16} />
                            <YAxis {...axisProps} domain={[0, 100]} />
                            <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => [`${value}%`, 'Attendance']} />
                            <Area type="monotone" dataKey="attendance" stroke={CHART_COLORS.pink} strokeWidth={2.5} fill="url(#ea-attendance)" />
                        </AreaChart>
                    </ChartBox>
                </Panel>

                <Panel icon={ShieldCheck} title="Attendance compliance" aside="Last 90 days">
                    {performanceLoading ? (
                        <div className="space-y-3"><div className="ah-skeleton h-2 w-full rounded-full" /><div className="ah-skeleton h-24 w-full" /></div>
                    ) : !compliance || compliance.excellent + compliance.good + compliance.alert === 0 ? (
                        <p className="text-sm text-fg-subtle">No attendance records yet.</p>
                    ) : (
                        <>
                            <SegmentBar
                                label="Employees by attendance band"
                                segments={[
                                    { label: 'Excellent (over 95%)', value: compliance.excellent, color: STATUS_SCALE.good },
                                    { label: 'Good (85–95%)', value: compliance.good, color: STATUS_SCALE.watch },
                                    { label: 'Needs attention (under 85%)', value: compliance.alert, color: STATUS_SCALE.problem },
                                ]}
                            />
                            {compliance.noRecords > 0 && (
                                <p className="mt-3 pt-3 border-t border-line text-xs text-fg-subtle">
                                    {compliance.noRecords} active employee{compliance.noRecords === 1 ? '' : 's'} without records
                                </p>
                            )}
                        </>
                    )}
                </Panel>
            </div>

            {/* Weekly status, departments, leaves */}
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 items-start">
                <Panel icon={CalendarDays} title="Last 7 days">
                    <ChartBox loading={loading} hasData={attendanceData.length > 0} emptyText="No attendance in the last 7 days" height="h-52">
                        <BarChart data={attendanceData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                            <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                            <XAxis dataKey="name" {...axisProps} />
                            <YAxis {...axisProps} allowDecimals={false} />
                            <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
                            <Legend iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
                            <Bar dataKey="present" name="Present" stackId="a" fill={STATUS_SCALE.good} />
                            <Bar dataKey="late" name="Late" stackId="a" fill={STATUS_SCALE.watch} />
                            <Bar dataKey="absent" name="Absent" stackId="a" fill={STATUS_SCALE.problem} radius={[4, 4, 0, 0]} />
                        </BarChart>
                    </ChartBox>
                </Panel>

                <Panel icon={Layers} title="Department headcount">
                    <ChartBox loading={!employeeStats} hasData={departmentMetrics.length > 0} emptyText="No departments yet" height="h-52">
                        <BarChart data={departmentMetrics} layout="vertical" margin={{ top: 4, right: 28, left: 0, bottom: 0 }}>
                            <CartesianGrid horizontal={false} stroke={CHART_COLORS.grid} />
                            <XAxis type="number" {...axisProps} allowDecimals={false} />
                            <YAxis dataKey="name" type="category" width={72} {...axisProps} />
                            <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [value, 'Employees']} />
                            <Bar dataKey="value" fill={CHART_COLORS.navy} radius={[0, 4, 4, 0]} barSize={10.5}
                                label={{ position: 'right', fontSize: 8.25, fill: CHART_COLORS.muted }} />
                        </BarChart>
                    </ChartBox>
                </Panel>

                <Panel icon={CalendarRange} title="Leave requests">
                    {!leaveData ? (
                        <p className="text-sm text-fg-subtle">Leave data is unavailable right now.</p>
                    ) : (
                        <>
                            <dl className="grid grid-cols-1 gap-2 mb-4 sm:grid-cols-3">
                                {[
                                    ['Pending', leaveData.pending, leaveData.pending > 0 ? 'text-brand-600' : 'text-fg'],
                                    ['Approved this month', leaveData.approvedThisMonth, 'text-fg'],
                                    ['Rejected', leaveData.rejected, 'text-fg'],
                                ].map(([label, value, tone]) => (
                                    <div key={label} className="rounded-xl bg-surface-muted border border-line px-3 py-2.5">
                                        <dt className="text-xs text-fg-subtle leading-tight">{label}</dt>
                                        <dd className={`font-display text-xl font-bold tabular ${tone}`}>{value}</dd>
                                    </div>
                                ))}
                            </dl>
                            <ChartBox hasData={leaveData.byType.length > 0} emptyText="No pending or approved leave" height="h-36">
                                <BarChart data={leaveData.byType} margin={{ top: 4, right: 8, left: -24, bottom: 0 }}>
                                    <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} />
                                    <XAxis dataKey="name" {...axisProps} />
                                    <YAxis {...axisProps} allowDecimals={false} />
                                    <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} />
                                    <Bar dataKey="approved" name="Approved" stackId="l" fill={CHART_COLORS.navy} />
                                    <Bar dataKey="pending" name="Pending" stackId="l" fill={CHART_COLORS.pink} radius={[4, 4, 0, 0]} />
                                </BarChart>
                            </ChartBox>
                        </>
                    )}
                </Panel>
            </div>

            {/* Employment types + shifts */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-start">
                <Panel icon={Briefcase} title="Employment types">
                    <ChartBox loading={loading} hasData={typeDistribution.length > 0} emptyText="Employment types haven't been recorded" height="h-52">
                        <PieChart>
                            <Pie data={typeDistribution} cx="50%" cy="50%" innerRadius={39} outerRadius={59} paddingAngle={2} dataKey="value" stroke="none">
                                {typeDistribution.map((entry, index) => (
                                    <Cell key={`type-${index}`} fill={NAVY_SCALE[index % NAVY_SCALE.length]} />
                                ))}
                            </Pie>
                            <Tooltip contentStyle={chartTooltipStyle} formatter={(value) => `${value} employees`} />
                            <Legend verticalAlign="middle" align="right" layout="vertical" iconType="circle" iconSize={6} wrapperStyle={{ fontSize: 9 }} />
                        </PieChart>
                    </ChartBox>
                </Panel>

                <Panel icon={Clock} title="Shifts">
                    <ChartBox hasData={shiftData.length > 0} emptyText="No shifts configured" height="h-52">
                        <BarChart data={shiftData} layout="vertical" margin={{ top: 4, right: 28, left: 0, bottom: 0 }}>
                            <CartesianGrid horizontal={false} stroke={CHART_COLORS.grid} />
                            <XAxis type="number" {...axisProps} allowDecimals={false} />
                            <YAxis dataKey="label" type="category" width={113} {...axisProps} fontSize={8.25} />
                            <Tooltip contentStyle={chartTooltipStyle} cursor={chartCursor} formatter={(value) => [value, 'Employees']} />
                            <Bar dataKey="employees" fill={CHART_COLORS.navy} radius={[0, 4, 4, 0]} barSize={10.5}
                                label={{ position: 'right', fontSize: 8.25, fill: CHART_COLORS.muted }} />
                        </BarChart>
                    </ChartBox>
                </Panel>
            </div>

            {/* Top performers */}
            <Panel icon={Trophy} title="Top performers" aside="Attendance & punctuality · last 90 days" bodyClassName="p-0">
                {performanceLoading ? (
                    <div className="p-4 space-y-2">{[0, 1, 2].map((i) => <div key={i} className="ah-skeleton h-10 w-full" />)}</div>
                ) : topEmployees.length === 0 ? (
                    <p className="p-4 text-sm text-fg-subtle">Rankings appear once employees have attendance records.</p>
                ) : (
                    <div className="overflow-x-auto">
                        <table className="min-w-full text-sm">
                            <thead className="bg-surface-muted border-b border-line">
                                <tr>
                                    {['#', 'Employee', 'Department', 'Attendance', 'Punctuality', 'Score'].map((h) => (
                                        <th key={h} className="px-4 py-2.5 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">{h}</th>
                                    ))}
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-ink-100">
                                {topEmployees.map((emp, idx) => (
                                    <tr key={emp.id} className="hover:bg-ink-50/70">
                                        <td className="px-4 py-2.5">
                                            <span className={`inline-flex w-6 h-6 items-center justify-center rounded-full text-xs font-bold ${idx === 0 ? 'bg-brand-600 text-white' : 'bg-ink-100 text-fg'}`}>{idx + 1}</span>
                                        </td>
                                        <td className="px-4 py-2.5 font-semibold text-fg whitespace-nowrap">{emp.full_name}</td>
                                        <td className="px-4 py-2.5 text-fg-muted whitespace-nowrap">{emp.department?.name || '—'}</td>
                                        <td className="px-4 py-2.5 tabular text-fg">{emp.scores.attendance}%</td>
                                        <td className="px-4 py-2.5 tabular text-fg">{emp.scores.punctuality}%</td>
                                        <td className="px-4 py-2.5 w-48">
                                            <div className="flex items-center gap-2">
                                                <div className="flex-1 h-1.5 rounded-full bg-ink-100 overflow-hidden">
                                                    <div className="h-full rounded-full bg-ink-900" style={{ width: `${emp.scores.overall}%` }} />
                                                </div>
                                                <span className="font-semibold text-fg tabular w-9 text-right">{emp.scores.overall}</span>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </Panel>
        </div>
    );
};

export default EmployeeAnalytics;
