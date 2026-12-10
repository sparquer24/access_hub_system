import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { employeesService } from '../../services/organizationsService';
import { Users, TrendingUp, CheckCircle, Clock, Briefcase, Building2, Mail, CalendarDays, RefreshCw, Search, User, Users as LuUsers, ChevronLeft, ChevronRight } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const EmployeesList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterDepartment, setFilterDepartment] = useState('all');
  const [filterEmploymentType, setFilterEmploymentType] = useState('all');
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalItems, setTotalItems] = useState(0);
  // Overview stats
  const [overviewStats, setOverviewStats] = useState({
    totalEmployees: 0,
    activeEmployees: 0,
    inactiveEmployees: 0,
    departments: [],
    employmentTypes: {},
    newThisMonth: 0,
  });
  const [statsLoading, setStatsLoading] = useState(true);

  const fetchOverviewStats = useCallback(async () => {
    try {
      setStatsLoading(true);
      const response = await employeesService.list({
        page: 1,
        per_page: 1000,
      });

      const allEmployees = response.data.items || [];

      let active = 0, inactive = 0;
      const deptMap = {};
      const empTypeMap = {};
      const now = new Date();
      const firstDayOfMonth = new Date(now.getFullYear(), now.getMonth(), 1);
      let newThisMonth = 0;
      allEmployees.forEach(emp => {
        if (emp.is_active) active++;
        else inactive++;
        if (emp.department?.name) {
          deptMap[emp.department.name] = (deptMap[emp.department.name] || 0) + 1;
        }
        const type = emp.employment_type || 'Unspecified';
        empTypeMap[type] = (empTypeMap[type] || 0) + 1;
        if (emp.joining_date) {
          const joinDate = new Date(emp.joining_date);
          if (joinDate >= firstDayOfMonth && joinDate <= now) {
            newThisMonth++;
          }
        }
      });

      setOverviewStats({
        totalEmployees: response.data.pagination?.total_items || allEmployees.length,
        activeEmployees: active,
        inactiveEmployees: inactive,
        departments: Object.entries(deptMap).map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count),
        employmentTypes: empTypeMap,
        newThisMonth,
      });
    } catch (error) {
      console.error('Error fetching overview stats:', error);
    } finally {
      setStatsLoading(false);
    }
  }, []);

  const fetchEmployees = useCallback(async () => {
    try {
      setLoading(true);

      const params = {
        page: currentPage,
        per_page: 20,
        is_active: filterStatus === 'all' ? undefined : filterStatus === 'active'
      };

      if (searchTerm.trim()) {
        params.search = searchTerm.trim();
      }

      const response = await employeesService.list(params);

      if (response.success) {
        let filtered = response.data.items || [];

        if (filterDepartment !== 'all') {
          filtered = filtered.filter(emp => emp.department?.name === filterDepartment);
        }

        if (filterEmploymentType !== 'all') {
          filtered = filtered.filter(emp => emp.employment_type === filterEmploymentType);
        }

        setEmployees(filtered);
        setTotalPages(response.data.pagination?.total_pages || 1);
        setTotalItems(response.data.pagination?.total_items || 0);
      } else {
        throw new Error(response.message || 'Failed to fetch employees');
      }
    } catch (error) {
      console.error('Error fetching employees:', error);
      message.error('Failed to load employees');
      setEmployees([]);
    } finally {
      setLoading(false);
    }
  }, [currentPage, filterStatus, filterDepartment, filterEmploymentType, searchTerm]);

  useEffect(() => {
    fetchEmployees();
    fetchOverviewStats();
  }, [currentPage, filterStatus, filterDepartment, filterEmploymentType, fetchEmployees, fetchOverviewStats]);

  useEffect(() => {
    const timeoutId = setTimeout(() => {
      if (currentPage === 1) {
        fetchEmployees();
        fetchOverviewStats();
      } else {
        setCurrentPage(1);
      }
    }, 300);

    return () => clearTimeout(timeoutId);
  }, [searchTerm, currentPage, fetchEmployees, fetchOverviewStats]);

  const getStatusConfig = (isActive) => ({
    active: { label: 'Active', icon: CheckCircle, dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' },
    inactive: { label: 'Inactive', icon: Clock, dotColor: 'bg-orange-500', textColor: isDarkMode ? 'text-orange-400' : 'text-orange-700', bgColor: isDarkMode ? 'bg-orange-900/30' : 'bg-orange-100' },
  })[isActive ? 'active' : 'inactive'];

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className={`lg:sticky lg:top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight flex items-center gap-2">
                <Users className="w-6 h-6 text-brand-600" />
                Employees
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Manage and view all employees ({totalItems} total)
              </p>
            </div>
            <button
              onClick={() => navigate('/super-admin/dashboard')}
              className="ah-btn ah-btn-secondary ah-btn-sm"
            >
              <ChevronLeft className="w-4 h-4" />
              Back
            </button>
          </div>
        </div>
      </header>

      {/* Toolbar: Search, Filter */}
      <div className={`border-b sticky top-20 z-20 shadow-sm ${isDarkMode ? 'bg-ink-900/50 border-ink-700' : 'bg-white/50 border-ink-200'}`}>
        <div className="w-full lg:px-8 px-4 py-3">
          <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
            {/* Search */}
            <div className="relative flex-1 max-w-xl">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-ink-400" aria-hidden="true" />
              <input
                type="text"
                placeholder="Search by name or email..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className={`w-full h-11 pl-10 pr-4 rounded-xl border transition-all text-sm ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white placeholder-ink-400 focus:border-brand-500 focus:ring-2 focus:ring-brand-100'
                    : 'bg-white border-ink-200 focus:border-brand-500 focus:ring-2 focus:ring-brand-100'
                } shadow-sm`}
              />
            </div>

            {/* Filters */}
            <div className="flex flex-wrap items-center gap-2">
              {/* Status Filter */}
              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                    : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
                }`}
              >
                <option value="all">All Status</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>

              {/* Department Filter */}
              <select
                value={filterDepartment}
                onChange={(e) => setFilterDepartment(e.target.value)}
                className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                    : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
                }`}
              >
                <option value="all">All Departments</option>
                {overviewStats.departments.map((dept, idx) => (
                  <option key={idx} value={dept.name}>{dept.name}</option>
                ))}
              </select>

              {/* Employment Type Filter */}
              <select
                value={filterEmploymentType}
                onChange={(e) => setFilterEmploymentType(e.target.value)}
                className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                    : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
                }`}
              >
                <option value="all">All Types</option>
                {Object.keys(overviewStats.employmentTypes).map((type, idx) => (
                  <option key={idx} value={type}>{type.replace(/_/g, ' ')}</option>
                ))}
              </select>

              <button
                onClick={fetchEmployees}
                className="ah-btn ah-btn-secondary ah-btn-sm"
              >
                <RefreshCw className="w-4 h-4" />
                Refresh
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="w-full lg:px-8 px-4 py-6">
        {/* Overview Stats Cards */}
        <section aria-label="Employee overview" className="mb-8">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="ah-card p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="p-2.5 bg-brand-100 rounded-xl">
                  <Users className="w-5 h-5 text-brand-600" />
                </div>
              </div>
              <p className="font-display text-3xl font-bold text-ink-900 tabular">{overviewStats.totalEmployees}</p>
              <p className="text-sm text-ink-500 mt-1">Total Employees</p>
            </div>

            <div className="ah-card p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="p-2.5 bg-green-100 rounded-xl">
                  <CheckCircle className="w-5 h-5 text-green-600" />
                </div>
              </div>
              <p className="font-display text-3xl font-bold text-green-700 tabular">{overviewStats.activeEmployees}</p>
              <p className="text-sm text-ink-500 mt-1">
                {overviewStats.totalEmployees > 0
                  ? `${Math.round((overviewStats.activeEmployees / overviewStats.totalEmployees) * 100)}% of total`
                  : 'No employees'}
              </p>
            </div>

            <div className="ah-card p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="p-2.5 bg-orange-100 rounded-xl">
                  <Clock className="w-5 h-5 text-orange-600" />
                </div>
              </div>
              <p className="font-display text-3xl font-bold text-orange-700 tabular">{overviewStats.inactiveEmployees}</p>
              <p className="text-sm text-ink-500 mt-1">Inactive Employees</p>
            </div>

            <div className="ah-card p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="p-2.5 bg-iris-100 rounded-xl">
                  <TrendingUp className="w-5 h-5 text-iris-600" />
                </div>
              </div>
              <p className="font-display text-3xl font-bold text-iris-700 tabular">{overviewStats.newThisMonth}</p>
              <p className="text-sm text-ink-500 mt-1">Joined This Month</p>
            </div>
          </div>
        </section>

        {/* Department & Employment Type Breakdown */}
        <section aria-label="Breakdown" className="mb-8">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="ah-card p-5">
              <div className="flex items-center gap-2 mb-4">
                <Briefcase className="w-5 h-5 text-brand-600" />
                <h3 className="font-semibold text-ink-800">Top Departments</h3>
              </div>
              {overviewStats.departments.length > 0 ? (
                <div className="space-y-3">
                  {overviewStats.departments.slice(0, 5).map((dept, idx) => (
                    <div key={idx} className="flex items-center justify-between p-3 rounded-xl bg-ink-50/50 hover:bg-ink-100/50 transition-colors">
                      <span className="font-medium text-ink-700">{dept.name}</span>
                      <span className="px-3 py-1 bg-brand-100 text-brand-700 rounded-full text-sm font-semibold">{dept.count}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-ink-500 text-center py-4">No department data available</p>
              )}
            </div>

            <div className="ah-card p-5">
              <div className="flex items-center gap-2 mb-4">
                <Briefcase className="w-5 h-5 text-iris-600" />
                <h3 className="font-semibold text-ink-800">Employment Types</h3>
              </div>
              {Object.keys(overviewStats.employmentTypes).length > 0 ? (
                <div className="space-y-3">
                  {Object.entries(overviewStats.employmentTypes).map(([type, count], idx) => (
                    <div key={idx} className="flex items-center justify-between p-3 rounded-xl bg-ink-50/50 hover:bg-ink-100/50 transition-colors">
                      <span className="font-medium text-ink-700 capitalize">{type.replace(/_/g, ' ')}</span>
                      <span className="px-3 py-1 bg-iris-100 text-iris-700 rounded-full text-sm font-semibold">{count}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-ink-500 text-center py-4">No employment type data available</p>
              )}
            </div>
          </div>
        </section>

        {/* Employees Grid */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading employees...</p>
            </div>
          </div>
        ) : employees.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {employees.map(emp => {
              const statusConfig = getStatusConfig(emp.is_active);
              const StatusIcon = statusConfig.icon;
              return (
              <article
                key={emp.id}
                className="ah-card ah-card-hover p-5"
              >
                <div className="flex items-start justify-between mb-4">
                  <div className="text-3xl">
                    <User className="w-8 h-8 text-ink-300" />
                  </div>
                  <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${statusConfig.bgColor} ${statusConfig.textColor}`}>
                    <StatusIcon className="w-3.5 h-3.5" />
                    {statusConfig.label}
                  </span>
                </div>
                <h3 className="font-display text-lg font-bold text-ink-900 mb-3">{emp.full_name || emp.name}</h3>

                <div className="space-y-2 mb-4 text-sm text-ink-600">
                  <p className="flex items-center gap-2"><Mail className="w-4 h-4 text-ink-400 shrink-0" /> <span className="truncate">{emp.user?.email || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><Building2 className="w-4 h-4 text-ink-400 shrink-0" /> <span>{emp.department?.name || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><span className="w-4 h-4 text-ink-400 shrink-0">🆔</span> <span>{emp.employee_code || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><CalendarDays className="w-4 h-4 text-ink-400 shrink-0" /> <span>{emp.joining_date || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><Briefcase className="w-4 h-4 text-ink-400 shrink-0" /> <span className="capitalize">{emp.employment_type?.replace(/_/g, ' ') || 'N/A'}</span></p>
                  {emp.shift?.name && (
                    <p className="flex items-center gap-2"><Clock className="w-4 h-4 text-ink-400 shrink-0" /> <span>{emp.shift.name}</span></p>
                  )}
                </div>

                <button
                  onClick={() => message.info('Employee detail view coming soon')}
                  className="w-full px-4 py-2 ah-btn ah-btn-primary ah-btn-sm"
                >
                  View Details
                </button>
              </article>
              );
            })}
          </div>
        ) : (
          <div className="ah-card p-12 text-center">
            <p className="text-ink-600 text-lg">No employees found matching your filters</p>
          </div>
        )}

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex justify-center items-center gap-2 mt-8">
            <button
              onClick={() => setCurrentPage(prev => Math.max(prev - 1, 1))}
              disabled={currentPage === 1}
              className={`ah-btn ah-btn-sm ${currentPage === 1 ? 'ah-btn-secondary opacity-50 cursor-not-allowed' : 'ah-btn-secondary'}`}
            >
              <ChevronLeft className="w-4 h-4" />
              Previous
            </button>

            <div className="flex gap-1">
              {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                let pageNumber;
                if (totalPages <= 5) {
                  pageNumber = i + 1;
                } else if (currentPage <= 3) {
                  pageNumber = i + 1;
                } else if (currentPage >= totalPages - 2) {
                  pageNumber = totalPages - 4 + i;
                } else {
                  pageNumber = currentPage - 2 + i;
                }

                return (
                  <button
                    key={pageNumber}
                    onClick={() => setCurrentPage(pageNumber)}
                    className={`w-10 h-10 rounded-xl font-semibold transition-all ${
                      currentPage === pageNumber
                        ? 'bg-brand-600 text-white shadow-lg'
                        : 'bg-surface text-brand-600 hover:bg-brand-50 border border-line'
                    }`}
                  >
                    {pageNumber}
                  </button>
                );
              })}
            </div>

            <button
              onClick={() => setCurrentPage(prev => Math.min(prev + 1, totalPages))}
              disabled={currentPage === totalPages}
              className={`ah-btn ah-btn-sm ${currentPage === totalPages ? 'ah-btn-secondary opacity-50 cursor-not-allowed' : 'ah-btn-secondary'}`}
            >
              Next
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

export default EmployeesList;