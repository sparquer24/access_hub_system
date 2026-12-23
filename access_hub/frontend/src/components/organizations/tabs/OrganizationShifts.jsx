import React, { useState, useEffect, useCallback } from 'react';
import { Modal, Form, Input, InputNumber, TimePicker, DatePicker, Switch, Checkbox, Select, Tag } from 'antd';
import moment from 'moment';
import { Edit, Trash2, Plus, Calendar, Clock, Moon } from 'lucide-react';
import { shiftsService, holidaysService } from '../../../services/organizationsService';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';

const DAY_OPTIONS = [
  { label: 'Mon', value: 1 },
  { label: 'Tue', value: 2 },
  { label: 'Wed', value: 3 },
  { label: 'Thu', value: 4 },
  { label: 'Fri', value: 5 },
  { label: 'Sat', value: 6 },
  { label: 'Sun', value: 0 },
];

const DAY_NAMES = {
  0: 'Sun',
  1: 'Mon',
  2: 'Tue',
  3: 'Wed',
  4: 'Thu',
  5: 'Fri',
  6: 'Sat',
};

const HOLIDAY_TYPE_COLORS = {
  public: 'green',
  restricted: 'orange',
  optional: 'blue',
};

const OrganizationShifts = ({ organizationId, organization }) => {
  const [activeTab, setActiveTab] = useState('shifts');
  const { success, error: showError } = useToast();

  // --- Shifts State ---
  const [shifts, setShifts] = useState([]);
  const [shiftsLoading, setShiftsLoading] = useState(true);
  const [showShiftModal, setShowShiftModal] = useState(false);
  const [editingShift, setEditingShift] = useState(null);
  const [shiftForm] = Form.useForm();

  // --- Holidays State ---
  const [holidays, setHolidays] = useState([]);
  const [holidaysLoading, setHolidaysLoading] = useState(true);
  const [showHolidayModal, setShowHolidayModal] = useState(false);
  const [editingHoliday, setEditingHoliday] = useState(null);
  const [holidayForm] = Form.useForm();
  useHelpFocus('shifts.editor', showShiftModal, { editing: Boolean(editingShift) });
  useHelpFocus('holidays.editor', showHolidayModal, { editing: Boolean(editingHoliday) });
  const [selectedYear, setSelectedYear] = useState(new Date().getFullYear());

  // ===================== FETCH SHIFTS =====================
  const fetchShifts = useCallback(async () => {
    try {
      setShiftsLoading(true);
      const resp = await shiftsService.list({ organization_id: organizationId, per_page: 200 });
      setShifts(resp.data?.items || resp.data || []);
    } catch (err) {
      console.error('Error fetching shifts:', err);
      showError(err.response?.data?.message || 'Failed to load shifts');
    } finally {
      setShiftsLoading(false);
    }
  }, [organizationId, showError]);

  // ===================== FETCH HOLIDAYS =====================
  const fetchHolidays = useCallback(async () => {
    try {
      setHolidaysLoading(true);
      const resp = await holidaysService.list({
        organization_id: organizationId,
        year: selectedYear,
        per_page: 100,
      });
      setHolidays(resp.data?.items || resp.data || []);
    } catch (err) {
      console.error('Error fetching holidays:', err);
      showError(err.response?.data?.message || 'Failed to load holidays');
    } finally {
      setHolidaysLoading(false);
    }
  }, [organizationId, selectedYear, showError]);

  useEffect(() => {
    fetchShifts();
  }, [fetchShifts]);

  useEffect(() => {
    if (activeTab === 'holidays') {
      fetchHolidays();
    }
  }, [activeTab, fetchHolidays]);

  // ===================== SHIFT ACTIONS =====================
  const openCreateShift = () => {
    setEditingShift(null);
    shiftForm.resetFields();
    shiftForm.setFieldsValue({
      grace_period_minutes: 15,
      overtime_threshold_hours: 8.0,
      break_duration_minutes: 0,
      is_night_shift: false,
      working_days: [1, 2, 3, 4, 5],
      is_active: true,
    });
    setShowShiftModal(true);
  };

  const openEditShift = (s) => {
    setEditingShift(s);
    shiftForm.setFieldsValue({
      name: s.name,
      description: s.description || '',
      start_time: s.start_time ? moment(s.start_time, 'HH:mm') : null,
      end_time: s.end_time ? moment(s.end_time, 'HH:mm') : null,
      grace_period_minutes: s.grace_period_minutes ?? 15,
      overtime_threshold_hours: s.overtime_threshold_hours ?? 8.0,
      break_duration_minutes: s.break_duration_minutes ?? 0,
      is_night_shift: s.is_night_shift ?? false,
      working_days: Array.isArray(s.working_days) ? s.working_days : [1, 2, 3, 4, 5],
      is_active: s.is_active ?? true,
    });
    setShowShiftModal(true);
  };

  const handleDeleteShift = async (s) => {
    if (!window.confirm(`Delete shift "${s.name}"?`)) return;
    try {
      await shiftsService.delete(s.id, false);
      success('Shift deleted successfully!');
      fetchShifts();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to delete shift');
    }
  };

  const handleShiftSubmit = async (values) => {
    try {
      const payload = {
        name: values.name,
        description: values.description || null,
        start_time: values.start_time ? values.start_time.format('HH:mm') : null,
        end_time: values.end_time ? values.end_time.format('HH:mm') : null,
        grace_period_minutes: values.grace_period_minutes,
        overtime_threshold_hours: values.overtime_threshold_hours,
        break_duration_minutes: values.break_duration_minutes,
        is_night_shift: values.is_night_shift || false,
        working_days: values.working_days || [1, 2, 3, 4, 5],
        is_active: values.is_active ?? true,
      };

      if (editingShift) {
        await shiftsService.update(editingShift.id, payload);
        success('Shift updated successfully!');
      } else {
        payload.organization_id = organizationId;
        await shiftsService.create(payload);
        success('Shift created successfully!');
      }
      setShowShiftModal(false);
      shiftForm.resetFields();
      fetchShifts();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to save shift');
    }
  };

  const toggleShiftStatus = async (s) => {
    try {
      await shiftsService.update(s.id, { is_active: !s.is_active });
      success(s.is_active ? 'Shift disabled' : 'Shift enabled');
      fetchShifts();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to update status');
    }
  };

  // ===================== HOLIDAY ACTIONS =====================
  const openCreateHoliday = () => {
    setEditingHoliday(null);
    holidayForm.resetFields();
    holidayForm.setFieldsValue({
      holiday_type: 'public',
      is_recurring: false,
      date: moment(),
    });
    setShowHolidayModal(true);
  };

  const openEditHoliday = (h) => {
    setEditingHoliday(h);
    holidayForm.setFieldsValue({
      name: h.name,
      date: h.date ? moment(h.date) : null,
      holiday_type: h.holiday_type || 'public',
      description: h.description || '',
      is_recurring: h.is_recurring ?? false,
    });
    setShowHolidayModal(true);
  };

  const handleDeleteHoliday = async (h) => {
    if (!window.confirm(`Delete holiday "${h.name}"?`)) return;
    try {
      await holidaysService.delete(h.id);
      success('Holiday deleted successfully!');
      fetchHolidays();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to delete holiday');
    }
  };

  const handleHolidaySubmit = async (values) => {
    try {
      const payload = {
        name: values.name,
        date: values.date ? values.date.format('YYYY-MM-DD') : null,
        holiday_type: values.holiday_type,
        description: values.description || null,
        is_recurring: values.is_recurring || false,
      };

      if (editingHoliday) {
        await holidaysService.update(editingHoliday.id, payload);
        success('Holiday updated successfully!');
      } else {
        payload.organization_id = organizationId;
        await holidaysService.create(payload);
        success('Holiday added successfully!');
      }
      setShowHolidayModal(false);
      holidayForm.resetFields();
      fetchHolidays();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to save holiday');
    }
  };

  const renderWorkingDays = (days) => {
    if (!Array.isArray(days) || days.length === 0) return <span className="text-gray-400">None</span>;
    return (
      <div className="flex flex-wrap gap-1">
        {[1, 2, 3, 4, 5, 6, 0].map((d) => {
          const isWorking = days.includes(d);
          return (
            <span
              key={d}
              className={`text-xs px-1.5 py-0.5 rounded font-mono ${
                isWorking ? 'bg-brand-50 text-brand-700 font-semibold border border-brand-200' : 'bg-gray-100 text-gray-400'
              }`}
            >
              {DAY_NAMES[d]}
            </span>
          );
        })}
      </div>
    );
  };

  const shiftPager = usePagination(shifts, { initialPageSize: 25 });
  const holidayPager = usePagination(holidays, { initialPageSize: 25 });
  const shiftWrap = useStickyTableHead();
  const holidayWrap = useStickyTableHead();

  return (
    <div className="space-y-6">
      {/* Top Header & Tab Controls */}
      <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4 border-b pb-4">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Shifts &amp; Calendars</h2>
          <p className="text-sm text-gray-500 mt-0.5">Manage work timings, grace periods, overtime rules, and holiday calendar for {organization?.name}</p>
        </div>
        <div className="flex items-center gap-2">
          {activeTab === 'shifts' ? (
            <button
              onClick={openCreateShift}
              data-help-target="shifts.add"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 transition shadow-sm text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Add Shift
            </button>
          ) : (
            <button
              onClick={openCreateHoliday}
              data-help-target="holidays.add"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 transition shadow-sm text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Add Holiday
            </button>
          )}
        </div>
      </div>

      {/* Tabs navigation */}
      <div className="flex border-b border-gray-200">
        <button
          onClick={() => setActiveTab('shifts')}
          className={`py-2.5 px-4 font-medium text-sm border-b-2 transition-colors flex items-center gap-2 ${
            activeTab === 'shifts'
              ? 'border-brand-600 text-brand-600 font-semibold'
              : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
          }`}
        >
          <Clock className="w-4 h-4" /> Work Shifts ({shifts.length})
        </button>
        <button
          onClick={() => setActiveTab('holidays')}
          className={`py-2.5 px-4 font-medium text-sm border-b-2 transition-colors flex items-center gap-2 ${
            activeTab === 'holidays'
              ? 'border-brand-600 text-brand-600 font-semibold'
              : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
          }`}
        >
          <Calendar className="w-4 h-4" /> Holiday Calendar ({holidays.length})
        </button>
      </div>

      {/* ======================= TAB 1: SHIFTS ======================= */}
      {activeTab === 'shifts' && (
        <>
          {shiftsLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader size="large" text="Loading shifts..." />
            </div>
          ) : shifts.length === 0 ? (
            <div className="text-center py-14 px-6 bg-white rounded-xl border border-gray-200 shadow-sm">
              <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl">
                <Clock className="w-7 h-7" />
              </div>
              <h3 className="text-lg font-bold text-gray-900">No shifts configured</h3>
              <p className="text-sm text-gray-500 mt-1 max-w-sm mx-auto">Create a work shift to define attendance hours, overtime rules, and working days.</p>
              <button
                onClick={openCreateShift}
                className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 text-sm font-medium"
              >
                <Plus className="w-4 h-4" /> Create First Shift
              </button>
            </div>
          ) : (
            <div className="ah-card">
              <div ref={shiftWrap.ref} className={shiftWrap.className}>
                <table className="w-full text-left text-sm">
                  <thead className="bg-gray-50 border-b text-gray-700 font-semibold text-xs uppercase tracking-wider">
                    <tr>
                      <th className="px-5 py-3">Shift Details</th>
                      <th className="px-5 py-3">Timings</th>
                      <th className="px-5 py-3">Working Days</th>
                      <th className="px-5 py-3">Rules</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {shiftPager.pageItems.map((s) => (
                      <tr key={s.id} className="hover:bg-gray-50/70 transition-colors">
                        <td className="px-5 py-4">
                          <div className="font-semibold text-gray-900 flex items-center gap-2">
                            {s.name}
                            {s.is_night_shift && (
                              <span className="inline-flex items-center gap-0.5 text-xs bg-purple-100 text-purple-700 px-1.5 py-0.5 rounded font-normal">
                                <Moon className="w-3 h-3" /> Night
                              </span>
                            )}
                          </div>
                          {s.description && (
                            <p className="text-xs text-gray-500 mt-0.5 max-w-xs truncate">{s.description}</p>
                          )}
                        </td>
                        <td className="px-5 py-4 whitespace-nowrap">
                          <div className="text-gray-900 font-medium font-mono text-xs">
                            {s.start_time || '--:--'} &rarr; {s.end_time || '--:--'}
                          </div>
                          <div className="text-xs text-gray-500 mt-0.5">
                            Nominal: {s.duration_hours ? `${s.duration_hours}h` : '-'}
                            {s.break_duration_minutes > 0 && ` (${s.break_duration_minutes}m break)`}
                          </div>
                        </td>
                        <td className="px-5 py-4">
                          {renderWorkingDays(s.working_days)}
                        </td>
                        <td className="px-5 py-4 text-xs text-gray-600">
                          <div>Grace: <strong className="text-gray-800">{s.grace_period_minutes ?? 15} min</strong></div>
                          <div>OT Threshold: <strong className="text-gray-800">{s.overtime_threshold_hours ?? 8.0} hrs</strong></div>
                        </td>
                        <td className="px-5 py-4 whitespace-nowrap">
                          <button
                            onClick={() => toggleShiftStatus(s)}
                            className={`px-2.5 py-1 rounded-full text-xs font-medium cursor-pointer transition ${
                              s.is_active
                                ? 'bg-green-100 text-green-700 hover:bg-green-200'
                                : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                            }`}
                          >
                            {s.is_active ? 'Active' : 'Inactive'}
                          </button>
                        </td>
                        <td className="px-5 py-4 text-right whitespace-nowrap">
                          <div className="flex justify-end gap-2">
                            <button
                              onClick={() => openEditShift(s)}
                              title="Edit Shift"
                              className="w-8 h-8 inline-flex items-center justify-center bg-brand-50 text-brand-600 rounded-lg hover:bg-brand-100 transition"
                            >
                              <Edit className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => handleDeleteShift(s)}
                              title="Delete Shift"
                              className="w-8 h-8 inline-flex items-center justify-center bg-red-50 text-red-600 rounded-lg hover:bg-red-100 transition"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <PaginationBar page={shiftPager.page} pageSize={shiftPager.pageSize} total={shiftPager.total} onPageChange={shiftPager.setPage} onPageSizeChange={shiftPager.setPageSize} itemLabel="shifts" />
            </div>
          )}
        </>
      )}

      {/* ======================= TAB 2: HOLIDAYS ======================= */}
      {activeTab === 'holidays' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-4 rounded-xl border border-gray-200">
            <div className="flex items-center gap-3">
              <span className="text-sm font-medium text-gray-700">Filter Year:</span>
              <Select
                value={selectedYear}
                onChange={(val) => setSelectedYear(val)}
                className="w-32"
                options={[
                  { value: new Date().getFullYear() - 1, label: `${new Date().getFullYear() - 1}` },
                  { value: new Date().getFullYear(), label: `${new Date().getFullYear()} (Current)` },
                  { value: new Date().getFullYear() + 1, label: `${new Date().getFullYear() + 1}` },
                ]}
              />
            </div>
            <div className="flex items-center gap-3 text-xs text-gray-500">
              <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-green-500"></span> Public</span>
              <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-orange-500"></span> Restricted</span>
              <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-blue-500"></span> Optional</span>
            </div>
          </div>

          {holidaysLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader size="large" text="Loading holidays..." />
            </div>
          ) : holidays.length === 0 ? (
            <div className="text-center py-14 px-6 bg-white rounded-xl border border-gray-200 shadow-sm">
              <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl">
                <Calendar className="w-7 h-7" />
              </div>
              <h3 className="text-lg font-bold text-gray-900">No holidays scheduled for {selectedYear}</h3>
              <p className="text-sm text-gray-500 mt-1 max-w-sm mx-auto">Add national, festival, or restricted holidays for your organization.</p>
              <button
                onClick={openCreateHoliday}
                className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 text-sm font-medium"
              >
                <Plus className="w-4 h-4" /> Add First Holiday
              </button>
            </div>
          ) : (
            <div className="ah-card">
              <div ref={holidayWrap.ref} className={holidayWrap.className}>
                <table className="w-full text-left text-sm">
                  <thead className="bg-gray-50 border-b text-gray-700 font-semibold text-xs uppercase tracking-wider">
                    <tr>
                      <th className="px-5 py-3">Holiday Name</th>
                      <th className="px-5 py-3">Date</th>
                      <th className="px-5 py-3">Type</th>
                      <th className="px-5 py-3">Recurring</th>
                      <th className="px-5 py-3">Description</th>
                      <th className="px-5 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {holidayPager.pageItems.map((h) => {
                      const dt = moment(h.date);
                      return (
                        <tr key={h.id} className="hover:bg-gray-50/70 transition-colors">
                          <td className="px-5 py-3 font-semibold text-gray-900">
                            {h.name}
                          </td>
                          <td className="px-5 py-3 whitespace-nowrap">
                            <div className="font-medium text-gray-900">{dt.format('DD MMM YYYY')}</div>
                            <div className="text-xs text-gray-500">{dt.format('dddd')}</div>
                          </td>
                          <td className="px-5 py-3 whitespace-nowrap">
                            <Tag color={HOLIDAY_TYPE_COLORS[h.holiday_type] || 'default'} className="capitalize font-medium">
                              {h.holiday_type}
                            </Tag>
                          </td>
                          <td className="px-5 py-3 whitespace-nowrap text-xs text-gray-600">
                            {h.is_recurring ? (
                              <span className="inline-flex items-center gap-1 text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                                Annual
                              </span>
                            ) : (
                              <span className="text-gray-400">One-time</span>
                            )}
                          </td>
                          <td className="px-5 py-3 text-xs text-gray-500 max-w-xs truncate">
                            {h.description || '-'}
                          </td>
                          <td className="px-5 py-3 text-right whitespace-nowrap">
                            <div className="flex justify-end gap-2">
                              <button
                                onClick={() => openEditHoliday(h)}
                                title="Edit Holiday"
                                className="w-8 h-8 inline-flex items-center justify-center bg-brand-50 text-brand-600 rounded-lg hover:bg-brand-100 transition"
                              >
                                <Edit className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => handleDeleteHoliday(h)}
                                title="Delete Holiday"
                                className="w-8 h-8 inline-flex items-center justify-center bg-red-50 text-red-600 rounded-lg hover:bg-red-100 transition"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <PaginationBar page={holidayPager.page} pageSize={holidayPager.pageSize} total={holidayPager.total} onPageChange={holidayPager.setPage} onPageSizeChange={holidayPager.setPageSize} itemLabel="holidays" />
            </div>
          )}
        </div>
      )}

      {/* ======================= SHIFT MODAL ======================= */}
      <Modal
        title={<div className="flex items-center gap-2 text-lg font-bold text-gray-900">{editingShift ? 'Edit Shift' : 'Create Shift'}<HelpLink /></div>}
        open={showShiftModal}
        onCancel={() => { setShowShiftModal(false); shiftForm.resetFields(); }}
        footer={null}
        width={465}
      >
        <Form form={shiftForm} layout="vertical" onFinish={handleShiftSubmit} className="mt-4">
          <Form.Item name="name" label="Shift Name" rules={[{ required: true, message: 'Please enter shift name' }]}>
            <Input placeholder="e.g. General Morning Shift" />
          </Form.Item>

          <Form.Item name="description" label="Description">
            <Input.TextArea rows={2} placeholder="Optional notes about shift timing or eligibility" />
          </Form.Item>

          <div className="grid grid-cols-2 gap-4">
            <Form.Item name="start_time" label="Start Time" rules={[{ required: true, message: 'Required' }]}>
              <TimePicker format="HH:mm" className="w-full" minuteStep={5} />
            </Form.Item>
            <Form.Item name="end_time" label="End Time" rules={[{ required: true, message: 'Required' }]}>
              <TimePicker format="HH:mm" className="w-full" minuteStep={5} />
            </Form.Item>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Form.Item name="grace_period_minutes" label="Grace Period (min)" tooltip="Minutes after start time before check-in is marked late">
              <InputNumber min={0} max={120} className="w-full" />
            </Form.Item>
            <Form.Item name="overtime_threshold_hours" label="OT Threshold (hrs)" tooltip="Hours worked beyond this count as overtime">
              <InputNumber min={1} max={24} step={0.5} className="w-full" />
            </Form.Item>
            <Form.Item name="break_duration_minutes" label="Break (min)" tooltip="Unpaid break duration in minutes">
              <InputNumber min={0} max={240} step={5} className="w-full" />
            </Form.Item>
          </div>

          <Form.Item name="working_days" label="Working Days">
            <Checkbox.Group options={DAY_OPTIONS} className="grid grid-cols-4 gap-1.5 sm:grid-cols-7 sm:gap-1" />
          </Form.Item>

          <div className="grid grid-cols-2 gap-4 pt-2 border-t">
            <Form.Item name="is_night_shift" label="Night Shift" valuePropName="checked" tooltip="Overnight shift crossing midnight">
              <Switch checkedChildren="Night" unCheckedChildren="Day" />
            </Form.Item>
            <Form.Item name="is_active" label="Shift Active" valuePropName="checked">
              <Switch checkedChildren="Active" unCheckedChildren="Disabled" />
            </Form.Item>
          </div>

          <div className="flex justify-end gap-2 mt-6 pt-4 border-t">
            <button
              type="button"
              onClick={() => { setShowShiftModal(false); shiftForm.resetFields(); }}
              className="px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 text-sm font-medium transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 text-sm font-medium transition"
            >
              {editingShift ? 'Update Shift' : 'Create Shift'}
            </button>
          </div>
        </Form>
      </Modal>

      {/* ======================= HOLIDAY MODAL ======================= */}
      <Modal
        title={<div className="flex items-center gap-2 text-lg font-bold text-gray-900">{editingHoliday ? 'Edit Holiday' : 'Add Holiday'}<HelpLink /></div>}
        open={showHolidayModal}
        onCancel={() => { setShowHolidayModal(false); holidayForm.resetFields(); }}
        footer={null}
        width={375}
      >
        <Form form={holidayForm} layout="vertical" onFinish={handleHolidaySubmit} className="mt-4">
          <Form.Item name="name" label="Holiday Name" rules={[{ required: true, message: 'Please enter holiday name' }]}>
            <Input placeholder="e.g. Independence Day / Diwali" />
          </Form.Item>

          <div className="grid grid-cols-2 gap-4">
            <Form.Item name="date" label="Date" rules={[{ required: true, message: 'Select date' }]}>
              <DatePicker className="w-full" format="YYYY-MM-DD" />
            </Form.Item>
            <Form.Item name="holiday_type" label="Holiday Type" rules={[{ required: true }]}>
              <Select
                options={[
                  { value: 'public', label: 'Public Holiday' },
                  { value: 'restricted', label: 'Restricted Holiday' },
                  { value: 'optional', label: 'Optional Holiday' },
                ]}
              />
            </Form.Item>
          </div>

          <Form.Item name="description" label="Description">
            <Input.TextArea rows={2} placeholder="Optional details about this holiday" />
          </Form.Item>

          <Form.Item name="is_recurring" label="Recurs Annually" valuePropName="checked" tooltip="Recurs every year on the same date">
            <Switch checkedChildren="Yes" unCheckedChildren="No" />
          </Form.Item>

          <div className="flex justify-end gap-2 mt-6 pt-4 border-t">
            <button
              type="button"
              onClick={() => { setShowHolidayModal(false); holidayForm.resetFields(); }}
              className="px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 text-sm font-medium transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 text-sm font-medium transition"
            >
              {editingHoliday ? 'Update Holiday' : 'Save Holiday'}
            </button>
          </div>
        </Form>
      </Modal>
    </div>
  );
};

export default OrganizationShifts;
