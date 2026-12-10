import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { Building2, CalendarDays, Mail, RefreshCw, Search, Settings, Smartphone, User, ChevronLeft } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const VisitorsList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [visitors, setVisitors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');

  useEffect(() => {
    fetchVisitors();
  }, []);

  const fetchVisitors = async () => {
    try {
      setLoading(true);
      // Mock data - replace with actual API call
      setVisitors([
        { id: 1, name: 'Raj Kumar', email: 'raj@example.com', phone: '+91-9876543210', company: 'Tech Corp', status: 'active', registeredDate: '2024-12-20' },
        { id: 2, name: 'Priya Singh', email: 'priya@example.com', phone: '+91-9123456789', company: 'Design Studio', status: 'active', registeredDate: '2024-12-21' },
        { id: 3, name: 'Amit Patel', email: 'amit@example.com', phone: '+91-9999999999', company: 'Consulting Inc', status: 'inactive', registeredDate: '2024-11-15' },
      ]);
    } catch (error) {
      message.error('Failed to load visitors');
    } finally {
      setLoading(false);
    }
  };

  const filteredVisitors = visitors.filter(visitor => {
    const matchesSearch = visitor.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
                         visitor.email.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesFilter = filterStatus === 'all' || visitor.status === filterStatus;
    return matchesSearch && matchesFilter;
  });

  const getStatusConfig = (status) => ({
    active: { label: 'Active', icon: '●', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' },
    inactive: { label: 'Inactive', icon: '●', dotColor: 'bg-orange-500', textColor: isDarkMode ? 'text-orange-400' : 'text-orange-700', bgColor: isDarkMode ? 'bg-orange-900/30' : 'bg-orange-100' },
  })[status] || { label: 'Unknown', icon: '●', dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100' };

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className={`lg:sticky lg:top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight flex items-center gap-2">
                <User className="w-6 h-6 text-brand-600" />
                Visitors
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Manage and track all registered visitors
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
              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                    : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
                }`}
              >
                <option value="all">All Visitors</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>

              <button
                onClick={fetchVisitors}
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
        {/* Visitors Grid */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading visitors...</p>
            </div>
          </div>
        ) : filteredVisitors.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {filteredVisitors.map(visitor => (
              <article
                key={visitor.id}
                className="ah-card ah-card-hover p-5"
              >
                <div className="flex items-start justify-between mb-4">
                  <div className="text-3xl">
                    <User className="w-8 h-8 text-ink-300" />
                  </div>
                  <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${getStatusConfig(visitor.status).bgColor} ${getStatusConfig(visitor.status).textColor}`}>
                    {getStatusConfig(visitor.status).icon} {getStatusConfig(visitor.status).label}
                  </span>
                </div>
                <h3 className="font-display text-lg font-bold text-ink-900 mb-3">{visitor.name}</h3>
                <div className="space-y-2 mb-4 text-sm text-ink-600">
                  <p className="flex items-center gap-2"><Mail className="w-4 h-4 text-ink-400 shrink-0" /> <span>{visitor.email}</span></p>
                  <p className="flex items-center gap-2"><Smartphone className="w-4 h-4 text-ink-400 shrink-0" /> <span>{visitor.phone}</span></p>
                  <p className="flex items-center gap-2"><Building2 className="w-4 h-4 text-ink-400 shrink-0" /> <span>{visitor.company}</span></p>
                  <p className="flex items-center gap-2"><CalendarDays className="w-4 h-4 text-ink-400 shrink-0" /> <span>Registered: {visitor.registeredDate}</span></p>
                </div>
                <button
                  onClick={() => message.info('Visitor detail view coming soon')}
                  className="w-full px-4 py-2 ah-btn ah-btn-primary ah-btn-sm"
                >
                  View Profile
                </button>
              </article>
            ))}
          </div>
        ) : (
          <div className="ah-card p-12 text-center">
            <p className="text-ink-600 text-lg">No visitors found</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default VisitorsList;