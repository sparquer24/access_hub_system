import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { BarChart3, CalendarDays, DoorOpen, MapPin, RefreshCw, ChevronLeft } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const PresenceEventsList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filterStatus, setFilterStatus] = useState('all');

  useEffect(() => {
    fetchEvents();
  }, []);

  const fetchEvents = async () => {
    try {
      setLoading(true);
      // Mock data - replace with actual API call
      setEvents([
        { id: 1, visitorName: 'John Doe', date: '2024-12-22', time: '09:30 AM', location: 'Gate A', status: 'entry', reviewStatus: 'pending' },
        { id: 2, visitorName: 'Jane Smith', date: '2024-12-22', time: '10:15 AM', location: 'Main Lobby', status: 'exit', reviewStatus: 'reviewed' },
        { id: 3, visitorName: 'Unknown Person', date: '2024-12-22', time: '11:00 AM', location: 'Parking', status: 'entry', reviewStatus: 'flagged' },
      ]);
    } catch (error) {
      message.error('Failed to load events');
    } finally {
      setLoading(false);
    }
  };

  const filteredEvents = events.filter(evt => {
    const matchesFilter = filterStatus === 'all' || evt.reviewStatus === filterStatus;
    return matchesFilter;
  });

  const getStatusConfig = (reviewStatus) => {
    switch (reviewStatus) {
      case 'pending':
        return { label: 'Pending', dotColor: 'bg-amber-500', textColor: isDarkMode ? 'text-amber-400' : 'text-amber-700', bgColor: isDarkMode ? 'bg-amber-900/30' : 'bg-amber-100' };
      case 'reviewed':
        return { label: 'Reviewed', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' };
      case 'flagged':
        return { label: 'Flagged', dotColor: 'bg-red-500', textColor: isDarkMode ? 'text-red-400' : 'text-red-700', bgColor: isDarkMode ? 'bg-red-900/30' : 'bg-red-100' };
      default:
        return { label: reviewStatus, dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100' };
    }
  };

  const getStatusIcon = (status) => status === 'entry' ? '→' : '←';

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className={`lg:sticky lg:top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight flex items-center gap-2">
                <BarChart3 className="w-6 h-6 text-brand-600" />
                Presence Events
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Track and review all visitor presence events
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
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                isDarkMode
                  ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                  : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
              }`}
            >
              <option value="all">All Events</option>
              <option value="pending">Pending Review</option>
              <option value="reviewed">Reviewed</option>
              <option value="flagged">Flagged</option>
            </select>
            <button
              onClick={fetchEvents}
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
        {/* Events List */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading events...</p>
            </div>
          </div>
        ) : filteredEvents.length > 0 ? (
          <div className="space-y-4">
            {filteredEvents.map(evt => (
              <article
                key={evt.id}
                className="ah-card ah-card-hover p-5 flex flex-col md:flex-row md:items-center md:justify-between gap-4"
              >
                <div>
                  <div className="flex items-center gap-2 mb-2">
                    <h3 className="font-display text-lg font-bold text-ink-900">{evt.visitorName}</h3>
                    <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-semibold ${getStatusConfig(evt.reviewStatus).bgColor} ${getStatusConfig(evt.reviewStatus).textColor}`}>
                      {getStatusIcon(evt.status)} {getStatusConfig(evt.reviewStatus).label}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-3 text-sm text-ink-600">
                    <p className="flex items-center gap-2"><CalendarDays className="w-4 h-4 text-ink-400 shrink-0" /> <span>{evt.date}</span></p>
                    <p className="flex items-center gap-2"><span className="w-4 h-4 text-ink-400 shrink-0">⏰</span> <span>{evt.time}</span></p>
                    <p className="flex items-center gap-2"><MapPin className="w-4 h-4 text-ink-400 shrink-0" /> <span>{evt.location}</span></p>
                    <p className="flex items-center gap-2"><DoorOpen className="w-4 h-4 text-ink-400 shrink-0" /> <span className="capitalize">{evt.status}</span></p>
                  </div>
                </div>
                <button
                  onClick={() => message.info('Event detail view coming soon')}
                  className="md:w-auto ah-btn ah-btn-primary ah-btn-sm"
                >
                  Review
                </button>
              </article>
            ))}
          </div>
        ) : (
          <div className="ah-card p-12 text-center">
            <p className="text-ink-600 text-lg">No events found matching your filter</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default PresenceEventsList;