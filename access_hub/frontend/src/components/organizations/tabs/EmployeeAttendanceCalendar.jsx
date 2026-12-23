import React, { useState, useEffect, useCallback } from 'react';
import { Select } from 'antd';
import moment from 'moment';
import { attendanceService } from '../../../services/organizationsService';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import { CalendarDays as LuCalendarDays } from 'lucide-react';

const { Option } = Select;

const EmployeeAttendanceCalendar = ({
    employees = [],
    selectedEmployeeId = null,
    calendarRef = null,
    viewMode = 'admin', // 'admin' | 'employee' | 'manager'
    currentEmployee = null, // Optional: Pass full employee object if available, useful for employee view
    organizationId = null
}) => {
    const { error: showError } = useToast();
    const [selectedEmployee, setSelectedEmployee] = useState(selectedEmployeeId);
    const [selectedMonth, setSelectedMonth] = useState(moment());
    const [attendanceData, setAttendanceData] = useState([]);
    const [loading, setLoading] = useState(false);
    const [employeeDetails, setEmployeeDetails] = useState(currentEmployee);
    const [stats, setStats] = useState({
        present: 0,
        absent: 0,
        leave: 0,
        late: 0,
        avgHours: 0
    });

    // Update selected employee when prop changes
    useEffect(() => {
        if (selectedEmployeeId) {
            setSelectedEmployee(selectedEmployeeId);
        }
    }, [selectedEmployeeId]);

    // Auto-select first employee if none selected and employees are available
    useEffect(() => {
        if (!selectedEmployee && !selectedEmployeeId && employees.length > 0 && viewMode !== 'employee') {
            setSelectedEmployee(employees[0].id);
        }
    }, [employees, selectedEmployee, selectedEmployeeId, viewMode]);

    // Update employee details when selected employee changes
    useEffect(() => {
        if (selectedEmployee) {
            if (employees.length > 0) {
                const emp = employees.find(e => e.id === selectedEmployee);
                setEmployeeDetails(emp);
            } else if (currentEmployee && currentEmployee.id === selectedEmployee) {
                setEmployeeDetails(currentEmployee);
            }
            // Nothing is fetched here: without details in props the name is not shown
        }
    }, [selectedEmployee, employees, currentEmployee]);

    const calculateStats = useCallback((records) => {
        let present = 0;
        let absent = 0;
        let leave = 0;
        let late = 0;
        let totalHours = 0;
        let hoursCount = 0;

        records.forEach(record => {
            if (record.status === 'present') {
                present++;
                const checkInTime = moment(record.check_in_time);
                if (checkInTime.hour() > 9 || (checkInTime.hour() === 9 && checkInTime.minute() > 15)) {
                    late++;
                }
                if (record.work_hours) {
                    totalHours += record.work_hours;
                    hoursCount++;
                }
            } else if (record.status === 'absent') {
                absent++;
            } else if (record.status === 'on_leave') {
                leave++;
            }
        });

        setStats({
            present,
            absent,
            leave,
            late,
            avgHours: hoursCount > 0 ? (totalHours / hoursCount).toFixed(1) : 0
        });
    }, []);

    const fetchAttendanceData = useCallback(async () => {
        if (!selectedEmployee) return;

        setLoading(true);
        try {
            const startDate = selectedMonth.clone().startOf('month').format('YYYY-MM-DD');
            const endDate = selectedMonth.clone().endOf('month').format('YYYY-MM-DD');

            const response = await attendanceService.list({
                organization_id: organizationId,
                employee_id: selectedEmployee,
                start_date: startDate,
                end_date: endDate,
                per_page: 100
            });

            const records = response.data?.items || [];
            setAttendanceData(records);
            calculateStats(records);
        } catch (error) {
            console.error('Error fetching attendance data:', error);
            showError('Failed to fetch attendance data');
            setAttendanceData([]);
        } finally {
            setLoading(false);
        }
    }, [selectedEmployee, selectedMonth, organizationId, showError, calculateStats]);

    useEffect(() => {
        if (selectedEmployee) {
            fetchAttendanceData();
        }
    }, [selectedEmployee, selectedMonth, fetchAttendanceData]);

    const getAttendanceForDate = (date) => {
        const dateStr = date.format('YYYY-MM-DD');
        return attendanceData.find(record => moment(record.date).format('YYYY-MM-DD') === dateStr);
    };

    const getDayStatus = (date) => {
        const record = getAttendanceForDate(date);
        if (!record) return 'no-data';

        if (record.status === 'present') {
            const checkInTime = moment(record.check_in_time);
            if (checkInTime.hour() > 9 || (checkInTime.hour() === 9 && checkInTime.minute() > 15)) {
                return 'late';
            }
            return 'present';
        }

        if (record.status === 'absent') return 'absent';
        if (record.status === 'on_leave') return 'leave';
        return 'no-data';
    };

    const getDayColor = (status) => {
        switch (status) {
            case 'present': return 'bg-green-100 border-green-400 text-green-800';
            case 'late': return 'bg-orange-100 border-orange-400 text-orange-800';
            case 'absent': return 'bg-red-100 border-red-400 text-red-800';
            case 'leave': return 'bg-yellow-100 border-yellow-400 text-yellow-800';
            default: return 'bg-brand-50 border-ink-200 text-ink-500';
        }
    };

    const renderCalendar = () => {
        const startOfMonth = selectedMonth.clone().startOf('month');
        const endOfMonth = selectedMonth.clone().endOf('month');
        const startDate = startOfMonth.clone().startOf('week');
        const endDate = endOfMonth.clone().endOf('week');

        const calendar = [];
        const day = startDate.clone();

        while (day.isBefore(endDate, 'day')) {
            const week = [];
            for (let i = 0; i < 7; i++) {
                const currentDay = day.clone();
                const isCurrentMonth = currentDay.month() === selectedMonth.month();
                const isFuture = currentDay.isAfter(moment(), 'day');
                const status = isCurrentMonth && !isFuture ? getDayStatus(currentDay) : 'no-data';
                const record = getAttendanceForDate(currentDay);

                week.push(
                    <div
                        key={currentDay.format('YYYY-MM-DD')}
                        className={`min-h-[5rem] h-20 p-1 border ${getDayColor(status)} ${!isCurrentMonth ? 'opacity-30' : ''
                            } ${isFuture ? 'opacity-20' : ''} transition-all hover:shadow-md relative group text-xs`}
                    >
                        <div className="font-bold text-[0.7857rem] absolute top-0.5 left-0.5">{currentDay.format('D')}</div>
                        {record && isCurrentMonth && !isFuture && (
                            <div className="text-[0.7857rem] mt-3 leading-tight text-center">
                                {record.work_hours ? (
                                    <div className="font-semibold">{record.work_hours}h</div>
                                ) : (
                                    <div>{record.status === 'present' ? 'P' : record.status === 'absent' ? 'A' : 'L'}</div>
                                )}
                            </div>
                        )}

                        {/* Tooltip */}
                        {record && isCurrentMonth && !isFuture && (
                            <div className="absolute bottom-full left-1/2 transform -translate-x-1/2 mb-2 hidden group-hover:block z-10">
                                <div className="bg-ink-900 text-white text-xs rounded-lg py-2 px-3 whitespace-nowrap shadow-lg">
                                    <div className="font-bold mb-1">{currentDay.format('MMM D, YYYY')}</div>
                                    <div>Status: {record.status.replace('_', ' ').toUpperCase()}</div>
                                    {record.check_in_time && (
                                        <div>Check-in: {moment(record.check_in_time).format('hh:mm A')}</div>
                                    )}
                                    {record.check_out_time && (
                                        <div>Check-out: {moment(record.check_out_time).format('hh:mm A')}</div>
                                    )}
                                    {record.work_hours && (
                                        <div>First in to last out: {record.work_hours}h</div>
                                    )}
                                    <div className="absolute top-full left-1/2 transform -translate-x-1/2 border-4 border-transparent border-t-ink-900"></div>
                                </div>
                            </div>
                        )}
                    </div>
                );
                day.add(1, 'day');
            }
            calendar.push(
                <div key={day.format('YYYY-MM-DD')} className="grid grid-cols-7 gap-1 h-full">
                    {week}
                </div>
            );
        }

        return calendar;
    };

    return (
        <div className="space-y-3 overflow-y-auto">
            {/* Controls */}
            <div className="flex gap-3 items-center justify-end bg-brand-50 p-2 rounded-lg border border-ink-200">
                {viewMode !== 'employee' && (
                    <div className="w-80">
                        <Select
                            showSearch
                            placeholder="Choose Employee"
                            className="w-full text-sm"
                            size="small"
                            onChange={setSelectedEmployee}
                            value={selectedEmployee}
                            filterOption={(input, option) =>
                                option.children.toLowerCase().includes(input.toLowerCase())
                            }
                        >
                            {employees.map(emp => (
                                <Option key={emp.id} value={emp.id}>
                                    {emp.full_name} ({emp.employee_code})
                                </Option>
                            ))}
                        </Select>
                    </div>
                )}

                <div className="w-48">
                    <Select
                        className="w-full text-sm"
                        size="small"
                        value={selectedMonth.format('YYYY-MM')}
                        onChange={(value) => setSelectedMonth(moment(value, 'YYYY-MM'))}
                        placeholder="Choose Month"
                    >
                        {Array.from({ length: 12 }, (_, i) => {
                            const month = moment().subtract(i, 'months');
                            return (
                                <Option key={month.format('YYYY-MM')} value={month.format('YYYY-MM')}>
                                    {month.format('MMMM YYYY')}
                                </Option>
                            );
                        })}
                    </Select>
                </div>
            </div>

            {!selectedEmployee ? (
                <div className="ah-card text-center py-14 px-6">
                    <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl"><LuCalendarDays className="ah-icon" aria-hidden="true" /></div>
                    <h3 className="text-base font-semibold text-fg mb-1">Select an Employee</h3>
                    <p className="text-ink-600">Choose an employee to view their attendance calendar</p>
                </div>
            ) : loading ? (
                <div className="flex items-center justify-center py-12 min-h-[21.4286rem]">
                    <Loader type="ai" size="large" text="Analyzing Attendance Pattern..." />
                </div>
            ) : (
                <div className="flex flex-col lg:flex-row gap-4">
                    {/* Left Column: Stats (1/3 width) */}
                    <div className="w-full lg:w-1/3 space-y-4">

                        <div className="bg-white rounded-lg border border-ink-200 p-4 shadow-sm">
                            <h4 className="font-bold text-ink-800 text-sm mb-3 uppercase tracking-wider border-b border-ink-100 pb-2">
                                Monthly Summary
                            </h4>
                            <div className="grid grid-cols-2 gap-3">
                                <div className="p-3 rounded bg-green-50 border border-green-100 text-center">
                                    <div className="w-8 h-2 bg-green-500 rounded-full mx-auto mb-2"></div>
                                    <div className="text-xs text-ink-500 uppercase font-semibold mb-1">Present</div>
                                    <div className="text-xl font-bold text-ink-900">{stats.present}</div>
                                    <div className="text-xs text-ink-500">days</div>
                                </div>

                                <div className="p-3 rounded bg-orange-50 border border-orange-100 text-center">
                                    <div className="w-8 h-2 bg-orange-500 rounded-full mx-auto mb-2"></div>
                                    <div className="text-xs text-ink-500 uppercase font-semibold mb-1">Late Arrivals</div>
                                    <div className="text-xl font-bold text-ink-900">{stats.late}</div>
                                    <div className="text-xs text-ink-500">days</div>
                                </div>

                                <div className="p-3 rounded bg-red-50 border border-red-100 text-center">
                                    <div className="w-8 h-2 bg-red-500 rounded-full mx-auto mb-2"></div>
                                    <div className="text-xs text-ink-500 uppercase font-semibold mb-1">Absent</div>
                                    <div className="text-xl font-bold text-ink-900">{stats.absent}</div>
                                    <div className="text-xs text-ink-500">days</div>
                                </div>

                                <div className="p-3 rounded bg-yellow-50 border border-yellow-100 text-center">
                                    <div className="w-8 h-2 bg-yellow-500 rounded-full mx-auto mb-2"></div>
                                    <div className="text-xs text-ink-500 uppercase font-semibold mb-1">On Leave</div>
                                    <div className="text-xl font-bold text-ink-900">{stats.leave}</div>
                                    <div className="text-xs text-ink-500">days</div>
                                </div>
                            </div>
                            
                            {/* Avg Hours as separate full-width item below grid */}
                            <div className="mt-3 p-3 rounded bg-ink-50 border border-ink-100 text-center">
                                <div className="w-8 h-2 bg-ink-500 rounded-full mx-auto mb-2"></div>
                                <div className="text-xs text-ink-500 uppercase font-semibold mb-1">Avg. Hours</div>
                                <div className="text-xl font-bold text-ink-900">{stats.avgHours}<span className="text-sm">h</span></div>
                                <div className="text-xs text-ink-500">/day</div>
                            </div>
                        </div>


                    </div>

                    {/* Right Column: Calendar (2/3 width) */}
                    <div className="w-full lg:w-2/3">
                        <div className="bg-white rounded-lg shadow-sm overflow-hidden border border-ink-200">
                            <div className="bg-brand-50 px-3 py-2 border-b border-ink-200 flex justify-between items-center">
                                <h3 className="text-ink-700 font-bold text-sm">
                                    {selectedMonth.format('MMMM YYYY')}
                                </h3>
                                {employeeDetails && (
                                    <span className="text-xs text-ink-500 font-medium bg-white px-2 py-0.5 rounded border border-ink-200">
                                        {employeeDetails.full_name}
                                    </span>
                                )}
                            </div>

                            <div className="p-2 min-h-[32.1429rem] pb-4">
                                {/* Day Headers */}
                                <div className="grid grid-cols-7 gap-1 mb-1">
                                    {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(day => (
                                        <div key={day} className="text-center font-bold text-[0.7857rem] text-ink-500 py-0.5 uppercase tracking-wide">
                                            {day}
                                        </div>
                                    ))}
                                </div>

                                {/* Calendar Grid */}
                                {renderCalendar()}
                            </div>

                            {/* Legend - Below Calendar */}
                            <div className="bg-brand-50 px-3 py-2 border-t border-ink-200 flex flex-wrap gap-4 items-center">
                                <span className="font-bold text-ink-700 text-[0.7857rem] uppercase tracking-wider">Legend:</span>
                                <div className="flex items-center gap-1.5">
                                    <div className="w-2.5 h-2.5 bg-green-100 border border-green-400 rounded-sm"></div>
                                    <span className="text-[0.7857rem] font-medium text-ink-600">Present</span>
                                </div>
                                <div className="flex items-center gap-1.5">
                                    <div className="w-2.5 h-2.5 bg-orange-100 border border-orange-400 rounded-sm"></div>
                                    <span className="text-[0.7857rem] font-medium text-ink-600">Late Arrival</span>
                                </div>
                                <div className="flex items-center gap-1.5">
                                    <div className="w-2.5 h-2.5 bg-red-100 border border-red-400 rounded-sm"></div>
                                    <span className="text-[0.7857rem] font-medium text-ink-600">Absent</span>
                                </div>
                                <div className="flex items-center gap-1.5">
                                    <div className="w-2.5 h-2.5 bg-yellow-100 border border-yellow-400 rounded-sm"></div>
                                    <span className="text-[0.7857rem] font-medium text-ink-600">On Leave</span>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
};

export default EmployeeAttendanceCalendar;
