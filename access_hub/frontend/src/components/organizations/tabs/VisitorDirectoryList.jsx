import React, { useCallback, useEffect, useState } from 'react';
import { Modal } from 'antd';
import { Clock, Edit3, RefreshCw, Search, Users } from 'lucide-react';
import { visitorService } from '../../../services/visitorService';
import { faceService } from '../../../services/faceService';
import { useToast } from '../../../contexts/ToastContext';
import Loader from '../../common/Loader';
import PaginationBar from '../../common/PaginationBar';
import useStickyTableHead from '../../common/useStickyTableHead';
import FaceStatusBadge from '../../common/FaceStatusBadge';
import { ANGLE_STEPS, toDataUrl } from '../../../utils/faceAngles';
import VisitorHistoryDetail from './VisitorHistoryDetail';

/**
 * Searchable Visitor Directory showing all visitors registered in an organization,
 * their face enrollment status + angle count, retry action, visit history, and Edit action.
 */
const VisitorDirectoryList = ({ organizationId, refreshTrigger = 0, onEditVisitor }) => {
  const { success, error: showError } = useToast();
  const tableWrap = useStickyTableHead();

  const [visitors, setVisitors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [total, setTotal] = useState(0);
  const [retryingId, setRetryingId] = useState(null);
  const [historyVisitor, setHistoryVisitor] = useState(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
      setSearchQuery(searchInput.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const fetchVisitors = useCallback(async (quiet = false) => {
    if (!organizationId) return;
    try {
      if (!quiet) setLoading(true);
      const response = await visitorService.getVisitorsByOrganization(organizationId, {
        page,
        limit: pageSize,
        ...(searchQuery ? { search: searchQuery } : {}),
      });
      const data = response?.data || {};
      const items = data.items || data.visitors || [];
      setVisitors(Array.isArray(items) ? items : []);
      setTotal(data.pagination?.total ?? items.length);
    } catch (err) {
      if (!quiet) {
        showError(err.response?.data?.message || 'Failed to load visitors directory');
      }
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [organizationId, page, pageSize, searchQuery, showError]);

  useEffect(() => {
    fetchVisitors();
  }, [fetchVisitors, refreshTrigger]);

  const enrollmentProcessing = visitors.some((v) => v.face_enrollment_status === 'processing');
  useEffect(() => {
    if (!enrollmentProcessing) return undefined;
    const timer = setInterval(() => fetchVisitors(true), 3000);
    return () => clearInterval(timer);
  }, [enrollmentProcessing, fetchVisitors]);

  const handleRetryEnrollment = async (visitor) => {
    setRetryingId(visitor.id);
    try {
      await faceService.retryVisitorEnrollment(visitor.id);
      success(`Registering ${visitor.name}'s face again`);
      fetchVisitors(true);
    } catch (err) {
      showError(err.response?.data?.error || 'Could not restart visitor face registration');
    } finally {
      setRetryingId(null);
    }
  };

  if (loading) {
    return <Loader fullScreen={false} text="Loading visitor profiles..." />;
  }

  return (
    <div className="space-y-4">
      <div className="ah-card">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 border-b border-ink-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Users className="w-5 h-5 text-brand-600" />
            <div>
              <h3 className="text-base font-bold text-ink-900">All Registered Visitors</h3>
              <p className="text-xs text-ink-500">
                Prefill and update visitor details, photos, and multi-angle face captures for camera recognition.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative flex-1 sm:w-64">
              <Search className="w-4 h-4 text-ink-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search name, phone, email…"
                className="w-full pl-9 pr-3 py-2 text-sm border border-line rounded-lg bg-surface text-fg focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
            </div>
            <button
              type="button"
              onClick={() => fetchVisitors()}
              className="h-9 w-9 inline-flex items-center justify-center rounded-lg border border-line bg-surface text-ink-600 hover:bg-ink-50"
              title="Refresh visitors"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>

        {visitors.length === 0 ? (
          <div className="p-12 text-center">
            <Users className="w-10 h-10 text-ink-300 mx-auto mb-2" />
            <p className="text-sm font-medium text-ink-600">
              {searchQuery ? 'No visitors match your search.' : 'No visitors registered yet.'}
            </p>
          </div>
        ) : (
          <>
            <div ref={tableWrap.ref} className={tableWrap.className}>
              <table className="w-full">
                <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                  <tr>
                    {['#', 'Visitor', 'Phone', 'Face Angles', 'Last Visit', 'Status', ''].map((h) => (
                      <th
                        key={h}
                        className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {visitors.map((visitor, index) => {
                    const photoUrl = toDataUrl(visitor.photo_base64 || visitor.visitor_image);
                    const angleCount = visitor.face_angles_count || 0;
                    return (
                      <tr key={visitor.id} className="hover:bg-ink-50/70 transition-colors">
                        <td className="px-4 py-4 text-sm text-ink-600">
                          {(page - 1) * pageSize + index + 1}
                        </td>
                        <td className="px-4 py-4">
                          <div className="flex items-center gap-3">
                            {photoUrl ? (
                              <img
                                src={photoUrl}
                                alt={visitor.name}
                                className="w-10 h-10 rounded-full object-cover border border-white shadow-sm shrink-0"
                              />
                            ) : (
                              <div className="w-10 h-10 bg-brand-600 rounded-full flex items-center justify-center text-white font-bold text-xs shrink-0">
                                {(visitor.name || 'V').slice(0, 2).toUpperCase()}
                              </div>
                            )}
                            <div>
                              <button
                                type="button"
                                onClick={() => setHistoryVisitor({ id: visitor.id, name: visitor.name })}
                                className="text-sm font-semibold text-ink-900 hover:text-brand-600 text-left"
                              >
                                {visitor.name}
                              </button>
                              <FaceStatusBadge
                                entity={visitor}
                                onRetry={handleRetryEnrollment}
                                retrying={retryingId === visitor.id}
                              />
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-4 text-sm text-ink-700">{visitor.phone || '—'}</td>
                        <td className="px-4 py-4 text-xs font-semibold text-ink-700">
                          <span className={`px-2.5 py-1 rounded-full border ${
                            angleCount > 0
                              ? 'bg-green-50 text-green-700 border-green-200'
                              : 'bg-ink-50 text-ink-500 border-ink-200'
                          }`}>
                            {angleCount} / {ANGLE_STEPS.length} angles
                          </span>
                        </td>
                        <td className="px-4 py-4 text-xs text-ink-600">
                          <div className="font-medium text-ink-800">{visitor.purpose_of_visit || '—'}</div>
                          {visitor.host_name && <div>Host: {visitor.host_name}</div>}
                        </td>
                        <td className="px-4 py-4">
                          {visitor.is_checked_in ? (
                            <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-green-50 text-green-700 border border-green-200">
                              Inside now
                            </span>
                          ) : (
                            <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-ink-100 text-ink-600">
                              Checked out
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-4 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => onEditVisitor?.(visitor)}
                              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-50 text-brand-700 hover:bg-brand-100 text-xs font-semibold transition-colors"
                              title="Edit visitor & face angles"
                            >
                              <Edit3 className="w-3.5 h-3.5" />
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => setHistoryVisitor({ id: visitor.id, name: visitor.name })}
                              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-ink-100 text-ink-700 hover:bg-ink-200 text-xs font-semibold transition-colors"
                              title="View visit history"
                            >
                              <Clock className="w-3.5 h-3.5" />
                              History
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <PaginationBar
              page={page}
              pageSize={pageSize}
              total={total}
              onPageChange={setPage}
              onPageSizeChange={(nextSize) => {
                setPageSize(nextSize);
                setPage(1);
              }}
              itemLabel="visitors"
            />
          </>
        )}
      </div>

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
            onEdit={(v) => {
              setHistoryVisitor(null);
              onEditVisitor?.(v);
            }}
          />
        )}
      </Modal>
    </div>
  );
};

export default VisitorDirectoryList;
