import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import { organizationsService } from '../../services/organizationsService';
import Loader from '../common/Loader';
import { useTheme } from '../../contexts/ThemeContext';
import { Building2, Plus, Search, Edit2, Trash2, Eye, CheckCircle, XCircle } from 'lucide-react';

/**
 * OrganizationList - Improved version with better UX for non-technical users
 * - Card-based layout as default (more visual)
 * - Clearer empty states with guided next steps
 * - Plain language throughout
 * - Better visual hierarchy
 * - Keyboard accessible
 */
const OrganizationList = ({ showCreateButton = true, basePath = '/super-admin/organizations' }) => {
  const navigate = useNavigate();
  const { isDarkMode } = useTheme();
  const [organizations, setOrganizations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [viewMode, setViewMode] = useState('cards'); // 'cards' or 'table'

  useEffect(() => {
    fetchOrganizations();
  }, []);

  const fetchOrganizations = async () => {
    try {
      setLoading(true);
      const response = await organizationsService.list();
      setOrganizations(response.data?.items || []);
    } catch (error) {
      console.error('Error fetching organizations:', error);
      message.error(error.response?.data?.message || 'Failed to load organizations');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateOrganization = () => {
    navigate(`${basePath}/create`);
  };

  const handleViewOrganization = (orgId) => {
    navigate(`${basePath}/${orgId}`);
  };

  const handleEditOrganization = (e, orgId) => {
    e.stopPropagation();
    navigate(`${basePath}/${orgId}/edit`);
  };

  const handleDeleteOrganization = async (e, orgId, orgName) => {
    e.stopPropagation();
    if (!window.confirm(`Are you sure you want to remove "${orgName}"? This cannot be undone.`)) {
      return;
    }
    try {
      await organizationsService.delete(orgId, false);
      message.success('Organization removed');
      fetchOrganizations();
    } catch (error) {
      console.error('Error deleting organization:', error);
      message.error(error.response?.data?.message || 'Failed to remove organization');
    }
  };

  const filteredOrganizations = useMemo(() => {
    return organizations.filter(org => {
      const matchesSearch = org.name?.toLowerCase().includes(searchTerm.toLowerCase()) ||
        org.code?.toLowerCase().includes(searchTerm.toLowerCase());
      const matchesStatus = filterStatus === 'all' ||
        (filterStatus === 'active' && org.is_active) ||
        (filterStatus === 'inactive' && !org.is_active);
      return matchesSearch && matchesStatus;
    });
  }, [organizations, searchTerm, filterStatus]);

  const activeCount = organizations.filter(o => o.is_active).length;
  const inactiveCount = organizations.filter(o => !o.is_active).length;

  if (loading) {
    return (
      <div className={`flex flex-col items-center justify-center min-h-[28.5714rem] w-full rounded-2xl ${isDarkMode ? 'bg-canvas' : 'bg-canvas'}`}>
        <Loader size="large" text="Loading organizations..." />
      </div>
    );
  }

  const getStatusConfig = (isActive) => ({
    active: {
      label: 'Active',
      Icon: CheckCircle,
      bg: isDarkMode ? 'bg-green-900/30' : 'bg-green-100',
      text: isDarkMode ? 'text-green-400' : 'text-green-700',
      border: isDarkMode ? 'border-green-800' : 'border-green-200',
    },
    inactive: {
      label: 'Inactive',
      Icon: XCircle,
      bg: isDarkMode ? 'bg-orange-900/30' : 'bg-orange-100',
      text: isDarkMode ? 'text-orange-400' : 'text-orange-700',
      border: isDarkMode ? 'border-orange-800' : 'border-orange-200',
    },
  })[isActive ? 'active' : 'inactive'];

  return (
    <div className={`min-h-full h-screen overflow-y-auto ${isDarkMode ? 'bg-canvas' : 'bg-canvas'}`}>
      {/* Page Header */}
      <div className={`sticky top-0 z-30 border-b shadow-sm ${isDarkMode ? 'bg-ink-900/90 border-ink-700' : 'bg-white border-ink-200/60'}`}>
        <div className="w-full lg:px-8 px-4 py-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="font-display text-xl font-bold text-ink-900 leading-tight">Organizations</h1>
              <p className={`mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                Manage all organizations in the system. {organizations.length} organization{organizations.length !== 1 ? 's' : ''} total.
              </p>
            </div>
            {showCreateButton && (
              <button
                data-help-target="organizations.add"
                className="inline-flex items-center gap-2 px-5 py-2.5 bg-brand-600 text-white font-semibold rounded-xl hover:shadow-lg hover:shadow-brand-400/30 transition-all duration-300"
                onClick={handleCreateOrganization}
              >
                <Plus className="w-5 h-5" />
                Add Organization
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Toolbar: Search, Filter, View Toggle */}
      <div className={`border-b sticky top-20 z-20 shadow-sm ${isDarkMode ? 'bg-ink-900/50 border-ink-700' : 'bg-white/50 border-ink-200'}`}>
        <div className="w-full lg:px-8 px-4 py-3">
          <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
            {/* Search */}
            <div className="relative flex-1 max-w-xl">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-ink-400" aria-hidden="true" />
              <input
                type="text"
                placeholder="Search by name or code..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className={`w-full h-11 pl-10 pr-4 rounded-xl border transition-all text-sm ${
                  isDarkMode
                    ? 'bg-ink-800 border-ink-600 text-white placeholder-ink-400 focus:border-brand-500 focus:ring-2 focus:ring-brand-100'
                    : 'bg-white border-ink-200 focus:border-brand-500 focus:ring-2 focus:ring-brand-100'
                } shadow-sm`}
              />
            </div>

            {/* Filters & View Toggle */}
            <div className="flex flex-wrap items-center gap-2">
              {/* Status Filter */}
              <div className="flex items-center gap-1.5 bg-surface border border-line rounded-xl p-1">
                {['all', 'active', 'inactive'].map((status) => {
                  const count = status === 'all' ? organizations.length : status === 'active' ? activeCount : inactiveCount;
                  const config = status === 'active' ? { bg: 'bg-green-600', text: 'text-white', border: 'border-green-600' } :
                                 status === 'inactive' ? { bg: 'bg-orange-500', text: 'text-white', border: 'border-orange-500' } :
                                 { bg: 'bg-brand-600', text: 'text-white', border: 'border-brand-600' };
                  const isActive = filterStatus === status;
                  return (
                    <button
                      key={status}
                      onClick={() => setFilterStatus(status)}
                      className={`h-10 px-3.5 rounded-lg text-sm font-semibold transition-all duration-300 flex items-center gap-1.5 ${
                        isActive
                          ? `${config.bg} ${config.text} shadow-lg ${config.border}`
                          : `${isDarkMode ? 'text-ink-300 hover:text-white' : 'text-ink-700 hover:text-ink-900'} hover:bg-ink-100`
                      }`}
                    >
                      {status === 'all' ? (
                        <>
                          <Building2 className="w-4 h-4" />
                          All
                        </>
                      ) : status === 'active' ? (
                        <>
                          <CheckCircle className="w-4 h-4" />
                          Active
                        </>
                      ) : (
                        <>
                          <XCircle className="w-4 h-4" />
                          Inactive
                        </>
                      )}
                      <span className={`rounded-full px-2 py-0.5 text-[0.7857rem] font-bold ${isActive ? 'bg-white/30' : isDarkMode ? 'bg-ink-700' : 'bg-ink-100'}`}>
                        {count}
                      </span>
                    </button>
                  );
                })}
              </div>

              {/* View Toggle */}
              <div className="flex items-center gap-1 bg-surface border border-line rounded-xl p-1">
                <button
                  onClick={() => setViewMode('cards')}
                  className={`h-10 px-3.5 rounded-lg text-sm font-semibold transition-all ${
                    viewMode === 'cards'
                      ? 'bg-brand-600 text-white shadow-lg'
                      : `${isDarkMode ? 'text-ink-300 hover:text-white' : 'text-ink-700 hover:text-ink-900'} hover:bg-ink-100`
                  }`}
                  aria-label="Card view"
                >
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2V6zM14 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2V6zM4 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2v-2zM14 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2v-2z" /></svg>
                </button>
                <button
                  onClick={() => setViewMode('table')}
                  className={`h-10 px-3.5 rounded-lg text-sm font-semibold transition-all ${
                    viewMode === 'table'
                      ? 'bg-brand-600 text-white shadow-lg'
                      : `${isDarkMode ? 'text-ink-300 hover:text-white' : 'text-ink-700 hover:text-ink-900'} hover:bg-ink-100`
                  }`}
                  aria-label="Table view"
                >
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 10h18M3 14h18m-9-4v8m-7 0h14a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" /></svg>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Results Count */}
      <div className="w-full lg:px-8 px-4 py-3 border-b border-ink-200/50">
        <p className={`text-sm ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
          Showing <strong>{filteredOrganizations.length}</strong> of <strong>{organizations.length}</strong> organization{organizations.length !== 1 ? 's' : ''}
          {searchTerm && <span> matching &ldquo;{searchTerm}&rdquo;</span>}
        </p>
      </div>

      {/* Empty State */}
      {filteredOrganizations.length === 0 && (
        <div className="flex-1 flex items-center justify-center px-4">
          <div className="text-center max-w-md">
            <div className={`mx-auto mb-6 w-20 h-20 rounded-2xl flex items-center justify-center ${isDarkMode ? 'bg-ink-800 border border-ink-700' : 'bg-ink-100 border border-ink-200'}`}>
              <Building2 className="w-10 h-10 text-brand-600" />
            </div>
            <h2 className={`text-2xl font-bold mb-3 ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>
              {searchTerm || filterStatus !== 'all' ? 'No matching organizations' : 'No organizations yet'}
            </h2>
            <p className={`text-lg mb-8 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
              {searchTerm || filterStatus !== 'all'
                ? 'Try adjusting your search or filters to find what you&rsquo;re looking for.'
                : 'Get started by adding your first organization. You&rsquo;ll set up the name, contact details, and choose which features you need.'}
            </p>
            {!searchTerm && filterStatus === 'all' && showCreateButton && (
              <button
                className="inline-flex items-center gap-2 px-8 py-4 bg-brand-600 text-white font-bold rounded-xl hover:shadow-lg hover:-translate-y-0.5 transition-all duration-300 text-lg"
                onClick={handleCreateOrganization}
              >
                <Plus className="w-6 h-6" />
                Add Your First Organization
              </button>
            )}
          </div>
        </div>
      )}

      {/* Card View */}
      {filteredOrganizations.length > 0 && viewMode === 'cards' && (
        <div className="w-full lg:px-8 px-4 py-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {filteredOrganizations.map((org, index) => (
              <article
                key={org.id}
                className={`ah-card ah-card-hover cursor-pointer relative overflow-hidden ${isDarkMode ? 'bg-ink-800 border-ink-700' : ''}`}
                onClick={() => handleViewOrganization(org.id)}
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    handleViewOrganization(org.id);
                  }
                }}
              >
                {/* Status indicator bar at top */}
                <div className={`absolute top-0 left-0 right-0 h-1 ${org.is_active ? 'bg-green-500' : 'bg-orange-500'}`} />

                <div className="p-5">
                  {/* Header: Avatar + Status */}
                  <div className="flex items-start justify-between gap-3 mb-4">
                    <div className={`flex-shrink-0 w-12 h-12 rounded-xl flex items-center justify-center font-bold text-xl ${isDarkMode ? 'bg-brand-900/50 text-brand-400' : 'bg-brand-100 text-brand-600'}`}>
                      {org.name?.charAt(0).toUpperCase() || '?'}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {(() => {
                        const cfg = getStatusConfig(org.is_active);
                        return (
                          <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.7857rem] font-semibold ${cfg.bg} ${cfg.text} ${cfg.border}`}>
                            <cfg.Icon className="w-3.5 h-3.5" />
                            {cfg.label}
                          </span>
                        );
                      })()}
                    </div>
                  </div>

                  {/* Name & Code */}
                  <div className="mb-4">
                    <h3 className={`font-display text-lg font-bold truncate ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>{org.name}</h3>
                    {org.code && (
                      <p className={`text-sm font-mono mt-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                        Code: <span className="font-semibold">{org.code}</span>
                      </p>
                    )}
                  </div>

                  {/* Quick Stats */}
                  <div className="grid grid-cols-3 gap-2 sm:gap-3 mb-4 p-2.5 sm:p-3 rounded-xl bg-surface-muted border border-line">
                    <div className="min-w-0 text-center">
                      <p className="font-display text-lg sm:text-xl font-bold text-brand-600">{org.cameras_count || 0}</p>
                      <p className="truncate text-[0.7143rem] sm:text-[0.7857rem] text-fg-subtle uppercase tracking-wide">Cameras</p>
                    </div>
                    <div className="min-w-0 text-center border-x border-line px-1">
                      <p className="font-display text-lg sm:text-xl font-bold text-brand-600">{org.locations_count || 0}</p>
                      <p className="truncate text-[0.7143rem] sm:text-[0.7857rem] text-fg-subtle uppercase tracking-wide">Locations</p>
                    </div>
                    <div className="min-w-0 text-center">
                      <p className="font-display text-lg sm:text-xl font-bold text-brand-600">{org.employees_count || 0}</p>
                      <p className="truncate text-[0.7143rem] sm:text-[0.7857rem] text-fg-subtle uppercase tracking-wide">Employees</p>
                    </div>
                  </div>

                  {/* Quick Actions */}
                  <div className="flex items-center justify-between pt-3 border-t border-line">
                    <button
                      onClick={(e) => handleViewOrganization(org.id)}
                      className="flex-1 text-center py-2 text-sm font-semibold text-brand-600 hover:text-brand-700 hover:bg-brand-50 rounded-lg transition-colors"
                    >
                      Open
                    </button>
                    <button
                      onClick={(e) => handleEditOrganization(e, org.id)}
                      className="flex-1 text-center py-2 text-sm font-semibold text-ink-600 hover:text-ink-900 hover:bg-ink-100 rounded-lg transition-colors mx-1"
                    >
                      Edit
                    </button>
                    <button
                      onClick={(e) => handleDeleteOrganization(e, org.id, org.name)}
                      className="flex-1 text-center py-2 text-sm font-semibold text-red-600 hover:text-red-700 hover:bg-red-50 rounded-lg transition-colors"
                    >
                      Remove
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}

      {/* Table View */}
      {filteredOrganizations.length > 0 && viewMode === 'table' && (
        <div className="w-full lg:px-8 px-4 py-4">
          <div className={`rounded-xl border shadow-sm overflow-hidden ${isDarkMode ? 'bg-ink-800 border-ink-700' : 'bg-white border-ink-200'}`}>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-ink-200" role="grid">
                <thead className={isDarkMode ? 'bg-ink-700' : 'bg-ink-50'}>
                  <tr>
                    <th scope="col" className={`px-6 py-4 text-left text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Organization</th>
                    <th scope="col" className={`px-6 py-4 text-left text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Code</th>
                    <th scope="col" className={`px-6 py-4 text-center text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Status</th>
                    <th scope="col" className={`px-6 py-4 text-center text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Cameras</th>
                    <th scope="col" className={`px-6 py-4 text-center text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Locations</th>
                    <th scope="col" className={`px-6 py-4 text-center text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Employees</th>
                    <th scope="col" className={`px-6 py-4 text-left text-xs font-bold uppercase tracking-wider ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Actions</th>
                  </tr>
                </thead>
                <tbody className={`divide-y divide-ink-200 ${isDarkMode ? 'bg-ink-800' : 'bg-white'}`}>
                  {filteredOrganizations.map((org, index) => (
                    <tr
                      key={org.id}
                      className={`transition-colors ${isDarkMode ? 'hover:bg-ink-700' : 'hover:bg-ink-50'}`}
                      onClick={() => handleViewOrganization(org.id)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          handleViewOrganization(org.id);
                        }
                      }}
                    >
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className={`flex-shrink-0 h-10 w-10 rounded-xl flex items-center justify-center font-bold text-lg ${isDarkMode ? 'bg-brand-900/50 text-brand-400' : 'bg-brand-100 text-brand-600'}`}>
                            {org.name?.charAt(0).toUpperCase() || '?'}
                          </div>
                          <div>
                            <div className={`font-semibold ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>{org.name}</div>
                            {org.address && <div className={`text-xs truncate max-w-xs ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>{org.address}</div>}
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span className={`px-2 py-1 rounded text-xs font-mono font-bold ${isDarkMode ? 'bg-ink-700 text-ink-500' : 'bg-ink-100 text-ink-600'}`}>
                          {org.code || 'N/A'}
                        </span>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-center">
                        {(() => {
                          const cfg = getStatusConfig(org.is_active);
                          return (
                            <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${cfg.bg} ${cfg.text} ${cfg.border}`}>
                              <cfg.Icon className="w-3.5 h-3.5" />
                              {cfg.label}
                            </span>
                          );
                        })()}
                      </td>
                      <td className={`px-6 py-4 whitespace-nowrap text-center text-sm font-semibold ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                        {org.cameras_count || 0}
                      </td>
                      <td className={`px-6 py-4 whitespace-nowrap text-center text-sm font-semibold ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                        {org.locations_count || 0}
                      </td>
                      <td className={`px-6 py-4 whitespace-nowrap text-center text-sm font-semibold ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                        {org.employees_count || 0}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm font-medium">
                        <div className="flex items-center gap-2">
                          <button
                            onClick={(e) => handleViewOrganization(org.id)}
                            className={`font-semibold hover:underline ${isDarkMode ? 'text-brand-400 hover:text-brand-300' : 'text-brand-600 hover:text-brand-900'}`}
                          >
                            <Eye className="w-4 h-4 inline-block mr-1" /> View
                          </button>
                          <button
                            onClick={(e) => handleEditOrganization(e, org.id)}
                            className={`font-semibold hover:underline ${isDarkMode ? 'text-ink-400 hover:text-ink-300' : 'text-ink-600 hover:text-ink-900'}`}
                          >
                            <Edit2 className="w-4 h-4 inline-block mr-1" /> Edit
                          </button>
                          <button
                            onClick={(e) => handleDeleteOrganization(e, org.id, org.name)}
                            className={`font-semibold hover:underline ${isDarkMode ? 'text-red-400 hover:text-red-300' : 'text-red-600 hover:text-red-900'}`}
                          >
                            <Trash2 className="w-4 h-4 inline-block mr-1" /> Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default OrganizationList;