import { useState, useEffect, useCallback } from 'react';
import {
  Calendar,
  CheckCircle,
  XCircle,
  AlertCircle,
  Eye,
  Search,
  Filter
} from 'lucide-react';
import { authService } from '../services/authService';
import { API_BASE } from '../services/api';
import AttendanceCorrectionsList from '../components/attendance/AttendanceCorrectionsList';
import { useHelpPage } from '../components/help/HelpContext';

function ManagerLeaves() {
  const [leaveRequests, setLeaveRequests] = useState([]);
  const [filteredRequests, setFilteredRequests] = useState([]);
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [selectedRequest, setSelectedRequest] = useState(null);
  const [showModal, setShowModal] = useState(false);
  const [activeTab, setActiveTab] = useState('leaves'); // 'leaves' | 'attendance_corrections'
  useHelpPage({ topic: 'manager.leaves', section: activeTab, goSection: setActiveTab });

  const fetchLeaveRequests = async () => {
    try {
      const token = authService.getAccessToken();
      if (!token) {
        setLoading(false);
        return;
      }

      const response = await fetch(`${API_BASE}/api/v2/manager/leaves/pending?status=all`, {
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      });

      if (response.ok) {
        const result = await response.json();
        if (result.status === 'success') {
          // Transform API data to match component format
          const requests = result.data.leave_requests.map(request => ({
            id: request.id,
            employeeName: request.employee_name,
            employeeId: request.employee_id,
            leaveType: request.leave_type,
            startDate: request.start_date,
            endDate: request.end_date,
            totalDays: request.days_requested,
            reason: request.reason,
            appliedDate: new Date(request.created_at).toLocaleDateString(),
            status: request.status,
            managerComments: request.manager_comments,
            emergencyContact: 'N/A', // This would come from employee API
            handoverNotes: 'N/A' // This could be part of leave request
          }));

          setLeaveRequests(requests);
        }
      } else {
        // Use empty array if no API data available
        setLeaveRequests([]);
      }
    } catch (error) {
      console.error('Error fetching leave requests:', error);
      // Fallback to mock data
      setLeaveRequests([]);
    } finally {
      setLoading(false);
    }
  };

  const filterRequests = useCallback(() => {
    let filtered = leaveRequests;

    if (searchTerm) {
      filtered = filtered.filter(request =>
        request.employeeName.toLowerCase().includes(searchTerm.toLowerCase()) ||
        request.employeeId.toLowerCase().includes(searchTerm.toLowerCase()) ||
        request.leaveType.toLowerCase().includes(searchTerm.toLowerCase())
      );
    }

    if (statusFilter !== 'all') {
      filtered = filtered.filter(request => request.status === statusFilter);
    }

    setFilteredRequests(filtered);
  }, [leaveRequests, searchTerm, statusFilter]);

  useEffect(() => {
    fetchLeaveRequests();
  }, []);

  useEffect(() => {
    filterRequests();
  }, [filterRequests]);

  const getStatusBadge = (status) => {
    switch (status) {
      case 'pending':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-yellow-100 text-yellow-800">
            <AlertCircle className="w-3 h-3 mr-1" />
            Pending
          </span>
        );
      case 'approved':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-800">
            <CheckCircle className="w-3 h-3 mr-1" />
            Approved
          </span>
        );
      case 'rejected':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-800">
            <XCircle className="w-3 h-3 mr-1" />
            Rejected
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-brand-100 text-ink-800">
            Unknown
          </span>
        );
    }
  };

  const handleApprove = async (requestId) => {
    try {
      const token = authService.getAccessToken();
      if (!token) return;

      const response = await fetch(`${API_BASE}/api/manager/leaves/${requestId}/approve`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          comments: 'Approved by manager'
        })
      });

      if (response.ok) {
        const result = await response.json();
        if (result.status === 'success') {
          // Update local state
          setLeaveRequests(requests =>
            requests.map(req =>
              req.id === requestId
                ? { ...req, status: 'approved', approvedBy: 'Manager', approvedDate: new Date().toISOString().split('T')[0] }
                : req
            )
          );
          alert('Leave request approved successfully');
        }
      } else {
        const error = await response.json();
        alert(`Error approving leave: ${error.message}`);
      }
    } catch (error) {
      console.error('Error approving leave request:', error);
      alert('Failed to approve leave request');
    }
  };

  const handleReject = async (requestId, reason) => {
    try {
      const token = authService.getAccessToken();
      if (!token) return;

      if (!reason || reason.trim() === '') {
        alert('Please provide a reason for rejection');
        return;
      }

      const response = await fetch(`${API_BASE}/api/manager/leaves/${requestId}/reject`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          comments: reason
        })
      });

      if (response.ok) {
        const result = await response.json();
        if (result.status === 'success') {
          // Update local state
          setLeaveRequests(requests =>
            requests.map(req =>
              req.id === requestId
                ? {
                  ...req,
                  status: 'rejected',
                  rejectedBy: 'Manager',
                  rejectedDate: new Date().toISOString().split('T')[0],
                  rejectionReason: reason
                }
                : req
            )
          );
          alert('Leave request rejected successfully');
        }
      } else {
        const error = await response.json();
        alert(`Error rejecting leave: ${error.message}`);
      }
    } catch (error) {
      console.error('Error rejecting leave request:', error);
      alert('Failed to reject leave request');
    }
  };

  const viewDetails = (request) => {
    setSelectedRequest(request);
    setShowModal(true);
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-ink-600"></div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-canvas">
      <div className="w-full px-4 sm:px-6 lg:px-8 py-8">
        {/* Header */}
        <div className="mb-6">
          <h1 className="text-3xl font-bold text-ink-900">Team Requests & Approvals</h1>
          <p className="text-ink-600 mt-1">
            Review and manage team leave requests and attendance corrections
          </p>
        </div>

        {/* Tab Switcher */}
        <div className="flex items-center gap-2 mb-6 border-b border-line pb-3">
          <button
            type="button"
            onClick={() => setActiveTab('leaves')}
            className={`px-4 py-2 rounded-lg text-sm font-semibold transition-colors ${
              activeTab === 'leaves'
                ? 'bg-brand-600 text-white shadow-sm'
                : 'text-fg-muted hover:bg-surface-muted'
            }`}
          >
            Leave Requests ({leaveRequests.filter(r => r.status === 'pending').length} pending)
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('attendance_corrections')}
            className={`px-4 py-2 rounded-lg text-sm font-semibold transition-colors ${
              activeTab === 'attendance_corrections'
                ? 'bg-brand-600 text-white shadow-sm'
                : 'text-fg-muted hover:bg-surface-muted'
            }`}
          >
            Attendance Corrections
          </button>
        </div>

        {activeTab === 'attendance_corrections' ? (
          <AttendanceCorrectionsList mode="manager" />
        ) : (
          <>

        {/* Stats Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center">
              <div className="p-2 bg-yellow-100 rounded-lg">
                <AlertCircle className="h-6 w-6 text-yellow-600" />
              </div>
              <div className="ml-4">
                <p className="text-sm font-medium text-ink-600">Pending</p>
                <p className="text-2xl font-bold text-yellow-600">
                  {leaveRequests.filter(r => r.status === 'pending').length}
                </p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center">
              <div className="p-2 bg-green-100 rounded-lg">
                <CheckCircle className="h-6 w-6 text-green-600" />
              </div>
              <div className="ml-4">
                <p className="text-sm font-medium text-ink-600">Approved</p>
                <p className="text-2xl font-bold text-green-600">
                  {leaveRequests.filter(r => r.status === 'approved').length}
                </p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center">
              <div className="p-2 bg-red-100 rounded-lg">
                <XCircle className="h-6 w-6 text-red-600" />
              </div>
              <div className="ml-4">
                <p className="text-sm font-medium text-ink-600">Rejected</p>
                <p className="text-2xl font-bold text-red-600">
                  {leaveRequests.filter(r => r.status === 'rejected').length}
                </p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center">
              <div className="p-2 bg-ink-100 rounded-lg">
                <Calendar className="h-6 w-6 text-ink-600" />
              </div>
              <div className="ml-4">
                <p className="text-sm font-medium text-ink-600">Total</p>
                <p className="text-2xl font-bold text-ink-600">{leaveRequests.length}</p>
              </div>
            </div>
          </div>
        </div>

        {/* Filters */}
        <div className="bg-white rounded-lg shadow mb-8">
          <div className="p-6">
            <div className="flex flex-col sm:flex-row gap-4">
              <div className="flex-1">
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 text-ink-500 h-5 w-5" />
                  <input
                    type="text"
                    placeholder="Search leave requests..."
                    className="w-full pl-10 pr-4 py-2 border border-ink-300 rounded-lg focus:ring-ink-500 focus:border-ink-500"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                  />
                </div>
              </div>
              <div className="sm:w-48">
                <div className="relative">
                  <Filter className="absolute left-3 top-1/2 transform -translate-y-1/2 text-ink-500 h-5 w-5" />
                  <select
                    className="w-full pl-10 pr-4 py-2 border border-ink-300 rounded-lg focus:ring-ink-500 focus:border-ink-500 appearance-none"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                  >
                    <option value="all">All Status</option>
                    <option value="pending">Pending</option>
                    <option value="approved">Approved</option>
                    <option value="rejected">Rejected</option>
                  </select>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Leave Requests Table */}
        <div className="bg-white rounded-lg shadow overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-ink-200">
              <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Employee
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Leave Type
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Dates
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Duration
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-ink-500 uppercase tracking-wider">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-ink-200">
                {filteredRequests.map((request) => (
                  <tr key={request.id} className="hover:bg-ink-50/70">
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div>
                        <div className="text-sm font-medium text-ink-900">{request.employeeName}</div>
                        <div className="text-sm text-ink-500">{request.employeeId}</div>
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="text-sm text-ink-900">{request.leaveType}</div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="text-sm text-ink-900">
                        {new Date(request.startDate).toLocaleDateString()} -
                      </div>
                      <div className="text-sm text-ink-900">
                        {new Date(request.endDate).toLocaleDateString()}
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="text-sm text-ink-900">
                        {request.totalDays} {request.totalDays === 1 ? 'day' : 'days'}
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      {getStatusBadge(request.status)}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium">
                      <div className="flex space-x-2">
                        <button
                          onClick={() => viewDetails(request)}
                          className="text-ink-600 hover:text-ink-900"
                        >
                          <Eye className="h-4 w-4" />
                        </button>
                        {request.status === 'pending' && (
                          <>
                            <button
                              onClick={() => handleApprove(request.id)}
                              className="text-green-600 hover:text-green-900"
                            >
                              <CheckCircle className="h-4 w-4" />
                            </button>
                            <button
                              onClick={() => handleReject(request.id, 'Manager decision')}
                              className="text-red-600 hover:text-red-900"
                            >
                              <XCircle className="h-4 w-4" />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {filteredRequests.length === 0 && (
          <div className="bg-white rounded-lg shadow p-8 text-center">
            <Calendar className="h-12 w-12 text-ink-500 mx-auto mb-4" />
            <h3 className="text-lg font-medium text-ink-900 mb-2">No leave requests found</h3>
            <p className="text-ink-600">
              {searchTerm || statusFilter !== 'all'
                ? 'Try adjusting your search criteria or filters.'
                : 'Leave requests will appear here when submitted.'}
            </p>
          </div>
        )}
          </>
        )}
      </div>

      {/* Detail Modal */}
      {showModal && selectedRequest && (
        <div className="fixed inset-0 z-50 overflow-y-auto">
          <div className="flex items-end justify-center min-h-screen pt-4 px-4 pb-20 text-center sm:block sm:p-0">
            <div className="fixed inset-0 transition-opacity" aria-hidden="true">
              <div className="absolute inset-0 bg-brand-500 opacity-75"></div>
            </div>
            <div className="inline-block align-bottom bg-white rounded-lg text-left overflow-hidden shadow-xl transform transition-all sm:my-8 sm:align-middle sm:max-w-2xl sm:w-full">
              <div className="bg-white px-4 pt-5 pb-4 sm:p-6 sm:pb-4">
                <div className="sm:flex sm:items-start">
                  <div className="mt-3 text-center sm:mt-0 sm:text-left w-full">
                    <h3 className="text-lg leading-6 font-medium text-ink-900 mb-4">
                      Leave Request Details
                    </h3>
                    <div className="space-y-4">
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <label className="block text-sm font-medium text-ink-700">Employee</label>
                          <p className="text-sm text-ink-900">{selectedRequest.employeeName}</p>
                        </div>
                        <div>
                          <label className="block text-sm font-medium text-ink-700">Employee ID</label>
                          <p className="text-sm text-ink-900">{selectedRequest.employeeId}</p>
                        </div>
                        <div>
                          <label className="block text-sm font-medium text-ink-700">Leave Type</label>
                          <p className="text-sm text-ink-900">{selectedRequest.leaveType}</p>
                        </div>
                        <div>
                          <label className="block text-sm font-medium text-ink-700">Duration</label>
                          <p className="text-sm text-ink-900">{selectedRequest.totalDays} days</p>
                        </div>
                        <div>
                          <label className="block text-sm font-medium text-ink-700">Start Date</label>
                          <p className="text-sm text-ink-900">{new Date(selectedRequest.startDate).toLocaleDateString()}</p>
                        </div>
                        <div>
                          <label className="block text-sm font-medium text-ink-700">End Date</label>
                          <p className="text-sm text-ink-900">{new Date(selectedRequest.endDate).toLocaleDateString()}</p>
                        </div>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-ink-700">Reason</label>
                        <p className="text-sm text-ink-900">{selectedRequest.reason}</p>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-ink-700">Handover Notes</label>
                        <p className="text-sm text-ink-900">{selectedRequest.handoverNotes}</p>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-ink-700">Emergency Contact</label>
                        <p className="text-sm text-ink-900">{selectedRequest.emergencyContact}</p>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-ink-700">Status</label>
                        {getStatusBadge(selectedRequest.status)}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
              <div className="bg-brand-50 px-4 py-3 sm:px-6 sm:flex sm:flex-row-reverse">
                <button
                  type="button"
                  className="mt-3 w-full inline-flex justify-center rounded-md border border-ink-300 shadow-sm px-4 py-2 bg-white text-base font-medium text-ink-700 hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-ink-500 sm:mt-0 sm:ml-3 sm:w-auto sm:text-sm"
                  onClick={() => setShowModal(false)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default ManagerLeaves;
