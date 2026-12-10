import React, { useState, useEffect, useCallback } from 'react';
import { Edit3, LogOut, Users, MapPin } from 'lucide-react';
import { Modal } from 'antd';
import { visitorService } from '../../../services/visitorService';
import { socketService } from '../../../services/socketService';
import Loader from '../../common/Loader';
import VisitorHistoryDetail from './VisitorHistoryDetail';
import FloorLogs from './FloorLogs';
import { useToast } from '../../../contexts/ToastContext';

import './VisitorLogsList.css';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';

/**
 * Visitor Management lists: currently checked-in visitors, and the floor log
 * (the unified log of employees, visitors and unrecognised people — see FloorLogs).
 */
const VisitorLogsList = ({ organizationId, refreshTrigger, selectedTabKey = 'logs', showTabs = true, modules, onOpenEntryLog, onEditVisitor }) => {
  const { success, error: showError } = useToast();
  const [activeVisitors, setActiveVisitors] = useState([]);
  const { page, setPage, pageSize, setPageSize, total: visitorTotal, offset, pageItems: pagedVisitors } = usePagination(activeVisitors, { initialPageSize: 25 });
  const tableWrap = useStickyTableHead();
  const [loading, setLoading] = useState(true);
  const [selectedTab, setSelectedTab] = useState(selectedTabKey);
  const [checkingOutId, setCheckingOutId] = useState(null);
  // Visitor whose full visit history is open: { id, name }
  const [historyVisitor, setHistoryVisitor] = useState(null);

  // The name opens the visitor's history; unrecognised faces have no visitor record
  const visitorName = (visitorId, name) => {
    if (!visitorId || visitorId === 'unknown') return name || '—';
    return (
      <button
        type="button"
        onClick={() => setHistoryVisitor({ id: visitorId, name })}
        className="font-semibold text-ink-900 hover:text-brand-600 hover:underline text-left"
        title="View visit history"
      >
        {name || '—'}
      </button>
    );
  };

  const fetchActiveVisitors = useCallback(async ({ silent = false } = {}) => {
    try {
      if (!silent) setLoading(true);
      const response = await visitorService.getActiveVisitors(organizationId);
      if (response.success) {
        setActiveVisitors(response.data || []);
      }
    } catch (error) {
      console.error('Error loading active visitors:', error);
      showError('Failed to load active visitors');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    if (selectedTab === 'active') fetchActiveVisitors();
  }, [organizationId, refreshTrigger, selectedTab, fetchActiveVisitors]);

  // Check-ins / check-outs elsewhere (reception, kiosk, passes) update the list
  useEffect(() => {
    if (!organizationId || selectedTab !== 'active') return undefined;
    socketService.ensureOrganization(organizationId);
    const onMovement = (payload) => {
      if (payload?.person_type !== 'visitor') return;
      if (payload.direction === 'ENTRY' || payload.direction === 'EXIT') fetchActiveVisitors({ silent: true });
    };
    socketService.on('floor_log', onMovement);
    return () => socketService.off('floor_log', onMovement);
  }, [organizationId, selectedTab, fetchActiveVisitors]);

  useEffect(() => {
    setSelectedTab(selectedTabKey);
  }, [selectedTabKey]);

  const formatDateTime = (dateString) => {
    if (!dateString) return 'N/A';
    // Visit times are UTC without a zone marker
    const iso = /[zZ]|[+-]\d\d:\d\d$/.test(dateString) ? dateString : `${dateString}Z`;
    return new Date(iso).toLocaleString('en-IN', {
      year: 'numeric', month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit',
    });
  };

  const formatFloorLabel = (value) => {
    if (!value) return '—';
    return String(value).replace(/\s+/g, ' ').trim();
  };

  const handleCheckout = async (visitor) => {
    const historyId = visitor.history_id || visitor.id;
    setCheckingOutId(historyId);
    try {
      const response = await visitorService.checkOutVisitorNew(organizationId, historyId);
      if (response.success) {
        success('Visitor checked out successfully');
        fetchActiveVisitors();
      } else {
        showError(response.message || 'Failed to check out visitor');
      }
    } catch (error) {
      showError(error.response?.data?.message || 'Failed to check out visitor');
    } finally {
      setCheckingOutId(null);
    }
  };

  return (
    <div className="space-y-6">
      {showTabs && (
        <div className="flex bg-ink-100 p-1 rounded-lg w-fit">
          {[
            { key: 'active', label: 'Inside Now', icon: Users },
            { key: 'logs', label: 'Visit History', icon: MapPin },
          ].map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              type="button"
              onClick={() => setSelectedTab(key)}
              className={`px-5 py-2.5 font-semibold rounded-md transition-all duration-300 text-sm ${selectedTab === key
                ? 'bg-white text-brand-600 shadow-md'
                : 'text-ink-600 hover:text-ink-900'
                }`}
            >
              <Icon className="w-4 h-4" /> {label}
            </button>
          ))}
        </div>
      )}

      {/* ===== ACTIVE VISITORS TAB ===== */}
      {selectedTab === 'active' && (
        <div className="ah-card">
          {loading ? (
            <div className="flex justify-center items-center py-12"><Loader size="large" /></div>
          ) : activeVisitors.length === 0 ? (
            <div className="text-center py-12">
              <Users className="w-12 h-12 text-ink-300 mx-auto mb-3" />
              <p className="text-ink-600 font-semibold text-lg">No visitors inside right now</p>
              <p className="text-ink-500 text-sm mt-1">Everyone has checked out.</p>
            </div>
          ) : (
            <>
            <div ref={tableWrap.ref} className={tableWrap.className}>
              <table className="w-full">
                <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                  <tr>
                    {['#', 'Name', 'Phone', 'Type', 'Reason', 'Going to', 'Arrived', 'Meeting', ''].map((h) => (
                      <th key={h} className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {pagedVisitors.map((visitor, index) => (
                    <tr key={visitor.history_id || visitor.id} className="hover:bg-ink-50/70 transition-colors">
                      <td className="px-4 py-4 text-sm font-medium text-ink-700">{offset + index + 1}</td>
                      <td className="px-4 py-4 text-sm font-semibold text-ink-900">{visitorName(visitor.visitor_id, visitor.name)}</td>
                      <td className="px-4 py-4 text-sm text-ink-700">{visitor.phone}</td>
                      <td className="px-4 py-4">
                        <span className="px-3 py-1 bg-ink-100 text-ink-700 rounded-full text-xs font-semibold capitalize">
                          {(visitor.visitor_type || 'guest').replaceAll('_', ' ')}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-sm text-ink-700">{visitor.purpose_of_visit || '—'}</td>
                      <td className="px-4 py-4">
                        <span className="px-3 py-1 bg-iris-100 text-iris-700 rounded-full text-xs font-semibold">
                          {formatFloorLabel(visitor.allowed_floor)}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-sm text-ink-700">{formatDateTime(visitor.check_in_time)}</td>
                      <td className="px-4 py-4 text-sm text-ink-700">{visitor.host_name || '—'}</td>
                      <td className="px-4 py-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-2">
                          {typeof onEditVisitor === 'function' && (visitor.visitor_id || visitor.id) && (
                            <button
                              type="button"
                              onClick={() => onEditVisitor(visitor)}
                              className="inline-flex items-center gap-1 px-3 py-1.5 bg-brand-50 text-brand-700 rounded-lg hover:bg-brand-100 transition-all text-xs font-semibold"
                              title="Edit visitor & face angles"
                            >
                              <Edit3 className="w-3.5 h-3.5" />
                              Edit
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleCheckout(visitor)}
                            disabled={checkingOutId === (visitor.history_id || visitor.id)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-red-50 text-red-600 rounded-lg hover:bg-red-100 transition-all text-xs font-semibold disabled:opacity-50"
                            title="Check Out"
                          >
                            {checkingOutId === (visitor.history_id || visitor.id) ? (
                              <>
                                <span className="inline-block w-3.5 h-3.5 border-2 border-red-600 border-t-transparent rounded-full animate-spin" />
                                ...
                              </>
                            ) : (
                              <>
                                <LogOut className="w-4 h-4" />
                                Check Out
                              </>
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <PaginationBar page={page} pageSize={pageSize} total={visitorTotal} onPageChange={setPage} onPageSizeChange={setPageSize} itemLabel="visitors" />
            </>
          )}
        </div>
      )}

      {/* ===== FLOOR LOGS TAB (unified) ===== */}
      {selectedTab === 'logs' && (
        <div className="space-y-3">
          {typeof onOpenEntryLog === 'function' && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface-muted px-4 py-2.5 text-sm text-fg-muted">
              <span>You are looking at visitors only. The Entry Log shows everyone: employees, visitors and unknown people.</span>
              <button type="button" onClick={onOpenEntryLog} className="ah-btn ah-btn-secondary ah-btn-sm">Open the full Entry Log</button>
            </div>
          )}
          <FloorLogs organizationId={organizationId} modules={modules} defaultPersonType="visitor" key={refreshTrigger} />
        </div>
      )}

      <Modal
        open={!!historyVisitor}
        onCancel={() => setHistoryVisitor(null)}
        footer={null}
        width={645}
        destroyOnClose
        title={historyVisitor?.name ? `Visit history · ${historyVisitor.name}` : 'Visit history'}
      >
        {historyVisitor && (
          <VisitorHistoryDetail
            organizationId={organizationId}
            visitorId={historyVisitor.id}
            visitorName={historyVisitor.name}
            onClose={() => setHistoryVisitor(null)}
            onEdit={
              typeof onEditVisitor === 'function'
                ? (v) => {
                    setHistoryVisitor(null);
                    onEditVisitor(v);
                  }
                : undefined
            }
          />
        )}
      </Modal>
    </div>
  );
};

export default VisitorLogsList;
