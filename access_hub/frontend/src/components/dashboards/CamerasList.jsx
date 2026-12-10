import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { camerasService } from '../../services/organizationsService';
import CameraLiveView from '../organizations/tabs/CameraLiveView';
import { BarChart3, MapPin, RefreshCw, Search, Settings, Video, Wifi, ChevronLeft, ChevronRight } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const CamerasList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [cameras, setCameras] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalItems, setTotalItems] = useState(0);
  const [liveCamera, setLiveCamera] = useState(null);

  const fetchCameras = useCallback(async () => {
    try {
      setLoading(true);

      const params = {
        page: currentPage,
        per_page: 20,
        status: filterStatus === 'all' ? undefined : filterStatus
      };

      if (searchTerm.trim()) {
        params.search = searchTerm.trim();
      }

      const response = await camerasService.list(params);

      if (response.success) {
        setCameras(response.data.items || []);
        setTotalPages(response.data.pagination?.total_pages || 1);
        setTotalItems(response.data.pagination?.total_items || 0);
      } else {
        throw new Error(response.message || 'Failed to fetch cameras');
      }
    } catch (error) {
      console.error('Error fetching cameras:', error);
      message.error('Failed to load cameras');
      setCameras([]);
    } finally {
      setLoading(false);
    }
  }, [currentPage, filterStatus, searchTerm]);

  useEffect(() => {
    fetchCameras();
  }, [currentPage, filterStatus, fetchCameras]);

  useEffect(() => {
    const timeoutId = setTimeout(() => {
      if (currentPage === 1) {
        fetchCameras();
      } else {
        setCurrentPage(1);
      }
    }, 300);

    return () => clearTimeout(timeoutId);
  }, [searchTerm, currentPage, fetchCameras]);

  const getStatusConfig = (status) => {
    switch (status) {
      case 'online':
        return { label: 'Online', icon: '●', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' };
      case 'offline':
        return { label: 'Offline', icon: '●', dotColor: 'bg-red-500', textColor: isDarkMode ? 'text-red-400' : 'text-red-700', bgColor: isDarkMode ? 'bg-red-900/30' : 'bg-red-100' };
      default:
        return { label: 'Unknown', icon: '●', dotColor: 'bg-yellow-500', textColor: isDarkMode ? 'text-yellow-400' : 'text-yellow-700', bgColor: isDarkMode ? 'bg-yellow-900/30' : 'bg-yellow-100' };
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
                <Video className="w-6 h-6 text-brand-600" />
                Cameras
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Monitor and manage all surveillance cameras ({totalItems} total)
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
                placeholder="Search by camera name or location..."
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
                <option value="all">All Cameras</option>
                <option value="online">Online</option>
                <option value="offline">Offline</option>
              </select>

              <button
                onClick={fetchCameras}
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
        {/* Cameras Grid */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading cameras...</p>
            </div>
          </div>
        ) : cameras.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {cameras.map(cam => (
              <article
                key={cam.id}
                className="ah-card ah-card-hover p-5"
              >
                <div className="flex items-start justify-between mb-4">
                  <div className="text-3xl">
                    <Video className="w-8 h-8 text-ink-300" />
                  </div>
                  <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${getStatusConfig(cam.status).bgColor} ${getStatusConfig(cam.status).textColor}`}>
                    {getStatusConfig(cam.status).icon} {getStatusConfig(cam.status).label}
                  </span>
                </div>
                <h3 className="font-display text-lg font-bold text-ink-900 mb-3">{cam.name}</h3>
                <div className="space-y-2 mb-4 text-sm text-ink-600">
                  <p className="flex items-center gap-2"><MapPin className="w-4 h-4 text-ink-400 shrink-0" /> <span>{cam.location?.name || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><BarChart3 className="w-4 h-4 text-ink-400 shrink-0" /> <span>{cam.resolution || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><Video className="w-4 h-4 text-ink-400 shrink-0" /> <span>{cam.camera_type || 'N/A'}</span></p>
                  <p className="flex items-center gap-2"><Wifi className="w-4 h-4 text-ink-400 shrink-0" /> <span>{cam.source_type || 'N/A'}</span></p>
                </div>
                <button
                  onClick={() => setLiveCamera(cam)}
                  className="w-full px-4 py-2 ah-btn ah-btn-primary ah-btn-sm"
                >
                  View Stream
                </button>
              </article>
            ))}
          </div>
        ) : (
          <div className="ah-card p-12 text-center">
            <p className="text-ink-600 text-lg">No cameras found</p>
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

      <CameraLiveView
        camera={liveCamera}
        open={!!liveCamera}
        onClose={() => setLiveCamera(null)}
      />
    </div>
  );
};

export default CamerasList;