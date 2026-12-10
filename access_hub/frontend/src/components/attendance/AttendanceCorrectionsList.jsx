import React, { useState, useEffect, useCallback } from 'react';
import {
  Clock,
  Calendar,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Search,
  Filter,
  Plus,
  Trash2,
  User,
  MessageSquare,
  Check,
  X,
} from 'lucide-react';
import { Modal } from 'antd';
import { attendanceChangeRequestsAPI } from '../../services/employeeServices';
import { useToast } from '../../contexts/ToastContext';
import { Button } from '../ui';

const STATUS_TABS = [
  { id: 'all', label: 'All Requests' },
  { id: 'pending', label: 'Pending' },
  { id: 'approved', label: 'Approved' },
  { id: 'rejected', label: 'Rejected' },
];

const TYPE_LABELS = {
  time_correction: { label: 'Time Correction', color: 'bg-blue-50 text-blue-700 border-blue-200' },
  manual_checkin: { label: 'Missed Punch', color: 'bg-purple-50 text-purple-700 border-purple-200' },
  status_change: { label: 'Status Correction', color: 'bg-amber-50 text-amber-700 border-amber-200' },
};

const AttendanceCorrectionsList = ({ mode = 'employee', onRequestNew }) => {
  const { success, error: showError } = useToast();
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  
  // Manager review action modal state
  const [reviewModal, setReviewModal] = useState({
    isOpen: false,
    request: null,
    action: null, // 'approve' | 'reject'
    notes: '',
    loading: false,
  });

  const fetchRequests = useCallback(async () => {
    setLoading(true);
    try {
      const params = {
        page,
        per_page: 15,
        status: statusFilter,
      };

      const res = mode === 'manager'
        ? await attendanceChangeRequestsAPI.list(params)
        : await attendanceChangeRequestsAPI.getMyRequests(params);

      if (res && res.data) {
        setRequests(res.data);
        if (res.pagination) {
          setTotalPages(res.pagination.total_pages || 1);
        }
      } else {
        setRequests([]);
      }
    } catch (err) {
      console.error('Failed to load attendance correction requests', err);
      showError(err.response?.data?.message || 'Could not load requests');
    } finally {
      setLoading(false);
    }
  }, [mode, page, statusFilter, showError]);

  useEffect(() => {
    fetchRequests();
  }, [fetchRequests]);

  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to cancel this pending correction request?')) {
      return;
    }
    try {
      await attendanceChangeRequestsAPI.delete(id);
      success('Request cancelled');
      fetchRequests();
    } catch (err) {
      showError(err.response?.data?.message || 'Could not cancel request');
    }
  };

  const openReviewModal = (request, action) => {
    setReviewModal({
      isOpen: true,
      request,
      action,
      notes: action === 'approve' ? 'Approved as requested' : '',
      loading: false,
    });
  };

  const handleReviewSubmit = async () => {
    const { request, action, notes } = reviewModal;
    if (action === 'reject' && (!notes || notes.trim().length === 0)) {
      showError('Please provide a reason or note for rejection');
      return;
    }

    setReviewModal((prev) => ({ ...prev, loading: true }));
    try {
      if (action === 'approve') {
        await attendanceChangeRequestsAPI.approve(request.id, notes.trim());
        success(`Correction request for ${request.employee?.full_name || 'employee'} approved`);
      } else {
        await attendanceChangeRequestsAPI.reject(request.id, notes.trim());
        success(`Correction request for ${request.employee?.full_name || 'employee'} rejected`);
      }
      setReviewModal({ isOpen: false, request: null, action: null, notes: '', loading: false });
      fetchRequests();
    } catch (err) {
      showError(err.response?.data?.message || `Failed to ${action} request`);
      setReviewModal((prev) => ({ ...prev, loading: false }));
    }
  };

  const formatChanges = (changes = {}) => {
    const parts = [];
    if (changes.check_in_time) {
      const time = changes.check_in_time.includes('T')
        ? changes.check_in_time.split('T')[1].slice(0, 5)
        : changes.check_in_time;
      parts.push(`Check-In: ${time}`);
    }
    if (changes.check_out_time) {
      const time = changes.check_out_time.includes('T')
        ? changes.check_out_time.split('T')[1].slice(0, 5)
        : changes.check_out_time;
      parts.push(`Check-Out: ${time}`);
    }
    if (changes.status) {
      parts.push(`Status: ${changes.status}`);
    }
    return parts.join(' · ') || 'No specifics';
  };

  const filteredRequests = requests.filter((r) => {
    if (!searchTerm) return true;
    const term = searchTerm.toLowerCase();
    const empName = r.employee?.full_name?.toLowerCase() || '';
    const empCode = r.employee?.employee_code?.toLowerCase() || '';
    const reason = r.reason?.toLowerCase() || '';
    const date = r.request_date?.toLowerCase() || '';
    return empName.includes(term) || empCode.includes(term) || reason.includes(term) || date.includes(term);
  });

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <div className="ah-card p-4 sm:p-5 flex flex-col sm:flex-row gap-3 sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <div className="ah-segmented" role="tablist" aria-label="Status filters">
            {STATUS_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={statusFilter === tab.id}
                onClick={() => { setStatusFilter(tab.id); setPage(1); }}
                className={`ah-segment ${statusFilter === tab.id ? 'ah-segment-active' : 'ah-segment-idle'}`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative flex-1 sm:w-64">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-fg-muted" />
            <input
              type="text"
              placeholder="Search date, employee, reason..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="ah-input pl-9 text-sm"
            />
          </div>

          {mode === 'employee' && onRequestNew && (
            <Button icon={Plus} iconPosition="left" onClick={onRequestNew}>
              Request Correction
            </Button>
          )}
        </div>
      </div>

      {/* Table */}
      <div className="ah-card overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-fg-muted space-y-2">
            <Clock className="w-8 h-8 animate-spin mx-auto text-brand-600" />
            <p className="text-sm">Loading attendance correction requests…</p>
          </div>
        ) : filteredRequests.length === 0 ? (
          <div className="p-12 text-center text-fg-muted space-y-2">
            <Clock className="w-10 h-10 mx-auto text-fg-subtle" />
            <h4 className="text-base font-semibold text-fg">No correction requests found</h4>
            <p className="text-sm max-w-md mx-auto">
              {statusFilter !== 'all'
                ? `There are no ${statusFilter} attendance correction requests matching your filter.`
                : mode === 'employee'
                ? 'You have not submitted any attendance correction requests.'
                : 'No attendance change requests to review.'}
            </p>
            {mode === 'employee' && onRequestNew && (
              <div className="pt-2">
                <Button icon={Plus} iconPosition="left" onClick={onRequestNew}>
                  Request Correction Now
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-line">
              <thead className="bg-surface-muted">
                <tr>
                  {mode === 'manager' && (
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                      Employee
                    </th>
                  )}
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                    Date
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                    Type
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                    Requested Changes
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                    Reason
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-muted uppercase">
                    Status
                  </th>
                  <th className="px-4 py-3 text-right text-xs font-semibold text-fg-muted uppercase">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line bg-surface">
                {filteredRequests.map((req) => {
                  const typeMeta = TYPE_LABELS[req.request_type] || {
                    label: req.request_type,
                    color: 'bg-surface-muted text-fg-muted border-line',
                  };

                  return (
                    <tr key={req.id} className="hover:bg-surface-muted/50 transition-colors">
                      {mode === 'manager' && (
                        <td className="px-4 py-3.5 whitespace-nowrap">
                          <div className="flex items-center gap-2">
                            <span className="w-8 h-8 rounded-full bg-brand-50 text-brand-700 font-semibold flex items-center justify-center text-xs ring-1 ring-brand-200">
                              {(req.employee?.full_name || 'E').slice(0, 2).toUpperCase()}
                            </span>
                            <div>
                              <div className="font-semibold text-sm text-fg">
                                {req.employee?.full_name || 'Employee'}
                              </div>
                              <div className="text-xs text-fg-muted">
                                {req.employee?.employee_code} · {req.employee?.department || 'Staff'}
                              </div>
                            </div>
                          </div>
                        </td>
                      )}
                      <td className="px-4 py-3.5 whitespace-nowrap text-sm font-mono font-medium text-fg">
                        {req.request_date}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap text-xs">
                        <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full font-medium border ${typeMeta.color}`}>
                          {typeMeta.label}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-fg font-mono max-w-xs truncate">
                        {formatChanges(req.requested_changes)}
                      </td>
                      <td className="px-4 py-3.5 text-xs text-fg-muted max-w-xs truncate" title={req.reason}>
                        {req.reason}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap text-xs">
                        {req.status === 'pending' ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-medium bg-amber-50 text-amber-700 border border-amber-200">
                            <AlertCircle className="w-3 h-3" /> Pending Review
                          </span>
                        ) : req.status === 'approved' ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
                            <CheckCircle2 className="w-3 h-3" /> Approved
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-medium bg-rose-50 text-rose-700 border border-rose-200">
                            <XCircle className="w-3 h-3" /> Rejected
                          </span>
                        )}
                        {req.approval_notes && (
                          <div className="text-[0.7857rem] text-fg-subtle mt-0.5" title={req.approval_notes}>
                            Note: {req.approval_notes}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap text-right text-xs">
                        {mode === 'manager' && req.status === 'pending' ? (
                          <div className="flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => openReviewModal(req, 'approve')}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 font-medium transition-colors"
                            >
                              <Check className="w-3.5 h-3.5" /> Approve
                            </button>
                            <button
                              type="button"
                              onClick={() => openReviewModal(req, 'reject')}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 font-medium transition-colors"
                            >
                              <X className="w-3.5 h-3.5" /> Reject
                            </button>
                          </div>
                        ) : mode === 'employee' && req.status === 'pending' ? (
                          <button
                            type="button"
                            onClick={() => handleDelete(req.id)}
                            className="inline-flex items-center gap-1 text-fg-muted hover:text-rose-600 transition-colors p-1"
                            title="Cancel request"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        ) : (
                          <span className="text-fg-subtle text-xs">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {totalPages > 1 && (
          <div className="p-4 border-t border-line flex items-center justify-between text-xs text-fg-muted">
            <div>Page {page} of {totalPages}</div>
            <div className="flex gap-1">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="ah-btn ah-btn-secondary ah-btn-sm"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="ah-btn ah-btn-secondary ah-btn-sm"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Manager Review Modal */}
      <Modal
        open={reviewModal.isOpen}
        onCancel={() => setReviewModal({ isOpen: false, request: null, action: null, notes: '', loading: false })}
        footer={null}
        destroyOnClose
        title={
          <span className="inline-flex items-center gap-2 text-base font-semibold text-fg">
            {reviewModal.action === 'approve' ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-600" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-600" />
            )}
            {reviewModal.action === 'approve' ? 'Approve Attendance Correction' : 'Reject Attendance Correction'}
          </span>
        }
      >
        {reviewModal.request && (
          <div className="space-y-4 pt-2">
            <div className="rounded-xl border border-line bg-surface-muted p-3 text-xs space-y-1.5">
              <div className="font-semibold text-fg">
                {reviewModal.request.employee?.full_name} ({reviewModal.request.employee?.employee_code})
              </div>
              <div>Date: <span className="font-mono text-fg">{reviewModal.request.request_date}</span></div>
              <div>Requested changes: <span className="font-mono text-fg">{formatChanges(reviewModal.request.requested_changes)}</span></div>
              <div>Employee Reason: <span className="italic text-fg">{reviewModal.request.reason}</span></div>
            </div>

            <div>
              <label htmlFor="review-notes" className="ah-label">
                {reviewModal.action === 'approve' ? 'Approver Note (Optional)' : 'Rejection Reason (Required)'}
              </label>
              <textarea
                id="review-notes"
                rows={3}
                className="ah-input"
                placeholder={reviewModal.action === 'approve' ? 'e.g. Verified with gate camera / approved by lead' : 'e.g. Punch recorded on gate cam does not match requested time'}
                value={reviewModal.notes}
                onChange={(e) => setReviewModal((prev) => ({ ...prev, notes: e.target.value }))}
                required={reviewModal.action === 'reject'}
              />
            </div>

            <div className="flex gap-2 justify-end pt-2">
              <Button
                variant="secondary"
                onClick={() => setReviewModal({ isOpen: false, request: null, action: null, notes: '', loading: false })}
                disabled={reviewModal.loading}
              >
                Cancel
              </Button>
              <Button
                variant={reviewModal.action === 'approve' ? 'primary' : 'danger'}
                loading={reviewModal.loading}
                onClick={handleReviewSubmit}
              >
                Confirm {reviewModal.action === 'approve' ? 'Approval' : 'Rejection'}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};

export default AttendanceCorrectionsList;