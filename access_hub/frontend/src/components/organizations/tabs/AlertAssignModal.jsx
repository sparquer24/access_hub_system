import React, { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import {
  X, UserPlus, UserCheck, Users, Search, CheckCircle2, AlertCircle, Camera, Sparkles,
  Upload, ArrowLeft, ArrowRight, ArrowUp, ArrowDown, Moon, Eye, Glasses, Move,
} from 'lucide-react';
import {
  employeesService,
  departmentsService,
  locationsService,
} from '../../../services/organizationsService';
import { visitorService } from '../../../services/visitorService';
import FaceAngleCapture from '../../common/FaceAngleCapture';
import { toDataUrl } from '../../../utils/faceAngles';
import { CCTV_ANGLE_OPTIONS, canAssignAlert, toImageSrc } from './alertUtils';
import { HelpLink } from '../../help/HelpButton';

const ANGLE_ICONS = {
  left: ArrowLeft,
  right: ArrowRight,
  up: ArrowUp,
  down: ArrowDown,
  three_quarter: Users,
  overhead: ArrowDown,
  night_ir: Moon,
  far_view: Eye,
  accessory: Glasses,
  motion: Move,
};

const MODES = [
  { id: 'new_visitor', label: 'New Visitor', icon: UserPlus, hint: 'Register & optionally check in for today' },
  { id: 'new_employee', label: 'New Employee', icon: UserCheck, hint: 'Add to your team & enroll their face' },
  { id: 'existing_employee', label: 'Existing Employee', icon: Users, hint: 'Link & add photo to an employee' },
  { id: 'existing_visitor', label: 'Existing Visitor', icon: Search, hint: 'Link & add photo to a visitor' },
];

const VISITOR_TYPES = [
  { value: 'guest', label: 'Guest' },
  { value: 'contractor', label: 'Contractor' },
  { value: 'vendor', label: 'Vendor' },
  { value: 'delivery', label: 'Delivery' },
  { value: 'interview', label: 'Interview' },
  { value: 'other', label: 'Other' },
];

const EMPLOYMENT_TYPES = [
  { value: 'full_time', label: 'Full time' },
  { value: 'part_time', label: 'Part time' },
  { value: 'contract', label: 'Contract' },
  { value: 'intern', label: 'Intern' },
];

const todayIso = () => {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

const extractItems = (payload) => {
  if (Array.isArray(payload?.data?.items)) return payload.data.items;
  if (Array.isArray(payload?.data?.visitors)) return payload.data.visitors;
  if (Array.isArray(payload?.data)) return payload.data;
  if (Array.isArray(payload)) return payload;
  return [];
};

// The backend enrolls at most this many alert photos per person
const MAX_ALERT_PHOTOS = 12;

/**
 * Put every selected alert photo into a CCTV angle / condition slot, in slot order.
 * The display (primary) photo stays the general front view; when there are more
 * photos than slots, the extra ones are enrolled as general CCTV photos.
 */
const autoAngleTags = (alertsWithPhotos, primaryId) => {
  const tags = {};
  const slots = CCTV_ANGLE_OPTIONS.map((opt) => opt.key);
  alertsWithPhotos
    .slice(0, MAX_ALERT_PHOTOS)
    .filter((a) => a.id !== primaryId)
    .forEach((a, i) => {
      if (i < slots.length) tags[a.id] = slots[i];
    });
  return tags;
};

const AlertAssignModal = ({
  open,
  organizationId,
  alerts = [],
  initialMode = 'new_visitor',
  onClose,
  onAssigned,
}) => {
  const [mode, setMode] = useState(initialMode);
  const [primaryAlertId, setPrimaryAlertId] = useState(null);
  const [enrollFace, setEnrollFace] = useState(true);
  const [markReviewed, setMarkReviewed] = useState(true);
  const [checkInToday, setCheckInToday] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [faceAngles, setFaceAngles] = useState({});
  const [alertAngleTags, setAlertAngleTags] = useState({});
  const [showAngleCapture, setShowAngleCapture] = useState(false);

  // Shared org reference data
  const [departments, setDepartments] = useState([]);
  const [locations, setLocations] = useState([]);
  const [loadingRefs, setLoadingRefs] = useState(false);

  // New visitor fields
  const [visitorName, setVisitorName] = useState('');
  const [visitorPhone, setVisitorPhone] = useState('');
  const [visitorEmail, setVisitorEmail] = useState('');
  const [visitorType, setVisitorType] = useState('guest');
  const [purposeOfVisit, setPurposeOfVisit] = useState('Approved from camera alert');
  const [hostName, setHostName] = useState('');
  const [allowedLocationId, setAllowedLocationId] = useState('');
  const [toDate, setToDate] = useState(todayIso());

  // New employee fields
  const [empName, setEmpName] = useState('');
  const [empCode, setEmpCode] = useState('');
  const [empDepartmentId, setEmpDepartmentId] = useState('');
  const [empPhone, setEmpPhone] = useState('');
  const [empDesignation, setEmpDesignation] = useState('');
  const [empEmail, setEmpEmail] = useState('');
  const [employmentType, setEmploymentType] = useState('full_time');

  // Existing employee search
  const [empQuery, setEmpQuery] = useState('');
  const [empResults, setEmpResults] = useState([]);
  const [empLoading, setEmpLoading] = useState(false);
  const [selectedEmpId, setSelectedEmpId] = useState('');

  // Existing visitor search
  const [visQuery, setVisQuery] = useState('');
  const [visResults, setVisResults] = useState([]);
  const [visLoading, setVisLoading] = useState(false);
  const [selectedVisId, setSelectedVisId] = useState('');

  const eligibleAlerts = useMemo(
    () => alerts.filter(canAssignAlert),
    [alerts]
  );

  const alertsWithPhotos = useMemo(
    () => eligibleAlerts.filter((a) => Boolean(a.annotatedImageBase64)),
    [eligibleAlerts]
  );

  const defaultLocationId = useMemo(
    () => alerts.find((a) => a.locationId)?.locationId || '',
    [alerts]
  );

  // Reset form each time modal opens
  useEffect(() => {
    if (!open) return;
    setMode(initialMode || 'new_visitor');
    setPrimaryAlertId(alertsWithPhotos[0]?.id || null);
    setEnrollFace(alertsWithPhotos.length > 0);
    setMarkReviewed(true);
    setCheckInToday(true);
    setError('');
    setSubmitting(false);
    setFaceAngles({});
    setAlertAngleTags(autoAngleTags(alertsWithPhotos, alertsWithPhotos[0]?.id));
    setShowAngleCapture(false);

    const knownName = alerts.find((a) => a.personType !== 'unknown' && a.visitorName)?.visitorName || '';
    const knownPhone = alerts.find((a) => a.visitorPhone)?.visitorPhone || '';
    setVisitorName(knownName);
    setVisitorPhone(knownPhone);
    setVisitorEmail('');
    setVisitorType('guest');
    setPurposeOfVisit('Approved from camera alert');
    setHostName('');
    setAllowedLocationId(defaultLocationId);
    setToDate(todayIso());

    setEmpName(knownName);
    setEmpCode('');
    setEmpPhone(knownPhone);
    setEmpDesignation('');
    setEmpEmail('');
    setEmploymentType('full_time');

    setEmpQuery('');
    setSelectedEmpId(alerts.find((a) => a.employeeId)?.employeeId || '');
    setVisQuery('');
    setSelectedVisId(alerts.find((a) => a.visitorId)?.visitorId || '');
  }, [open, initialMode, alerts, alertsWithPhotos, defaultLocationId]);

  // Escape key closes modal
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape' && !submitting) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose, submitting]);

  // Load departments and locations when modal opens
  useEffect(() => {
    if (!open || !organizationId) return;
    let active = true;
    setLoadingRefs(true);
    Promise.all([
      departmentsService.list({ organization_id: organizationId, per_page: 100, is_active: true }).catch(() => null),
      locationsService.list({ organization_id: organizationId, per_page: 100, is_active: true }).catch(() => null),
    ]).then(([deptRes, locRes]) => {
      if (!active) return;
      const depts = extractItems(deptRes);
      const locs = extractItems(locRes);
      setDepartments(depts);
      setLocations(locs);
      if (depts.length > 0) setEmpDepartmentId((prev) => prev || depts[0].id);
      if (locs.length > 0) {
        setAllowedLocationId((prev) => prev || defaultLocationId || locs[0].id);
      }
    }).finally(() => {
      if (active) setLoadingRefs(false);
    });
    return () => { active = false; };
  }, [open, organizationId, defaultLocationId]);

  // Load existing employees when that tab is active
  useEffect(() => {
    if (!open || !organizationId || mode !== 'existing_employee') return;
    let active = true;
    const timer = setTimeout(async () => {
      setEmpLoading(true);
      try {
        const res = await employeesService.list({
          organization_id: organizationId,
          per_page: 30,
          is_active: true,
          ...(empQuery.trim() && { search: empQuery.trim() }),
        });
        if (active) setEmpResults(extractItems(res));
      } catch {
        if (active) setEmpResults([]);
      } finally {
        if (active) setEmpLoading(false);
      }
    }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [open, organizationId, mode, empQuery]);

  // Load existing visitors when that tab is active
  useEffect(() => {
    if (!open || !organizationId || mode !== 'existing_visitor') return;
    let active = true;
    const timer = setTimeout(async () => {
      setVisLoading(true);
      try {
        const res = visQuery.trim()
          ? await visitorService.searchVisitors(organizationId, { query: visQuery.trim(), limit: 30 })
          : await visitorService.getVisitorsByOrganization(organizationId, { limit: 30 });
        if (active) setVisResults(extractItems(res));
      } catch {
        if (active) setVisResults([]);
      } finally {
        if (active) setVisLoading(false);
      }
    }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [open, organizationId, mode, visQuery]);

  if (!open) return null;

  const enrolledAlerts = alertsWithPhotos.slice(0, MAX_ALERT_PHOTOS);
  // slot key -> alert photo filling it
  const alertBySlot = enrolledAlerts.reduce((acc, a) => {
    const tag = alertAngleTags[a.id];
    if (tag && tag !== 'auto') acc[tag] = a;
    return acc;
  }, {});

  // One photo per slot: giving a slot to an alert takes it from any other alert
  // and drops an uploaded photo there.
  const setAlertSlot = (alertId, slot) => {
    setAlertAngleTags((prev) => {
      const next = { ...prev };
      if (slot !== 'auto') {
        Object.keys(next).forEach((id) => { if (next[id] === slot) next[id] = 'auto'; });
      }
      next[alertId] = slot;
      return next;
    });
    if (slot !== 'auto') {
      setFaceAngles((prev) => {
        if (!prev[slot]) return prev;
        const next = { ...prev };
        delete next[slot];
        return next;
      });
    }
  };

  // The display photo stays the front view; it swaps slots with the old one.
  const choosePrimary = (alertId) => {
    if (alertId === primaryAlertId) return;
    setAlertAngleTags((prev) => {
      const next = { ...prev };
      const freedSlot = next[alertId];
      next[alertId] = 'auto';
      if (primaryAlertId && freedSlot && freedSlot !== 'auto') next[primaryAlertId] = freedSlot;
      return next;
    });
    setPrimaryAlertId(alertId);
  };

  const filledSlots = CCTV_ANGLE_OPTIONS.filter((opt) => alertBySlot[opt.key] || faceAngles[opt.key]?.image).length;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    const serializedAngles = Object.entries(faceAngles).reduce((acc, [key, entry]) => {
      if (entry?.image) acc[key] = entry.image;
      return acc;
    }, {});
    const hasAngles = Object.keys(serializedAngles).length > 0;
    const cleanedTags = Object.entries(alertAngleTags).reduce((acc, [alertId, tag]) => {
      if (tag && tag !== 'auto') acc[alertId] = tag;
      return acc;
    }, {});
    const payload = {
      alert_ids: eligibleAlerts.map((a) => a.id),
      action: mode,
      enroll_face: (alertsWithPhotos.length > 0 || hasAngles) ? enrollFace : false,
      primary_alert_id: primaryAlertId,
      mark_reviewed: markReviewed,
      ...(hasAngles && { face_angles: serializedAngles }),
      ...(Object.keys(cleanedTags).length > 0 && { alert_angle_tags: cleanedTags }),
    };

    if (eligibleAlerts.length === 0) {
      setError('Only unidentified person alerts with a captured face photo can be assigned.');
      return;
    }

    if (mode === 'new_visitor') {
      if (!visitorName.trim()) {
        setError('Please enter the visitor name.');
        return;
      }
      Object.assign(payload, {
        name: visitorName.trim(),
        phone: visitorPhone.trim() || undefined,
        email: visitorEmail.trim() || undefined,
        visitor_type: visitorType,
        purpose_of_visit: purposeOfVisit.trim() || 'Approved from camera alert',
        host_name: hostName.trim() || undefined,
        check_in_today: checkInToday,
        allowed_location_id: allowedLocationId || undefined,
        to_date: toDate || undefined,
      });
    } else if (mode === 'new_employee') {
      if (!empName.trim()) {
        setError('Please enter the employee full name.');
        return;
      }
      if (!empDepartmentId && departments.length > 0) {
        setError('Please select a department.');
        return;
      }
      Object.assign(payload, {
        full_name: empName.trim(),
        employee_code: empCode.trim() || undefined,
        department_id: empDepartmentId || undefined,
        phone_number: empPhone.trim() || undefined,
        designation: empDesignation.trim() || undefined,
        email: empEmail.trim() || undefined,
        employment_type: employmentType,
      });
    } else if (mode === 'existing_employee') {
      if (!selectedEmpId) {
        setError('Please select an existing employee from the list.');
        return;
      }
      payload.employee_id = selectedEmpId;
    } else if (mode === 'existing_visitor') {
      if (!selectedVisId) {
        setError('Please select an existing visitor from the list.');
        return;
      }
      Object.assign(payload, {
        visitor_id: selectedVisId,
        check_in_today: checkInToday,
        allowed_location_id: allowedLocationId || undefined,
        to_date: toDate || undefined,
        visitor_type: visitorType,
        purpose_of_visit: purposeOfVisit.trim() || 'Approved from camera alert',
      });
    }

    setSubmitting(true);
    try {
      const response = await visitorService.assignAlerts(organizationId, payload);
      onAssigned?.(response?.data || response);
      onClose();
    } catch (err) {
      const msg = err?.response?.data?.message || err?.message || 'Could not assign alert(s). Please try again.';
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[1050] flex items-center justify-center bg-black/60 p-3 sm:p-6"
      onClick={() => !submitting && onClose()}
      role="dialog"
      aria-modal="true"
      aria-labelledby="alert-assign-title"
    >
      <div
        className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl border border-ink-200"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-ink-200 px-5 py-4 bg-ink-50/50">
          <div>
            <h2 id="alert-assign-title" className="font-display text-lg font-bold text-ink-900">
              Identify {alerts.length === 1 ? 'Person from Alert' : `Person (${alerts.length} Selected Alerts)`}
              <HelpLink className="ml-1 align-middle" />
            </h2>
            <p className="mt-0.5 text-xs text-ink-500">
              Register or link this person and enroll their face photo so cameras recognize them and stop sending repeat unknown alerts.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close modal"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink-500 hover:bg-ink-200/70 disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-1 flex-col min-h-0">
          <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
            {/* Selected Alert Snapshots (exact CCTV pics of the unknown person) */}
            {alertsWithPhotos.length > 0 && (
              <div className="rounded-xl border border-brand-200/80 bg-brand-50/30 p-3 space-y-2.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <span className="text-xs font-semibold text-ink-800 flex items-center gap-1.5">
                      <Camera className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
                      Alert CCTV snapshot{alertsWithPhotos.length === 1 ? '' : 's'} of this person ({enrolledAlerts.length})
                    </span>
                    {alertsWithPhotos.length > MAX_ALERT_PHOTOS && (
                      <p className="text-[11px] text-amber-700 mt-0.5">
                        Only the first {MAX_ALERT_PHOTOS} of {alertsWithPhotos.length} photos are enrolled; all {alerts.length} alerts are still linked to this person.
                      </p>
                    )}
                    <p className="text-[11px] text-ink-600 mt-0.5">
                      {mode.startsWith('existing_')
                        ? 'Added as extra CCTV angle samples only — this person’s existing main profile photo is kept unchanged.'
                        : 'Uses these exact alert photo(s) to enroll the person — never a desk camera photo of security staff.'}
                    </p>
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {enrolledAlerts.map((alert) => {
                    const isPrimary = primaryAlertId === alert.id;
                    const tag = alertAngleTags[alert.id] || 'auto';
                    return (
                      <div
                        key={alert.id}
                        className={`flex items-center gap-2.5 rounded-xl border bg-white p-2 transition ${
                          isPrimary ? 'border-brand-400 ring-1 ring-brand-200' : 'border-ink-200'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => choosePrimary(alert.id)}
                          className="relative h-14 w-14 shrink-0 overflow-hidden rounded-lg border border-ink-200"
                          title={isPrimary ? 'Selected reference alert photo' : 'Click to mark as display photo'}
                          aria-pressed={isPrimary}
                        >
                          <img
                            src={toImageSrc(alert.annotatedImageBase64)}
                            alt={alert.visitorName || 'Alert snapshot'}
                            className="h-full w-full object-cover"
                          />
                          {isPrimary && !mode.startsWith('existing_') && (
                            <span className="absolute bottom-0 inset-x-0 bg-brand-600/90 text-[9px] font-semibold text-white text-center leading-tight py-0.5">
                              Display
                            </span>
                          )}
                        </button>
                        <div className="min-w-0 flex-1 space-y-1">
                          <p className="text-[11px] font-medium text-ink-700 truncate">
                            {alert.cameraName || alert.where || 'CCTV alert photo'}
                          </p>
                          <label className="block text-[10px] font-medium text-ink-500">
                            Angle / CCTV view
                            <select
                              aria-label={`Angle tag for alert ${alert.cameraName || alert.id}`}
                              value={tag}
                              onChange={(e) => setAlertSlot(alert.id, e.target.value)}
                              className="mt-0.5 w-full rounded-md border border-ink-200 bg-ink-50 px-1.5 py-1 text-[11px] font-medium text-ink-800"
                            >
                              <option value="auto">General / Front CCTV</option>
                              {CCTV_ANGLE_OPTIONS.map((opt) => (
                                <option key={opt.key} value={opt.key}>{opt.label}</option>
                              ))}
                            </select>
                          </label>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Mode Switcher */}
            <div>
              <span className="block text-xs font-semibold text-ink-700 mb-1.5">What would you like to do?</span>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" role="tablist" aria-label="Assignment type">
                {MODES.map((m) => {
                  const Icon = m.icon;
                  const active = mode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => { setMode(m.id); setError(''); }}
                      className={`flex flex-col items-center justify-center gap-1 rounded-xl border px-2 py-2.5 text-center transition ${
                        active
                          ? 'border-brand-500 bg-brand-50 text-brand-700 font-semibold ring-1 ring-brand-200'
                          : 'border-ink-200 bg-white text-ink-600 hover:bg-ink-50 hover:text-ink-900'
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="text-xs leading-tight">{m.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs font-medium text-red-700">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            {/* Mode: New Visitor */}
            {mode === 'new_visitor' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block text-xs font-medium text-ink-700 sm:col-span-2">
                  Visitor Name *
                  <input
                    type="text"
                    required
                    value={visitorName}
                    onChange={(e) => setVisitorName(e.target.value)}
                    placeholder="e.g. Ravi Kumar"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Phone Number <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="text"
                    maxLength={20}
                    value={visitorPhone}
                    onChange={(e) => setVisitorPhone(e.target.value)}
                    placeholder="Auto-generated if empty"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Visitor Type
                  <select
                    value={visitorType}
                    onChange={(e) => setVisitorType(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-ink-300 bg-white px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  >
                    {VISITOR_TYPES.map((vt) => (
                      <option key={vt.value} value={vt.value}>{vt.label}</option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Purpose of Visit
                  <input
                    type="text"
                    value={purposeOfVisit}
                    onChange={(e) => setPurposeOfVisit(e.target.value)}
                    placeholder="e.g. Meeting / Maintenance"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Host Name <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="text"
                    value={hostName}
                    onChange={(e) => setHostName(e.target.value)}
                    placeholder="Who they are visiting"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700 sm:col-span-2">
                  Email <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="email"
                    value={visitorEmail}
                    onChange={(e) => setVisitorEmail(e.target.value)}
                    placeholder="visitor@example.com"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
              </div>
            )}

            {/* Mode: New Employee */}
            {mode === 'new_employee' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block text-xs font-medium text-ink-700 sm:col-span-2">
                  Full Name *
                  <input
                    type="text"
                    required
                    value={empName}
                    onChange={(e) => setEmpName(e.target.value)}
                    placeholder="e.g. Priya Sharma"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Department *
                  <select
                    value={empDepartmentId}
                    onChange={(e) => setEmpDepartmentId(e.target.value)}
                    disabled={loadingRefs || departments.length === 0}
                    className="mt-1 w-full rounded-lg border border-ink-300 bg-white px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100 disabled:bg-ink-100"
                  >
                    {departments.length === 0 ? (
                      <option value="">{loadingRefs ? 'Loading departments…' : 'No departments found'}</option>
                    ) : (
                      departments.map((d) => (
                        <option key={d.id} value={d.id}>{d.name}</option>
                      ))
                    )}
                  </select>
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Employee Code <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="text"
                    value={empCode}
                    onChange={(e) => setEmpCode(e.target.value)}
                    placeholder="Auto-generated if empty"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Phone Number <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="text"
                    value={empPhone}
                    onChange={(e) => setEmpPhone(e.target.value)}
                    placeholder="+91..."
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Designation <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="text"
                    value={empDesignation}
                    onChange={(e) => setEmpDesignation(e.target.value)}
                    placeholder="e.g. Engineer"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Employment Type
                  <select
                    value={employmentType}
                    onChange={(e) => setEmploymentType(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-ink-300 bg-white px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  >
                    {EMPLOYMENT_TYPES.map((t) => (
                      <option key={t.value} value={t.value}>{t.label}</option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs font-medium text-ink-700">
                  Email <span className="text-ink-400 font-normal">(optional)</span>
                  <input
                    type="email"
                    value={empEmail}
                    onChange={(e) => setEmpEmail(e.target.value)}
                    placeholder="Auto-generated if empty"
                    className="mt-1 w-full rounded-lg border border-ink-300 px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </label>
              </div>
            )}

            {/* Mode: Existing Employee */}
            {mode === 'existing_employee' && (
              <div className="space-y-2.5">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-400" aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Search existing employees"
                    value={empQuery}
                    onChange={(e) => setEmpQuery(e.target.value)}
                    placeholder="Search employees by name, code or phone…"
                    className="w-full rounded-lg border border-ink-300 pl-9 pr-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </div>
                <div className="max-h-56 overflow-y-auto rounded-xl border border-ink-200 divide-y divide-ink-100">
                  {empLoading ? (
                    <p className="p-4 text-center text-xs text-ink-500">Searching employees…</p>
                  ) : empResults.length === 0 ? (
                    <p className="p-4 text-center text-xs text-ink-500">No active employees found.</p>
                  ) : (
                    empResults.map((emp) => {
                      const active = selectedEmpId === emp.id;
                      return (
                        <button
                          key={emp.id}
                          type="button"
                          onClick={() => setSelectedEmpId(emp.id)}
                          aria-pressed={active}
                          className={`w-full flex items-center justify-between gap-3 px-3 py-2.5 text-left transition ${
                            active ? 'bg-brand-50 text-brand-900' : 'hover:bg-ink-50'
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink-900 truncate">{emp.full_name}</p>
                            <p className="text-xs text-ink-500 truncate">
                              {[emp.employee_code, emp.department?.name, emp.designation].filter(Boolean).join(' · ')}
                            </p>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${
                              emp.face_enrollment_status === 'enrolled'
                                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                : 'bg-amber-50 text-amber-700 border-amber-200'
                            }`}>
                              {emp.face_enrollment_status === 'enrolled' ? 'Face enrolled' : 'No face yet'}
                            </span>
                            {active && <CheckCircle2 className="h-4 w-4 text-brand-600" aria-hidden="true" />}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
                <p className="text-xs text-ink-500">
                  Their existing profile photo is kept; alert photo(s) are added as extra recognition samples.
                </p>
              </div>
            )}

            {/* Mode: Existing Visitor */}
            {mode === 'existing_visitor' && (
              <div className="space-y-2.5">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-400" aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Search existing visitors"
                    value={visQuery}
                    onChange={(e) => setVisQuery(e.target.value)}
                    placeholder="Search visitors by name, phone or email…"
                    className="w-full rounded-lg border border-ink-300 pl-9 pr-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                  />
                </div>
                <div className="max-h-48 overflow-y-auto rounded-xl border border-ink-200 divide-y divide-ink-100">
                  {visLoading ? (
                    <p className="p-4 text-center text-xs text-ink-500">Searching visitors…</p>
                  ) : visResults.length === 0 ? (
                    <p className="p-4 text-center text-xs text-ink-500">No visitors found.</p>
                  ) : (
                    visResults.map((vis) => {
                      const active = selectedVisId === vis.id;
                      return (
                        <button
                          key={vis.id}
                          type="button"
                          onClick={() => setSelectedVisId(vis.id)}
                          aria-pressed={active}
                          className={`w-full flex items-center justify-between gap-3 px-3 py-2.5 text-left transition ${
                            active ? 'bg-brand-50 text-brand-900' : 'hover:bg-ink-50'
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink-900 truncate">{vis.name}</p>
                            <p className="text-xs text-ink-500 truncate">
                              {[vis.phone, vis.email].filter(Boolean).join(' · ')}
                            </p>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${
                              vis.face_enrollment_status === 'enrolled'
                                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                : 'bg-amber-50 text-amber-700 border-amber-200'
                            }`}>
                              {vis.face_enrollment_status === 'enrolled' ? 'Face enrolled' : 'No face yet'}
                            </span>
                            {active && <CheckCircle2 className="h-4 w-4 text-brand-600" aria-hidden="true" />}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            )}

            {/* Visitor Check-in Options */}
            {(mode === 'new_visitor' || mode === 'existing_visitor') && (
              <div className="rounded-xl border border-ink-200 bg-ink-50/70 p-3 space-y-2.5">
                <label className="flex items-start gap-2.5 text-xs font-medium text-ink-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={checkInToday}
                    onChange={(e) => setCheckInToday(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-ink-300 text-brand-600 focus:ring-brand-500"
                  />
                  <span>
                    Check in as an active visitor immediately
                    <span className="block font-normal text-ink-500 mt-0.5">
                      Prevents repeat “not checked in” alerts when cameras see them again today.
                    </span>
                  </span>
                </label>
                {checkInToday && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pl-6">
                    <label className="block text-xs font-medium text-ink-700">
                      Allowed Location / Area
                      <select
                        value={allowedLocationId}
                        onChange={(e) => setAllowedLocationId(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-ink-300 bg-white px-2.5 py-1.5 text-xs text-ink-900"
                      >
                        {locations.length === 0 ? (
                          <option value="">Auto-detect from camera</option>
                        ) : (
                          locations.map((loc) => (
                            <option key={loc.id} value={loc.id}>
                              {[loc.name, loc.floor].filter(Boolean).join(' · ')}
                            </option>
                          ))
                        )}
                      </select>
                    </label>
                    <label className="block text-xs font-medium text-ink-700">
                      Valid Until
                      <input
                        type="date"
                        min={todayIso()}
                        value={toDate}
                        onChange={(e) => setToDate(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-ink-300 bg-white px-2.5 py-1.5 text-xs text-ink-900"
                      />
                    </label>
                  </div>
                )}
              </div>
            )}

            {/* Optional Additional CCTV Face Angles & Possibility Cases */}
            <div className="rounded-xl border border-ink-200 bg-ink-50/50 p-3 space-y-3">
              <div>
                <span className="text-xs font-semibold text-ink-800 flex items-center gap-1.5">
                  <Camera className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
                  More CCTV Angles & Conditions <span className="font-normal text-ink-500">({filledSlots} of {CCTV_ANGLE_OPTIONS.length} set)</span>
                </span>
                <p className="text-[11px] text-ink-500 mt-0.5">
                  {enrolledAlerts.length > 1
                    ? 'The selected alert photos are placed in these slots. Change a photo’s slot in the list above, remove one with ×, or upload a photo into an empty slot.'
                    : 'Upload extra views where CCTV commonly fails to recognize the same person (overhead, low-light IR, 3/4 turn, glasses/cap, far distance, or walking blur).'}
                </p>
              </div>

              <div className="space-y-2.5">
                {[
                  { id: 'head', title: 'Head angles' },
                  { id: 'cctv', title: 'Other CCTV conditions' },
                ].map((group) => (
                  <div key={group.id}>
                    <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-500 mb-1.5">{group.title}</p>
                    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                      {CCTV_ANGLE_OPTIONS.filter((opt) => opt.group === group.id).map((opt) => {
                        const Icon = ANGLE_ICONS[opt.key] || Camera;
                        const entry = faceAngles[opt.key];
                        const slotAlert = alertBySlot[opt.key];
                        return (
                          <div
                            key={opt.key}
                            className={`relative flex flex-col items-center justify-between gap-1 rounded-lg border p-1.5 bg-white ${
                              entry || slotAlert ? 'border-emerald-300' : 'border-dashed border-ink-300'
                            }`}
                          >
                            <div className="flex items-center gap-1 text-[10px] font-semibold text-ink-700 text-center leading-tight min-h-[1.75rem]">
                              <Icon className="h-3 w-3 shrink-0 text-ink-400" aria-hidden="true" />
                              <span>{opt.label}</span>
                            </div>
                            {slotAlert ? (
                              <div className="relative h-12 w-12 overflow-hidden rounded-md border border-ink-200">
                                <img
                                  src={toImageSrc(slotAlert.annotatedImageBase64)}
                                  alt={`${opt.label} from alert`}
                                  title={`From alert · ${slotAlert.cameraName || slotAlert.where || 'CCTV'}`}
                                  className="h-full w-full object-cover"
                                />
                                <span className="absolute bottom-0 inset-x-0 bg-brand-600/90 text-[8px] font-semibold text-white text-center leading-tight py-px">
                                  Alert
                                </span>
                                <button
                                  type="button"
                                  aria-label={`Remove alert photo from ${opt.label}`}
                                  onClick={() => setAlertSlot(slotAlert.id, 'auto')}
                                  className="absolute right-0.5 top-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-red-600 text-white hover:bg-red-700"
                                >
                                  <X className="h-2.5 w-2.5" />
                                </button>
                              </div>
                            ) : entry?.image ? (
                              <div className="relative h-12 w-12 overflow-hidden rounded-md border border-ink-200">
                                <img
                                  src={toDataUrl(entry.image)}
                                  alt={`${opt.label} sample`}
                                  className="h-full w-full object-cover"
                                />
                                <button
                                  type="button"
                                  aria-label={`Remove ${opt.label} angle`}
                                  onClick={() => setFaceAngles((prev) => {
                                    const next = { ...prev };
                                    delete next[opt.key];
                                    return next;
                                  })}
                                  className="absolute right-0.5 top-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-red-600 text-white hover:bg-red-700"
                                >
                                  <X className="h-2.5 w-2.5" />
                                </button>
                              </div>
                            ) : (
                              <label className="flex h-12 w-full cursor-pointer flex-col items-center justify-center gap-0.5 rounded-md bg-ink-50 text-[10px] font-medium text-ink-500 hover:bg-ink-100 hover:text-ink-800">
                                <Upload className="h-3 w-3" aria-hidden="true" />
                                <span>Upload</span>
                                <input
                                  type="file"
                                  accept="image/*"
                                  aria-label={`Upload ${opt.label} photo`}
                                  className="sr-only"
                                  onChange={(e) => {
                                    const file = e.target.files?.[0];
                                    if (!file) return;
                                    const reader = new FileReader();
                                    reader.onload = () => {
                                      if (typeof reader.result === 'string') {
                                        setFaceAngles((prev) => ({
                                          ...prev,
                                          [opt.key]: { image: reader.result, check: null },
                                        }));
                                        setEnrollFace(true);
                                      }
                                    };
                                    reader.readAsDataURL(file);
                                    e.target.value = '';
                                  }}
                                />
                              </label>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              <div className="border-t border-ink-200 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAngleCapture((v) => !v)}
                  className="text-[11px] font-semibold text-brand-700 hover:text-brand-900 underline underline-offset-2"
                >
                  {showAngleCapture
                    ? 'Hide desk camera capture'
                    : 'Capture live from desk camera (only if this person is physically in front of you — not for security staff)'}
                </button>
                {showAngleCapture && (
                  <div className="mt-2 rounded-xl border border-ink-200 bg-white p-3">
                    <FaceAngleCapture
                      straightPhoto={
                        alertsWithPhotos.find((a) => a.id === primaryAlertId)?.annotatedImageBase64
                        || alertsWithPhotos[0]?.annotatedImageBase64
                        || null
                      }
                      value={faceAngles}
                      onChange={(next) => {
                        setFaceAngles((prev) => ({ ...prev, ...next }));
                        // A live capture replaces an alert photo in the same slot
                        setAlertAngleTags((prev) => Object.fromEntries(
                          Object.entries(prev).map(([id, tag]) => [id, next[tag]?.image ? 'auto' : tag])
                        ));
                        setEnrollFace(true);
                      }}
                      onDone={() => setShowAngleCapture(false)}
                    />
                  </div>
                )}
              </div>

              {Object.keys(faceAngles).length > 0 && (
                <p className="text-[11px] font-medium text-emerald-700">
                  {Object.keys(faceAngles).length} additional angle{Object.keys(faceAngles).length === 1 ? '' : 's'} ready to enroll with this {mode.includes('employee') ? 'employee' : 'visitor'}.
                </p>
              )}
            </div>

            {/* Common Enrollment & Review Checkboxes */}
            <div className="space-y-2 border-t border-ink-100 pt-3">
              {alertsWithPhotos.length > 0 && (
                <label className="flex items-start gap-2.5 text-xs font-medium text-ink-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={enrollFace}
                    onChange={(e) => setEnrollFace(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-ink-300 text-brand-600 focus:ring-brand-500"
                  />
                  <span className="flex items-start gap-1.5">
                    <Sparkles className="h-3.5 w-3.5 text-brand-600 shrink-0 mt-0.5" aria-hidden="true" />
                    <span>
                      Enroll selected photo{alertsWithPhotos.length === 1 ? '' : 's'} for face recognition
                      <span className="block font-normal text-ink-500 mt-0.5">
                        Teaches cameras to recognize this person so future appearances don’t trigger unknown alerts.
                      </span>
                    </span>
                  </span>
                </label>
              )}
              <label className="flex items-center gap-2.5 text-xs font-medium text-ink-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={markReviewed}
                  onChange={(e) => setMarkReviewed(e.target.checked)}
                  className="h-4 w-4 rounded border-ink-300 text-brand-600 focus:ring-brand-500"
                />
                <span>Also mark {alerts.length === 1 ? 'this alert' : `all ${alerts.length} selected alerts`} as reviewed</span>
              </label>
            </div>
          </div>

          {/* Footer */}
          <div className="flex items-center justify-end gap-2 border-t border-ink-200 bg-ink-50/50 px-5 py-3">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="ah-btn ah-btn-secondary ah-btn-sm"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="ah-btn ah-btn-primary ah-btn-sm"
            >
              {submitting ? 'Saving…' : 'Save & Apply'}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};

AlertAssignModal.propTypes = {
  open: PropTypes.bool.isRequired,
  organizationId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  alerts: PropTypes.array.isRequired,
  initialMode: PropTypes.oneOf(['new_visitor', 'new_employee', 'existing_employee', 'existing_visitor']),
  onClose: PropTypes.func.isRequired,
  onAssigned: PropTypes.func,
};

export default AlertAssignModal;
