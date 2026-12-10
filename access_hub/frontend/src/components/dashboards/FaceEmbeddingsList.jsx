import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { RefreshCw, Target, ChevronLeft } from 'lucide-react';
import { useTheme } from '../../contexts/ThemeContext';

const FaceEmbeddingsList = () => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [embeddings, setEmbeddings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filterQuality, setFilterQuality] = useState('all');

  useEffect(() => {
    fetchEmbeddings();
  }, []);

  const fetchEmbeddings = async () => {
    try {
      setLoading(true);
      // Mock data - replace with actual API call
      setEmbeddings([
        { id: 1, personName: 'John Doe', quality: 0.95, count: 45, lastSeen: '2024-12-22 10:30 AM', status: 'primary' },
        { id: 2, personName: 'Jane Smith', quality: 0.87, count: 32, lastSeen: '2024-12-22 09:15 AM', status: 'backup' },
        { id: 3, personName: 'Bob Johnson', quality: 0.72, count: 18, lastSeen: '2024-12-21 03:45 PM', status: 'primary' },
      ]);
    } catch (error) {
      message.error('Failed to load embeddings');
    } finally {
      setLoading(false);
    }
  };

  const filteredEmbeddings = embeddings.filter(emb => {
    if (filterQuality === 'all') return true;
    if (filterQuality === 'high') return emb.quality >= 0.85;
    if (filterQuality === 'medium') return emb.quality >= 0.70 && emb.quality < 0.85;
    if (filterQuality === 'low') return emb.quality < 0.70;
    return true;
  });

  const getQualityConfig = (quality) => {
    if (quality >= 0.85) return { label: 'High', dotColor: 'bg-green-500', textColor: isDarkMode ? 'text-green-400' : 'text-green-700', bgColor: isDarkMode ? 'bg-green-900/30' : 'bg-green-100' };
    if (quality >= 0.70) return { label: 'Medium', dotColor: 'bg-amber-500', textColor: isDarkMode ? 'text-amber-400' : 'text-amber-700', bgColor: isDarkMode ? 'bg-amber-900/30' : 'bg-amber-100' };
    return { label: 'Low', dotColor: 'bg-red-500', textColor: isDarkMode ? 'text-red-400' : 'text-red-700', bgColor: isDarkMode ? 'bg-red-900/30' : 'bg-red-100' };
  };

  const getStatusConfig = (status) => ({
    primary: { label: 'Primary', dotColor: 'bg-brand-500', textColor: isDarkMode ? 'text-brand-400' : 'text-brand-700', bgColor: isDarkMode ? 'bg-brand-900/30' : 'bg-brand-100' },
    backup: { label: 'Backup', dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100' },
  })[status] || { label: status, dotColor: 'bg-ink-500', textColor: isDarkMode ? 'text-ink-400' : 'text-ink-700', bgColor: isDarkMode ? 'bg-ink-900/30' : 'bg-ink-100' };

  return (
    <div className={`ah-scroll flex-1 min-h-0 overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-ink-50'}`}>
      {/* Page Header */}
      <header className={`lg:sticky lg:top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight flex items-center gap-2">
                <Target className="w-6 h-6 text-brand-600" />
                Face Embeddings
              </h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Manage face recognition database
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
              value={filterQuality}
              onChange={(e) => setFilterQuality(e.target.value)}
              className={`h-10 px-3.5 rounded-lg text-sm font-medium border transition-all ${
                isDarkMode
                  ? 'bg-ink-800 border-ink-600 text-white focus:border-brand-500'
                  : 'bg-white border-ink-200 text-ink-900 focus:border-brand-500'
              }`}
            >
              <option value="all">All Quality Levels</option>
              <option value="high">High Quality (0.85+)</option>
              <option value="medium">Medium Quality (0.70-0.85)</option>
              <option value="low">Low Quality (below 0.70)</option>
            </select>
            <button
              onClick={fetchEmbeddings}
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
        {/* Embeddings Grid */}
        {loading ? (
          <div className="flex justify-center items-center py-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-12 h-12 bg-brand-100 rounded-full mb-4">
                <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-brand-600"></div>
              </div>
              <p className="text-ink-600 font-semibold">Loading embeddings...</p>
            </div>
          </div>
        ) : filteredEmbeddings.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {filteredEmbeddings.map(emb => {
              const qualityConfig = getQualityConfig(emb.quality);
              const statusConfig = getStatusConfig(emb.status);
              return (
                <article
                  key={emb.id}
                  className="ah-card ah-card-hover p-5"
                >
                  <div className="flex items-start justify-between mb-4">
                    <div className="text-3xl">
                      <Target className="w-8 h-8 text-ink-300" />
                    </div>
                    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${qualityConfig.bgColor} ${qualityConfig.textColor}`}>
                      ● {qualityConfig.label}
                    </span>
                  </div>
                  <h3 className="font-display text-lg font-bold text-ink-900 mb-3">{emb.personName}</h3>
                  <div className="space-y-2 mb-4 text-sm text-ink-600">
                    <div className="flex items-center gap-2">
                      <span className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-full text-[0.7857rem] font-semibold ${statusConfig.bgColor} ${statusConfig.textColor}`}>
                        {statusConfig.label}
                      </span>
                    </div>
                    <p className="flex items-center gap-2"><span className="w-4 h-4 text-ink-400 shrink-0">👁</span> <span>{emb.count} sightings</span></p>
                    <p className="flex items-center gap-2"><span className="w-4 h-4 text-ink-400 shrink-0">⏰</span> <span>Last seen: {emb.lastSeen}</span></p>
                    <div className="w-full bg-ink-100 rounded-full h-2 mt-2">
                      <div
                        className={`h-full rounded-full transition-all ${
                          emb.quality >= 0.85 ? 'bg-green-500' : emb.quality >= 0.70 ? 'bg-amber-500' : 'bg-red-500'
                        }`}
                        style={{ width: `${emb.quality * 100}%` }}
                      />
                    </div>
                    <p className="text-xs text-ink-500">Quality: {(emb.quality * 100).toFixed(0)}%</p>
                  </div>
                  <button
                    onClick={() => message.info('Embedding detail view coming soon')}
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
            <p className="text-ink-600 text-lg">No embeddings found matching your filter</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default FaceEmbeddingsList;
