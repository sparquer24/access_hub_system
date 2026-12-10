import React, { useState, useEffect, useCallback } from 'react';
import { DatePicker, Input, Select, Table, Tag, Button, TimePicker, Popconfirm } from 'antd';
import { useToast } from '../../../contexts/ToastContext';
import moment from 'moment';
import { attendanceService } from '../../../services/organizationsService';
import Loader from '../../common/Loader';
import AttendanceLogDetail from './AttendanceLogDetail';
import { RefreshCw as LuRefreshCw, Search as LuSearch } from 'lucide-react';
import PaginationBar from '../../common/PaginationBar';
import useStickyTableHead from '../../common/useStickyTableHead';

const { RangePicker } = DatePicker;
const { Option } = Select;

const EmployeeAttendanceLogs = ({ employees = [], onEmployeeClick, organizationId }) => {
    const { success, error: showError } = useToast();
    const [logs, setLogs] = useState([]);
    const [loading, setLoading] = useState(false);
    const [searchText, setSearchText] = useState('');
    const [statusFilter, setStatusFilter] = useState('all');
    const [dateRange, setDateRange] = useState([moment(), moment()]);
    const [pagination, setPagination] = useState({
        current: 1,
        pageSize: 10,
        total: 0
    });

    // Editing State
    const [editingId, setEditingId] = useState(null);
    const [editForm, setEditForm] = useState({});
    const [avatarErrors, setAvatarErrors] = useState({});
    // Log whose camera captures (time + snapshot) are shown
    const [detailRecord, setDetailRecord] = useState(null);
    const currentPage = pagination.current;
    const currentPageSize = pagination.pageSize;
    const tableWrap = useStickyTableHead();

    useEffect(() => {
        setPagination(prev => (
            prev.current === 1 ? prev : { ...prev, current: 1 }
        ));
    }, [statusFilter, searchText, dateRange, organizationId]);

    const fetchLogs = useCallback(async () => {
        try {
            setLoading(true);
            const params = {
                organization_id: organizationId,
                page: currentPage,
                per_page: currentPageSize,
            };

            if (statusFilter !== 'all') {
                if (statusFilter === 'active') {
                    params.status = 'present';
                } else if (statusFilter === 'late') {
                    params.status = 'present';
                } else {
                    params.status = statusFilter;
                }
            }

            if (searchText) {
                params.search = searchText;
            }

            if (dateRange && dateRange[0] && dateRange[1]) {
                params.start_date = dateRange[0].format('YYYY-MM-DD');
                params.end_date = dateRange[1].format('YYYY-MM-DD');
            }

            const response = await attendanceService.list(params);

            if (response.success) {
                let items = response.data.items || [];
                const paginationInfo = response.data?.pagination || {};

                if (statusFilter === 'active') {
                    items = items.filter(i => !i.check_out_time);
                } else if (statusFilter === 'late') {
                    items = items.filter(i => {
                        if (!i.check_in_time) return false;
                        const checkIn = moment(i.check_in_time);
                        return checkIn.hour() > 9 || (checkIn.hour() === 9 && checkIn.minute() > 15);
                    });
                }

                setLogs(items);
                setPagination(prev => ({
                    ...prev,
                    total: paginationInfo.total_items ?? paginationInfo.total ?? response.data?.total_items ?? items.length
                }));
            }
        } catch (error) {
            console.error('Error fetching logs:', error);
            showError('Failed to load attendance logs');
        } finally {
            setLoading(false);
        }
    }, [organizationId, currentPage, currentPageSize, statusFilter, searchText, dateRange, showError]);

    useEffect(() => {
        fetchLogs();
    }, [fetchLogs]);

    const handleTableChange = (newPagination) => {
        setPagination(prev => ({
            ...prev,
            current: newPagination.current,
            pageSize: newPagination.pageSize
        }));
    };

    const isEditing = (record) => record.id === editingId;

    const startEditing = (record) => {
        setEditingId(record.id);
        setEditForm({
            ...record,
            check_in_time: record.check_in_time ? moment(record.check_in_time) : null,
            check_out_time: record.check_out_time ? moment(record.check_out_time) : null,
        });
    };

    const cancelEditing = () => {
        setEditingId(null);
        setEditForm({});
    };

    const getEmployeeImage = (employee = {}, record = null) => {
        const matchedEmployee = employees.find((emp) =>
            emp.id === record?.employee_id ||
            emp.employee_id === record?.employee_id ||
            (employee?.employee_code && emp.employee_code === employee.employee_code) ||
            (employee?.id && emp.id === employee.id)
        );

        return (
            employee.photo_base64 ||
            employee.photo_url ||
            employee.photo ||
            employee.profile_image ||
            employee.profile_image_url ||
            employee.avatar ||
            employee.avatar_url ||
            employee.image ||
            matchedEmployee?.photo_base64 ||
            matchedEmployee?.photo ||
            matchedEmployee?.photo_url ||
            ''
        );
    };

    const handleAvatarError = (employeeId) => {
        setAvatarErrors(prev => ({ ...prev, [employeeId]: true }));
    };

    const saveEditing = async (id) => {
        try {
            setLoading(true);
            const payload = {
                status: editForm.status,
                check_in_time: editForm.check_in_time ? editForm.check_in_time.toISOString() : null,
                check_out_time: editForm.check_out_time ? editForm.check_out_time.toISOString() : null,
            };

            const response = await attendanceService.update(id, payload);
            if (response.success) {
                success('Attendance updated successfully');
                setEditingId(null);
                fetchLogs();
            }
        } catch (error) {
            console.error('Error saving attendance:', error);
            showError('Failed to update attendance');
        } finally {
            setLoading(false);
        }
    };

    const deleteLog = async (id) => {
        try {
            await attendanceService.delete(id);
            success('Attendance log deleted');
            fetchLogs();
        } catch (error) {
            console.error('Error deleting attendance:', error);
            showError(error.response?.status === 403 ? "You don't have permission to delete logs." : 'Failed to delete attendance log');
        }
    };

    const columns = [
        {
            title: 'S.No',
            key: 'serial_number',
            width: 60,
            render: (_, __, index) => {
                const currentPage = pagination.current || 1;
                const pageSize = pagination.pageSize || 10;
                return <span className="text-ink-600">{((currentPage - 1) * pageSize) + index + 1}</span>;
            }
        },
        {
            title: 'Employee',
            dataIndex: 'employee',
            key: 'employee',
            render: (employee, record) => {
                const avatarKey = employee?.id || record?.employee_id || employee?.employee_code || 'unknown';
                const imageSrc = getEmployeeImage(employee, record);
                const showImage = imageSrc && !avatarErrors[avatarKey];

                return (
                    <div
                        className="flex items-center gap-3 cursor-pointer group"
                        onClick={(e) => {
                            // Opens the employee, not the log's captures
                            e.stopPropagation();
                            onEmployeeClick?.(employee?.id);
                        }}
                    >
                        {showImage ? (
                            <img
                                src={imageSrc}
                                alt={employee?.full_name || 'Employee'}
                                className="w-8 h-8 rounded-full object-cover border border-brand-100"
                                onError={() => handleAvatarError(avatarKey)}
                            />
                        ) : (
                            <div className="w-8 h-8 bg-brand-100 group-hover:bg-brand-200 transition-colors rounded-full flex items-center justify-center text-brand-600 font-bold text-xs">
                                {employee?.full_name?.charAt(0).toUpperCase()}
                            </div>
                        )}
                        <div>
                            <div className="font-medium text-ink-900 group-hover:text-brand-600 transition-colors">
                                {employee?.full_name || 'Unknown'}
                            </div>
                            <div className="text-xs text-ink-500">{employee?.employee_code || 'N/A'}</div>
                        </div>
                    </div>
                );
            },
        },
        {
            title: 'Date',
            dataIndex: 'date',
            key: 'date',
            render: (text) => <span className="text-ink-600">{moment(text).format('MMM DD, YYYY')}</span>
        },
        {
            title: 'Check In',
            dataIndex: 'check_in_time',
            key: 'check_in_time',
            render: (text, record) => {
                if (isEditing(record)) {
                    return (
                        <TimePicker
                            value={editForm.check_in_time}
                            onChange={(time) => setEditForm({ ...editForm, check_in_time: time })}
                            format="HH:mm:ss"
                            size="small"
                        />
                    );
                }
                return text ? (
                    <span className="font-mono text-ink-700 bg-brand-50 px-2 py-0.5 rounded border border-ink-200 text-xs">
                        {moment(text).format('HH:mm:ss')}
                    </span>
                ) : '-'
            }
        },
        {
            title: 'Check Out',
            dataIndex: 'check_out_time',
            key: 'check_out_time',
            render: (text, record) => {
                if (isEditing(record)) {
                    return (
                        <TimePicker
                            value={editForm.check_out_time}
                            onChange={(time) => setEditForm({ ...editForm, check_out_time: time })}
                            format="HH:mm:ss"
                            size="small"
                        />
                    );
                }
                return text ? (
                    <span className="font-mono text-ink-700 bg-brand-50 px-2 py-0.5 rounded border border-ink-200 text-xs">
                        {moment(text).format('HH:mm:ss')}
                    </span>
                ) : (
                    <span className="text-xs text-green-600 font-medium bg-green-50 px-2 py-0.5 rounded-full border border-green-100">
                        Active
                    </span>
                )
            }
        },
        {
            title: 'Status',
            dataIndex: 'status',
            key: 'status',
            render: (status, record) => {
                if (isEditing(record)) {
                    return (
                        <Select
                            value={editForm.status}
                            onChange={(value) => setEditForm({ ...editForm, status: value })}
                            size="small"
                            className="w-24"
                        >
                            <Option value="present">PRESENT</Option>
                            <Option value="absent">ABSENT</Option>
                            <Option value="late">LATE</Option>
                            <Option value="half_day">HALF DAY</Option>
                            <Option value="on_leave">ON LEAVE</Option>
                            <Option value="holiday">HOLIDAY</Option>
                        </Select>
                    );
                }
                let color = 'green';
                let text = status ? status.toUpperCase() : 'PRESENT';

                if (record.check_in_time) {
                    const checkIn = moment(record.check_in_time);
                    if (checkIn.hour() > 9 || (checkIn.hour() === 9 && checkIn.minute() > 15)) {
                        text = 'LATE';
                        color = 'orange';
                    }
                }

                if (status === 'absent') color = 'red';
                if (status === 'on_leave') color = 'blue';

                return <Tag color={color} style={{ fontSize: '7.5px', lineHeight: '13.5px' }}>{text}</Tag>;
            }
        },
        {
            title: 'Actions',
            key: 'actions',
            render: (_, record) => {
                if (isEditing(record)) {
                    return (
                        <div className="flex gap-2">
                            <Button
                                type="primary"
                                size="small"
                                onClick={() => saveEditing(record.id)}
                                className="bg-brand-600 hover:bg-brand-700"
                            >
                                Save
                            </Button>
                            <Button
                                size="small"
                                onClick={cancelEditing}
                            >
                                Cancel
                            </Button>
                        </div>
                    );
                }
                return (
                    <div className="flex gap-2">
                        <Button size="small" onClick={() => setDetailRecord(record)}>
                            View
                        </Button>
                        <Button
                            size="small"
                            onClick={() => startEditing(record)}
                            className="text-brand-600 border-brand-600 hover:text-brand-700 hover:border-brand-700"
                        >
                            Edit
                        </Button>
                        <Popconfirm
                            title="Delete this attendance log?"
                            description="Its camera captures and snapshots are deleted too."
                            okText="Delete"
                            okButtonProps={{ danger: true }}
                            onConfirm={() => deleteLog(record.id)}
                        >
                            <Button size="small" danger>
                                Delete
                            </Button>
                        </Popconfirm>
                    </div>
                );
            }
        }
    ];

    if (loading && logs.length === 0) {
        return (
            <div className="flex items-center justify-center py-12">
                <Loader size="large" text="Loading attendance logs..." />
            </div>
        );
    }

    return (
        <div className="space-y-3">
            {/* Filters */}
            <div className="bg-white p-3 rounded-lg shadow-sm border border-ink-200 flex flex-wrap gap-3 items-center justify-between">
                <div className="flex flex-col sm:flex-row gap-2.5 sm:gap-3 flex-1 min-w-0 sm:min-w-[21.4286rem]">
                    <Input
                        prefix={<span><LuSearch className="ah-icon" aria-hidden="true" /></span>}
                        placeholder="Search..."
                        value={searchText}
                        onChange={e => setSearchText(e.target.value)}
                        className="w-full sm:max-w-xs text-sm"
                        size="small"
                    />
                    <RangePicker
                        value={dateRange}
                        onChange={(dates) => {
                            if (!dates || !dates[0] || !dates[1]) {
                                // Clear the date range if dates are cleared
                                setDateRange(null);
                                return;
                            }
                            // Validate that start date is before or equal to end date
                            if (dates[0].isAfter(dates[1])) {
                                showError('Start date must be before or equal to end date');
                                return;
                            }
                            setDateRange(dates);
                        }}
                        size="small"
                        className="w-64"
                    />
                    <Select
                        defaultValue="all"
                        onSelect={setStatusFilter}
                        className="min-w-[8.5714rem]"
                        size="small"
                    >
                        <Option value="all">All Status</Option>
                        <Option value="late">Late Arrivals</Option>
                        <Option value="active">Currently Active</Option>
                        <Option value="absent">Absent</Option>
                        <Option value="on_leave">On Leave</Option>
                    </Select>
                </div>
                <button
                    onClick={fetchLogs}
                    className="text-brand-600 hover:text-brand-800 font-medium text-xs flex items-center gap-1"
                >
                    <LuRefreshCw className="ah-icon" aria-hidden="true" /> Refresh
                </button>
            </div>

            {/* Table */}
            <div className="ah-card">
                <div ref={tableWrap.ref} className={tableWrap.className}>
                    <Table
                    className="attendance-logs-table"
                    dataSource={logs}
                    columns={columns}
                    rowKey="id"
                    pagination={false}
                    loading={loading}
                    onChange={handleTableChange}
                    size="small"
                    onRow={(record) => ({
                        // Clicking a log shows its capture times and snapshots;
                        // clicks on its controls (and their popups) do their own thing
                        onClick: (e) => {
                            if (isEditing(record)) return;
                            if (e.target.closest('button, a, input, .ant-select, .ant-picker, .ant-popover')) return;
                            setDetailRecord(record);
                        },
                        className: 'cursor-pointer',
                    })}
                />
                </div>
                <PaginationBar
                    page={pagination.current}
                    pageSize={pagination.pageSize}
                    total={pagination.total}
                    onPageChange={(current) => setPagination((prev) => ({ ...prev, current }))}
                    onPageSizeChange={(pageSize) => setPagination((prev) => ({ ...prev, current: 1, pageSize }))}
                    pageSizeOptions={[10, 20, 50]}
                    itemLabel="attendance logs"
                />
            </div>

            <AttendanceLogDetail
                record={detailRecord}
                open={!!detailRecord}
                onClose={() => setDetailRecord(null)}
                onDeleted={fetchLogs}
            />
        </div>
    );
};

export default EmployeeAttendanceLogs;
