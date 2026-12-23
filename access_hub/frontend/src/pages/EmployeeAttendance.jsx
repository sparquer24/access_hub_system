import { useState, useEffect, useCallback } from 'react';
import { attendanceAPI } from '../services/apiServices';
import {
  Clock,
  Calendar,
  CheckCircle,
  XCircle,
  TrendingUp,
  Download,
  ChevronLeft,
  ChevronRight,
  BarChart3,
  List,
  CalendarDays
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import EmployeeAttendanceCalendar from '../components/organizations/tabs/EmployeeAttendanceCalendar';
import StatCard from '../components/common/dashboard/StatCard';
import AttendanceCorrectionModal from '../components/attendance/AttendanceCorrectionModal';
import AttendanceCorrectionsList from '../components/attendance/AttendanceCorrectionsList';
import { useHelpPage } from '../components/help/HelpContext';
import { ClipboardList } from 'lucide-react';

function EmployeeAttendance() {
  const { user } = useAuth();
  const [attendanceHistory, setAttendanceHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [dateFilter, setDateFilter] = useState(30); // Default to last 30 days
  const [stats, setStats] = useState({
    totalDays: 0,
    presentDays: 0,
    absentDays: 0,
    totalHours: 0,
    averageHours: 0,
    attendanceRate: 0
  });
  const [viewType, setViewType] = useState('list'); // 'list' | 'calendar' | 'corrections'
  useHelpPage({ topic: 'employee.attendance', section: viewType, goSection: setViewType });
  const [correctionModalOpen, setCorrectionModalOpen] = useState(false);
  const [selectedRecordForCorrection, setSelectedRecordForCorrection] = useState(null);

  const fetchAttendanceHistory = useCallback(async () => {
    try {
      setLoading(true);

      // Calculate date range
      const endDate = new Date();
      const startDate = new Date();
      startDate.setDate(startDate.getDate() - dateFilter);

      const params = {
        page: currentPage,
        per_page: 10,
        start_date: startDate.toISOString().split('T')[0],
        end_date: endDate.toISOString().split('T')[0],
        // If user object has employee_id, use it, otherwise fallback to id
        // Using 'employee_id' filter might be redundant if backend filters by current user automatically
        // but explicit is better if supported.
      };

      const response = await attendanceAPI.list(params);

      if (response.data?.success) {
        const { items, pagination } = response.data.data;
        setAttendanceHistory(items || []);
        setTotalPages(pagination?.pages || 1);

        // Stats cover only the fetched page when the history is paginated
        const currentItems = items || [];
        const totalDays = currentItems.length;
        const presentDays = currentItems.filter(record => record.status === 'present').length;
        const absentDays = totalDays - presentDays;
        const totalHours = currentItems.reduce((sum, record) => sum + (record.work_hours || record.duration_hours || 0), 0);
        const averageHours = totalDays > 0 ? totalHours / totalDays : 0;
        const attendanceRate = totalDays > 0 ? (presentDays / totalDays) * 100 : 0;

        setStats({
          totalDays,
          presentDays,
          absentDays,
          totalHours,
          averageHours,
          attendanceRate
        });
      }
    } catch (error) {
      console.error('Error fetching attendance history:', error);
    } finally {
      setLoading(false);
    }
  }, [currentPage, dateFilter]);

  useEffect(() => {
    fetchAttendanceHistory();
  }, [fetchAttendanceHistory]);

  const formatTime = (timeString) => {
    if (!timeString) return 'N/A';
    return new Date(timeString).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  const formatDate = (dateString) => {
    if (!dateString) return 'N/A';
    return new Date(dateString).toLocaleDateString([], {
      weekday: 'short',
      year: 'numeric',
      month: 'short',
      day: 'numeric'
    });
  };

  const getStatusBadge = (status, isLate = false) => {
    if (status === 'present') {
      return (
        <div className="flex items-center space-x-2">
          <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${isLate ? 'bg-yellow-100 text-yellow-800' : 'bg-green-100 text-green-800'
            }`}>
            <CheckCircle className="w-3 h-3 mr-1" />
            {isLate ? 'Present (Late)' : 'Present'}
          </span>
        </div>
      );
    }
    return (
      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-800">
        <XCircle className="w-3 h-3 mr-1" />
        Absent
      </span>
    );
  };


  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-canvas">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-ink-600"></div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-white">
      <div className="w-full px-4 sm:px-6 lg:px-8 py-8">
        {/* Header */}
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-ink-900">My Attendance</h1>
          <p className="text-ink-600 mt-2">
            Track your attendance history and statistics
          </p>
        </div>

        {/* View Toggle */}
        <div className="flex justify-end mb-6">
          <div className="bg-brand-50 rounded-lg shadow p-1 flex items-center space-x-1">
            <button
              onClick={() => setViewType('list')}
              className={`px-4 py-2 rounded-md flex items-center text-sm font-medium transition-colors ${viewType === 'list'
                ? 'bg-ink-50 text-ink-700'
                : 'text-ink-600 hover:bg-brand-50'
                }`}
            >
              <List className="w-4 h-4 mr-2" />
              List View
            </button>
            <button
              onClick={() => setViewType('calendar')}
              className={`px-4 py-2 rounded-md flex items-center text-sm font-medium transition-colors ${viewType === 'calendar'
                ? 'bg-ink-50 text-ink-700'
                : 'text-ink-600 hover:bg-brand-50'
                }`}
            >
              <CalendarDays className="w-4 h-4 mr-2" />
              Calendar View
            </button>
            <button
              onClick={() => setViewType('corrections')}
              className={`px-4 py-2 rounded-md flex items-center text-sm font-medium transition-colors ${viewType === 'corrections'
                ? 'bg-ink-50 text-ink-700'
                : 'text-ink-600 hover:bg-brand-50'
                }`}
            >
              <ClipboardList className="w-4 h-4 mr-2" />
              Correction Requests
            </button>
          </div>
        </div>

        {viewType === 'corrections' ? (
          <AttendanceCorrectionsList
            mode="employee"
            onRequestNew={() => {
              setSelectedRecordForCorrection(null);
              setCorrectionModalOpen(true);
            }}
          />
        ) : viewType === 'calendar' ? (
          <div className="bg-brand-50 rounded-lg shadow p-6">
            <EmployeeAttendanceCalendar
              viewMode="employee"
              selectedEmployeeId={user?.employee?.id || user?.id} // Use nested employee.id
              currentEmployee={user?.employee || user} // Pass employee object if available
              organizationId={user?.organization_id}
            />
          </div>
        ) : (
          <>
            {/* Filters */}
            <div className="bg-brand-50 rounded-lg shadow mb-8">
              <div className="p-6">
                <div className="flex flex-col sm:flex-row gap-4">
                  <div className="flex-1">
                    <label className="block text-sm font-medium text-ink-700 mb-2">
                      Date Range
                    </label>
                    <div className="relative">
                      <Calendar className="absolute left-3 top-1/2 transform -translate-y-1/2 text-ink-500 h-5 w-5" />
                      <select
                        className="w-full pl-10 pr-4 py-2 border border-ink-300 rounded-lg focus:ring-ink-500 focus:border-ink-500"
                        value={dateFilter}
                        onChange={(e) => setDateFilter(parseInt(e.target.value))}
                      >
                        <option value={7}>Last 7 days</option>
                        <option value={30}>Last 30 days</option>
                        <option value={60}>Last 60 days</option>
                        <option value={90}>Last 90 days</option>
                      </select>
                    </div>
                  </div>

                  <div className="flex gap-2">
                    <button
                      onClick={() => window.print()}
                      className="px-4 py-2 bg-ink-600 text-white rounded-lg hover:bg-ink-700 flex items-center gap-2"
                    >
                      <Download className="h-4 w-4" />
                      Export
                    </button>
                  </div>
                </div>
              </div>
            </div>

            {/* Statistics Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-6 mb-8">
              <StatCard
                icon={Calendar}
                title="Total Days"
                value={stats.totalDays}
                color="blue"
              />
              <StatCard
                icon={CheckCircle}
                title="Present Days"
                value={stats.presentDays}
                color="green"
              />
              <StatCard
                icon={XCircle}
                title="Absent Days"
                value={stats.absentDays}
                color="red"
              />
              <StatCard
                icon={TrendingUp}
                title="Attendance Rate"
                value={`${Math.round(stats.attendanceRate)}%`}
                color="purple"
              />
              <StatCard
                icon={Clock}
                title="Total Hours"
                value={`${Math.round(stats.totalHours)}h`}
                color="indigo"
              />
              <StatCard
                icon={BarChart3}
                title="Avg Hours/Day"
                value={`${Math.round(stats.averageHours * 10) / 10}h`}
                color="yellow"
              />
            </div>

            {/* Attendance History Table */}
            <div className="bg-brand-50 rounded-lg shadow overflow-hidden">
              <div className="px-6 py-4 border-b border-brand-200">
                <h3 className="text-lg font-medium text-ink-900">Attendance History</h3>
              </div>

              {attendanceHistory.length === 0 ? (
                <div className="p-6 text-center">
                  <Clock className="mx-auto h-12 w-12 text-ink-500" />
                  <h3 className="mt-2 text-sm font-medium text-ink-900">No attendance records</h3>
                  <p className="mt-1 text-sm text-ink-500">No attendance data found for the selected period.</p>
                </div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-brand-200">
                      <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                        <tr>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Date
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Status
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Check In
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Check Out
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Duration
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Break Time
                          </th>
                          <th className="px-6 py-3 text-right text-xs font-medium text-ink-500 uppercase tracking-wider">
                            Actions
                          </th>
                        </tr>
                      </thead>
                      <tbody className="bg-white divide-y divide-ink-200">
                        {attendanceHistory.map((record, index) => (
                          <tr key={record.id || index} className="hover:bg-ink-50/70">
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="text-sm font-medium text-ink-900">
                                {formatDate(record.date)}
                              </div>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              {getStatusBadge(record.status, record.is_late)}
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="text-sm text-ink-900">
                                {formatTime(record.check_in_time)}
                              </div>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="text-sm text-ink-900">
                                {formatTime(record.check_out_time)}
                              </div>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="text-sm text-ink-900">
                                {record.duration_hours ? `${record.duration_hours}h` : 'N/A'}
                              </div>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="text-sm text-ink-900">
                                {record.break_duration ? `${record.break_duration}min` : '0min'}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Pagination */}
                  {totalPages > 1 && (
                    <div className="bg-white px-4 py-3 flex items-center justify-between border-t border-ink-200 sm:px-6">
                      <div className="flex-1 flex justify-between sm:hidden">
                        <button
                          onClick={() => setCurrentPage(Math.max(currentPage - 1, 1))}
                          disabled={currentPage === 1}
                          className="relative inline-flex items-center px-4 py-2 border border-brand-300 text-sm font-medium rounded-md text-brand-700 bg-white hover:bg-brand-50 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          Previous
                        </button>
                        <button
                          onClick={() => setCurrentPage(Math.min(currentPage + 1, totalPages))}
                          disabled={currentPage === totalPages}
                          className="ml-3 relative inline-flex items-center px-4 py-2 border border-brand-300 text-sm font-medium rounded-md text-brand-700 bg-white hover:bg-brand-50 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          Next
                        </button>
                      </div>
                      <div className="hidden sm:flex-1 sm:flex sm:items-center sm:justify-between">
                        <div>
                          <p className="text-sm text-ink-700">
                            Showing page <span className="font-medium">{currentPage}</span> of{' '}
                            <span className="font-medium">{totalPages}</span>
                          </p>
                        </div>
                        <div>
                          <nav className="relative z-0 inline-flex rounded-md shadow-sm -space-x-px">
                            <button
                              onClick={() => setCurrentPage(Math.max(currentPage - 1, 1))}
                              disabled={currentPage === 1}
                              className="relative inline-flex items-center px-2 py-2 rounded-l-md border border-brand-300 bg-white text-sm font-medium text-brand-600 hover:bg-brand-50 disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                              <ChevronLeft className="h-5 w-5" />
                            </button>
                            <button
                              onClick={() => setCurrentPage(Math.min(currentPage + 1, totalPages))}
                              disabled={currentPage === totalPages}
                              className="relative inline-flex items-center px-2 py-2 rounded-r-md border border-brand-300 bg-white text-sm font-medium text-brand-600 hover:bg-brand-50 disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                              <ChevronRight className="h-5 w-5" />
                            </button>
                          </nav>
                        </div>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </>
        )}
        <AttendanceCorrectionModal
          isOpen={correctionModalOpen}
          onClose={() => {
            setCorrectionModalOpen(false);
            setSelectedRecordForCorrection(null);
          }}
          record={selectedRecordForCorrection}
          onSuccess={() => {
            fetchAttendanceHistory();
          }}
        />
      </div>
    </div>
  );
}

export default EmployeeAttendance;
