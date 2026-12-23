import React, { useState, useEffect } from 'react';
import { Modal } from 'antd';
import { useHelpFocus } from '../help/HelpContext';
import { HelpLink } from '../help/HelpButton';
import { Clock, Send } from 'lucide-react';
import { attendanceChangeRequestsAPI } from '../../services/employeeServices';
import { useToast } from '../../contexts/ToastContext';
import { Button } from '../ui';

const REQUEST_TYPES = [
  { value: 'time_correction', label: 'Time Correction', hint: 'Adjust check-in or check-out times for this day' },
  { value: 'manual_checkin', label: 'Missed Punch / Manual Entry', hint: 'Log attendance for a day with no recorded punch' },
  { value: 'status_change', label: 'Status Correction', hint: 'Request status adjustment (e.g. Present, Half-Day, On Duty)' },
];

const AttendanceCorrectionModal = ({ isOpen, onClose, record = null, onSuccess }) => {
  const { success, error: showError } = useToast();
  useHelpFocus('correction.editor', isOpen);
  const [submitting, setSubmitting] = useState(false);
  const [requestType, setRequestType] = useState('time_correction');
  const [requestDate, setRequestDate] = useState('');
  const [checkInTime, setCheckInTime] = useState('');
  const [checkOutTime, setCheckOutTime] = useState('');
  const [statusVal, setStatusVal] = useState('present');
  const [reason, setReason] = useState('');

  useEffect(() => {
    if (!isOpen) return;
    if (record) {
      setRequestDate(record.date || '');
      setRequestType(record.status === 'absent' ? 'manual_checkin' : 'time_correction');
      
      if (record.check_in_time) {
        const d = new Date(record.check_in_time);
        setCheckInTime(!isNaN(d) ? d.toTimeString().slice(0, 5) : '');
      } else {
        setCheckInTime('09:00');
      }

      if (record.check_out_time) {
        const d = new Date(record.check_out_time);
        setCheckOutTime(!isNaN(d) ? d.toTimeString().slice(0, 5) : '');
      } else {
        setCheckOutTime('18:00');
      }
      setStatusVal(record.status || 'present');
    } else {
      const today = new Date().toISOString().slice(0, 10);
      setRequestDate(today);
      setRequestType('manual_checkin');
      setCheckInTime('09:00');
      setCheckOutTime('18:00');
      setStatusVal('present');
    }
    setReason('');
  }, [isOpen, record]);

  const handleSubmit = async (e) => {
    e?.preventDefault();
    if (!requestDate) {
      showError('Please select a date for the request');
      return;
    }
    if (!reason || reason.trim().length < 10) {
      showError('Reason must be at least 10 characters explaining the correction');
      return;
    }

    setSubmitting(true);
    try {
      const changes = {};

      if (requestType === 'time_correction' || requestType === 'manual_checkin') {
        if (checkInTime) {
          changes.check_in_time = `${requestDate}T${checkInTime}:00`;
        }
        if (checkOutTime) {
          changes.check_out_time = `${requestDate}T${checkOutTime}:00`;
        }
        changes.status = statusVal || 'present';
      } else if (requestType === 'status_change') {
        changes.status = statusVal;
      }

      const payload = {
        request_date: requestDate,
        request_type: requestType,
        requested_changes: changes,
        reason: reason.trim(),
      };

      if (record?.id) {
        payload.attendance_record_id = record.id;
      }

      await attendanceChangeRequestsAPI.create(payload);
      success('Attendance correction request submitted for review');
      if (typeof onSuccess === 'function') onSuccess();
      onClose();
    } catch (err) {
      showError(err.response?.data?.message || 'Could not submit correction request');
    } finally {
      setSubmitting(false);
    }
  };

  const selectedHint = REQUEST_TYPES.find((r) => r.value === requestType)?.hint;

  return (
    <Modal
      open={isOpen}
      onCancel={onClose}
      footer={null}
      destroyOnClose
      title={
        <span className="inline-flex items-center gap-2 text-base font-semibold text-fg">
          <Clock className="w-5 h-5 text-brand-600" />
          Request Attendance Correction
          <HelpLink />
        </span>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4 pt-2">
        {record && (
          <div className="rounded-xl border border-line bg-surface-muted p-3 text-xs text-fg-muted space-y-1">
            <div className="font-semibold text-fg">Current Attendance Record</div>
            <div>Date: <span className="font-mono text-fg">{record.date}</span></div>
            <div>Status: <span className="capitalize font-semibold text-fg">{record.status || 'N/A'}</span></div>
            <div>
              Check-In:{' '}
              <span className="font-mono text-fg">
                {record.check_in_time ? new Date(record.check_in_time).toLocaleTimeString() : 'None'}
              </span>
              {' · '}
              Check-Out:{' '}
              <span className="font-mono text-fg">
                {record.check_out_time ? new Date(record.check_out_time).toLocaleTimeString() : 'None'}
              </span>
            </div>
          </div>
        )}

        <div>
          <label htmlFor="req-type" className="ah-label">Correction Type</label>
          <select
            id="req-type"
            className="ah-input"
            value={requestType}
            onChange={(e) => setRequestType(e.target.value)}
          >
            {REQUEST_TYPES.map((t) => (
              <option key={t.value} value={t.value}>{t.label}</option>
            ))}
          </select>
          {selectedHint && <p className="ah-help">{selectedHint}</p>}
        </div>

        <div>
          <label htmlFor="req-date" className="ah-label">Date</label>
          <input
            id="req-date"
            type="date"
            className="ah-input font-mono"
            value={requestDate}
            onChange={(e) => setRequestDate(e.target.value)}
            max={new Date().toISOString().slice(0, 10)}
            required
          />
        </div>

        {(requestType === 'time_correction' || requestType === 'manual_checkin') && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="req-in" className="ah-label">Requested Check-In</label>
              <input
                id="req-in"
                type="time"
                className="ah-input font-mono"
                value={checkInTime}
                onChange={(e) => setCheckInTime(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="req-out" className="ah-label">Requested Check-Out</label>
              <input
                id="req-out"
                type="time"
                className="ah-input font-mono"
                value={checkOutTime}
                onChange={(e) => setCheckOutTime(e.target.value)}
              />
            </div>
          </div>
        )}

        <div>
          <label htmlFor="req-status" className="ah-label">Requested Status</label>
          <select
            id="req-status"
            className="ah-input capitalize"
            value={statusVal}
            onChange={(e) => setStatusVal(e.target.value)}
          >
            <option value="present">Present</option>
            <option value="half_day">Half Day</option>
            <option value="on_duty">On Duty / Field Work</option>
            <option value="work_from_home">Work From Home</option>
          </select>
        </div>

        <div>
          <label htmlFor="req-reason" className="ah-label">
            Reason for Request <span className="text-rose-500">*</span>
          </label>
          <textarea
            id="req-reason"
            rows={3}
            className="ah-input"
            placeholder="Explain why this correction is needed (e.g. system camera failed to capture check-in at 09:15 AM)..."
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            minLength={10}
            required
          />
          <p className="ah-help">Minimum 10 characters required for manager review.</p>
        </div>

        <div className="flex gap-2 justify-end pt-2">
          <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button type="submit" icon={Send} iconPosition="left" loading={submitting}>
            Submit Request
          </Button>
        </div>
      </form>
    </Modal>
  );
};

export default AttendanceCorrectionModal;