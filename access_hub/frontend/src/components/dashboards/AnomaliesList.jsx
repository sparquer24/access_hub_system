import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { CircleDot, MapPin, RefreshCw, Siren, ChevronLeft } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const AnomaliesList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [anomalies, setAnomalies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filterSeverity, setFilterSeverity] = useState('all');

  useEffect(() => {
    fetchAnomalies();
  }, []);

  const fetchAnomalies = async () => {
    try {
      setLoading(true);
      // Mock data - replace with actual API call
      setAnomalies([
        { id: 1, type: 'Unknown Face', location: 'Gate A', time: '2024-12-22 09:30 AM', severity: 'medium', status: 'pending' },
        { id: 2, type: 'Loitering', location: 'Parking', time: '2024-12-22 10:45 AM', severity: 'low', status: 'resolved' },
        { id: 3, type: 'Crowd Detection', location: 'Main Lobby', time: '2024-12-22 11:15 AM', severity: 'high', status: 'pending' },
        { id: 4, type: 'Unauthorized Access', location: 'Restricted Area', time: '2024-12-21 03:30 PM', severity: 'high', status: 'flagged' },
      ]);
    } catch (error) {
      message.error('Failed to load anomalies');
    } finally {
      setLoading(false);
    }
  };

  const filteredAnomalies = anomalies.filter(anom => {
    const matchesFilter = filterSeverity === 'all' || anom.severity === filterSeverity;
    return matchesFilter;
  });

  const getSeverityConfig = (severity) => {
    switch (severity) {
      case 'high':
        return { label: 'High', dotColor: 'bg-red-500', textColor: isDarkMode ? 'text-red-400' : 'text-red-700', bgColor: isDarkMode ? 'bg-red-900/30' : 'bg-red-100', borderColor: isDarkMode ? 'border-red-800' : 'border-red-200' };
      case 'medium':
        return { label: 'Medium', dotColor: 'bg-amber-500', textColor: isDarkMode ? 'text-amber-400' : 'text-amber-700', bgColor: isDarkMode ? 'bg-amber-900/30' : 'bg-amber-100', borderColor: isDarkMode ? 'border-amber-800' : 'border-amber-200' };
      case 'low':
        return { label: 'Low', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100', borderColor: isDarkMode ? 'border-green-800' : 'border-green-200' };
      default:
        return { label: severity, dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100', borderColor: isDarkMode ? 'border-ink-800' : 'border-ink-200' };
    }
  };

  const getStatusConfig = (status) => {
    switch (status) {
      case 'pending':
        return { label: 'Pending', dotColor: 'bg-amber-500', textColor: isDarkMode ? 'text-amber-400' : 'text-amber-700', bgColor: isDarkMode ? 'bg-amber-900/30' : 'bg-amber-100' };
      case 'resolved':
        return { label: 'Resolved', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' };
      case 'flagged':
        return { label: 'Flagged', dotColor: 'bg-red-500', textColor: isDarkMode ? 'text-red-400' : 'text-red-700', bgColor: isDarkMode ? 'bg-red-900/30' : 'bg-red-100' };
      default:
        return { label: status, dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100' };
    }
  };

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className={`lg:sticky lg:top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight flex items-center gap-2">
                <Siren className="w-6 h-6 text-brand-600" />
                Anomalies
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Monitor and respond to system anomalies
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

      {/* Toolbar: Filter */}
      <div className={`border-b sticky top-20 z-20 shadow-sm ${isDarkMode ? 'bg-ink-900/50 border-ink-700' : 'bg-white/50 border-ink-200'}`}>
        <div className="w-full lg:px-8 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={filterSeverity}
              onChange={(e) => setFilterSeverity(e.target.value)}
              className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                isDarkMode
                  ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                  : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
              }`}
            >
              <option value="all">All Severities</option>
              <option value="high">High Priority</option>
              <option value="medium">Medium Priority</option>
              <option value="low">Low Priority</option>
            </select>
            <button
              onClick={fetchAnomalies}
              className="ah-btn ah-btn-secondary ah-btn-sm"
            >
              <RefreshCw className="w-4 h-4" />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="w-full lg:px-8 px-4 py-6">
        {/* Anomalies List */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading anomalies...</p>
            </div>
          </div>
        ) : filteredAnomalies.length > 0 ? (
          <div className="space-y-4">
            {filteredAnomalies.map(anom => {
              const severityConfig = getSeverityConfig(anom.severity);
              const statusConfig = getStatusConfig(anom.status);
              return (
                <article
                  key={anom.id}
                  className={`ah-card ah-card-hover p-5 flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-l-4 ${severityConfig.borderColor}`}
                >
                  <div>
                    <div className="flex items-center gap-2 mb-2">
                      <h3 className="font-display text-lg font-bold text-ink-900">{anom.type}</h3>
                      <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-semibold ${severityConfig.bgColor} ${severityConfig.textColor}`}>
                        ● {severityConfig.label}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-3 text-sm text-ink-600">
                      <p className="flex items-center gap-2"><MapPin className="w-4 h-4 text-ink-400 shrink-0" /> <span>{anom.location}</span></p>
                      <p className="flex items-center gap-2"><span className="w-4 h-4 text-ink-400 shrink-0">⏰</span> <span>{anom.time}</span></p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 md:w-auto">
                    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${statusConfig.bgColor} ${statusConfig.textColor}`}>
                      {statusConfig.label}
                    </span>
                    <button
                      onClick={() => message.info('Anomaly detail view coming soon')}
                      className="ah-btn ah-btn-primary ah-btn-sm"
                    >
                      Review
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="ah-card p-12 text-center">
            <p className="text-ink-600 text-lg">No anomalies found matching your filter</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default AnomaliesList;