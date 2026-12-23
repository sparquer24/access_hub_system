import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import {
  AlertTriangle, Camera as CameraIcon, Check, CheckCircle2, ChevronLeft, ChevronRight,
  Clock, Download, Eye, Info, LayoutGrid, List, MapPin, RefreshCw, Search, ShieldAlert,
  Trash2, UserCheck, UserPlus, UserRound, Users, X,
} from 'lucide-react';
import { visitorService } from '../../../services/visitorService';
import { socketService } from '../../../services/socketService';
import { useToast } from '../../../contexts/ToastContext';
import Loader from '../../common/Loader';
import AlertAssignModal from './AlertAssignModal';
import { useHelpFocus } from '../../help/HelpContext';
import {
  CATEGORIES,
  ENROLLMENT_BADGES,
  VIEWS,
  canAssignAlert,
  extractAlerts,
  getSeverityStyles,
  reviewedLine,
  toImageSrc,
  toUiAlert,
} from './alertUtils';

const PAGE_SIZE = 60;

const OrganizationAlertsTab = ({
  organizationId,
  onAlertCountChange,
  canClean = false,
  canAssign = true,
  focusAlertId = null,
  onFocusDone,
}) => {
  const { success, error: showError } = useToast();
  const [alerts, setAlerts] = useState([]);
  const [total, setTotal] = useState(0);
  const [openCount, setOpenCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);

  // Filters
  const [view, setView] = useState('open');
  const [category, setCategory] = useState('');
  const [severity, setSeverity] = useState('');
  const [personType, setPersonType] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [layout, setLayout] = useState('grid'); // 'grid' | 'table'

  // Selection & bulk actions
  const [selectedIds, setSelectedIds] = useState([]);
  const [handlingIds, setHandlingIds] = useState({});
  const [bulkBusy, setBulkBusy] = useState(false);

  // Photo viewer & assignment modal
  const [previewId, setPreviewId] = useState(null);
  const [assignModal, setAssignModal] = useState({ open: false, alerts: [], mode: 'new_visitor' });
  // Help explains the ticked alerts, then the Identify dialog when it opens
  useHelpFocus('alerts.selection', selectedIds.length > 0, { count: selectedIds.length });
  useHelpFocus('alerts.assign', assignModal.open);
  const [highlightId, setHighlightId] = useState(null);

  const requestId = useRef(0);
  const listedRef = useRef(0);
  useEffect(() => { listedRef.current = alerts.length; }, [alerts]);

  const filtered = Boolean(category || severity || personType || from || to || query);
  const clearFilters = () => {
    setCategory('');
    setSeverity('');
    setPersonType('');
    setFrom('');
    setTo('');
    setSearch('');
    setQuery('');
  };

  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    setSelectedIds([]);
  }, [organizationId, view, category, severity, personType, from, to, query]);

  const refreshOpenCount = useCallback(async () => {
    if (!organizationId) return;
    try {
      const response = await visitorService.getAlerts(organizationId, { status: 'open', count_only: true });
      const count = Number(response?.data?.count) || 0;
      setOpenCount(count);
      onAlertCountChange?.(count);
    } catch {
      // Badge catches up on next poll
    }
  }, [organizationId, onAlertCountChange]);

  const loadAlerts = useCallback(async ({ silent = false, more = false } = {}) => {
    if (!organizationId) return;
    const id = ++requestId.current;
    try {
      if (more) setLoadingMore(true);
      else if (!silent) setLoading(true);
      const response = await visitorService.getAlerts(organizationId, {
        status: view,
        ...(category && { alert_types: CATEGORIES[category].join(',') }),
        ...(severity && { severity }),
        ...(personType && { person_type: personType }),
        ...(query && { q: query }),
        ...(from && { org_from: from }),
        ...(to && { org_to: to }),
        limit: PAGE_SIZE,
        offset: more ? listedRef.current : 0,
      });
      if (id !== requestId.current) return;
      const rows = extractAlerts(response).map((a) => toUiAlert(a, response?.data?.timezone));
      const count = Number(response?.data?.total ?? rows.length) || 0;
      setAlerts((prev) => (more ? [...prev, ...rows.filter((r) => !prev.some((p) => p.id === r.id))] : rows));
      setTotal(count);
      if (!more) {
        setSelectedIds((ids) => ids.filter((selId) => rows.some((r) => r.id === selId)));
      }
      if (view === 'open' && !filtered) {
        setOpenCount(count);
        onAlertCountChange?.(count);
      } else {
        refreshOpenCount();
      }
    } catch (err) {
      if (id !== requestId.current) return;
      console.error('Failed to fetch alerts:', err);
      showError('Failed to fetch alerts');
      if (!more) setAlerts([]);
    } finally {
      if (id === requestId.current) {
        setLoadingMore(false);
        setLoading(false);
      }
    }
  }, [organizationId, view, category, severity, personType, query, from, to, filtered, onAlertCountChange, refreshOpenCount, showError]);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  useEffect(() => {
    if (!organizationId) return undefined;
    socketService.connect(organizationId);
    const subTimer = setTimeout(() => {
      socketService.subscribeToAlerts(organizationId);
    }, 300);
    const onRealtime = (payload) => {
      if (!payload?.id) return;
      loadAlerts({ silent: true });
    };
    socketService.on('new_alert', onRealtime);
    socketService.on('alert_handled', onRealtime);
    return () => {
      clearTimeout(subTimer);
      socketService.off('new_alert', onRealtime);
      socketService.off('alert_handled', onRealtime);
    };
  }, [organizationId, loadAlerts]);

  useEffect(() => {
    if (!focusAlertId) return;
    setHighlightId(focusAlertId);
    clearFilters();
    setView('open');
    onFocusDone?.();
    const timer = setTimeout(() => setHighlightId(null), 6000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusAlertId]);

  const selectedAlerts = useMemo(
    () => alerts.filter((a) => selectedIds.includes(a.id)),
    [alerts, selectedIds]
  );

  const assignableSelected = useMemo(
    () => selectedAlerts.filter(canAssignAlert),
    [selectedAlerts]
  );

  const allVisibleSelected = alerts.length > 0 && alerts.every((a) => selectedIds.includes(a.id));
  const someUnhandledSelected = selectedAlerts.some((a) => !a.isReviewed);
  const canDeleteSelectedPhotos = canClean
    && selectedAlerts.length > 0
    && selectedAlerts.length <= 50
    && selectedAlerts.every((a) => a.isReviewed && a.annotatedImageBase64);

  const toggleSelect = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const toggleSelectAll = () => {
    if (allVisibleSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(alerts.map((a) => a.id));
    }
  };

  const stats = useMemo(() => {
    const critical = alerts.filter((a) => a.severity === 'critical').length;
    const unknown = alerts.filter((a) => a.personType === 'unknown').length;
    const reviewed = alerts.filter((a) => a.isReviewed).length;
    return { critical, unknown, reviewed };
  }, [alerts]);

  const handleMarkReviewed = async (alertId) => {
    if (!organizationId || !alertId) return;
    setHandlingIds((prev) => ({ ...prev, [alertId]: true }));
    try {
      await visitorService.acknowledgeAlert(organizationId, alertId);
      success('Alert marked as reviewed');
      setSelectedIds((prev) => prev.filter((id) => id !== alertId));
      await loadAlerts({ silent: true });
    } catch {
      showError('Could not mark alert as reviewed. Please try again.');
    } finally {
      setHandlingIds((prev) => {
        const next = { ...prev };
        delete next[alertId];
        return next;
      });
    }
  };

  const handleBulkReview = async () => {
    const toReview = selectedAlerts.filter((a) => !a.isReviewed).map((a) => a.id);
    if (toReview.length === 0) return;
    setBulkBusy(true);
    try {
      const res = await visitorService.bulkAcknowledgeAlerts(organizationId, toReview);
      const count = res?.data?.updated ?? toReview.length;
      success(`${count} alert${count === 1 ? '' : 's'} marked as reviewed`);
      setSelectedIds([]);
      await loadAlerts({ silent: true });
    } catch (err) {
      showError(err?.response?.data?.message || 'Could not mark selected alerts as reviewed.');
    } finally {
      setBulkBusy(false);
    }
  };

  const handleDeletePhotos = async () => {
    if (!canDeleteSelectedPhotos) return;
    if (!window.confirm(
      `Permanently delete ${selectedIds.length} selected reviewed alert photo(s)? Linked floor logs may lose their photo. Event history will remain.`
    )) return;
    setBulkBusy(true);
    try {
      await visitorService.clearReviewedPhotos(organizationId, selectedIds);
      success('Reviewed photos deleted. Event history retained.');
      setSelectedIds([]);
      await loadAlerts({ silent: true });
    } catch {
      showError('Could not delete photos. Refresh and try again.');
    } finally {
      setBulkBusy(false);
    }
  };

  const openAssign = (targetAlerts, mode = 'new_visitor') => {
    const eligible = (targetAlerts || []).filter(canAssignAlert);
    if (eligible.length === 0) {
      showError('Only unidentified person alerts with a captured face photo can be assigned.');
      return;
    }
    setAssignModal({ open: true, alerts: eligible, mode });
  };

  const handleAssigned = async (result) => {
    const extra = [];
    if (result?.enrollment_started) extra.push('face enrollment started');
    if (result?.visit_created) extra.push('checked in for today');
    const suffix = extra.length ? ` (${extra.join(', ')})` : '';
    success(`Assigned ${result?.alerts_updated || 1} alert(s) to ${result?.person_name || 'person'}${suffix}.`);
    setSelectedIds([]);
    await loadAlerts({ silent: true });
  };

  const renderPersonBadge = (alert) => {
    if (alert.personType === 'employee') {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 border border-indigo-200 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
          <UserCheck className="h-3 w-3" aria-hidden="true" /> Employee
        </span>
      );
    }
    if (alert.personType === 'visitor') {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-teal-50 border border-teal-200 px-2 py-0.5 text-[11px] font-medium text-teal-700">
          <UserPlus className="h-3 w-3" aria-hidden="true" /> Visitor
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-ink-100 border border-ink-200 px-2 py-0.5 text-[11px] font-medium text-ink-600">
        <UserRound className="h-3 w-3" aria-hidden="true" /> Unknown
      </span>
    );
  };

  const renderEnrollmentBadge = (alert) => {
    const meta = ENROLLMENT_BADGES[alert.personEnrollmentStatus];
    if (!meta || alert.personType === 'unknown') return null;
    return (
      <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.className}`}>
        {meta.label}
      </span>
    );
  };

  return (
    <div className="space-y-4 animate-fade-in">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-xl font-bold text-ink-900 flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-red-600" aria-hidden="true" />
            Alerts Center
          </h2>
          <p className="text-sm text-ink-500 mt-0.5">
            Review camera alerts, take bulk actions, or convert unknown faces into visitors and employees so cameras stop raising repeat alerts.
          </p>
        </div>
        <button
          type="button"
          onClick={() => loadAlerts()}
          disabled={loading}
          className="ah-btn ah-btn-secondary ah-btn-sm"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {/* Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-xl border border-red-200 bg-red-50/70 p-3">
          <p className="text-xs font-medium text-red-700">To review (total)</p>
          <p className="mt-1 font-display text-2xl font-bold tabular text-red-900">{openCount}</p>
        </div>
        <div className="rounded-xl border border-ink-200 bg-white p-3">
          <p className="text-xs font-medium text-ink-500">Critical (loaded)</p>
          <p className="mt-1 font-display text-2xl font-bold tabular text-ink-900">{stats.critical}</p>
        </div>
        <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
          <p className="text-xs font-medium text-amber-800">Unknown faces (loaded)</p>
          <p className="mt-1 font-display text-2xl font-bold tabular text-amber-900">{stats.unknown}</p>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
          <p className="text-xs font-medium text-emerald-700">
            {view === 'reviewed' ? 'Reviewed (total)' : 'Reviewed (loaded)'}
          </p>
          <p className="mt-1 font-display text-2xl font-bold tabular text-emerald-900">
            {view === 'reviewed' ? total : stats.reviewed}
          </p>
        </div>
      </div>

      {/* Guidance Banner */}
      <div className="flex items-start gap-2.5 rounded-xl border border-brand-200 bg-brand-50/60 px-3.5 py-2.5 text-xs text-brand-900">
        <Info className="h-4 w-4 text-brand-600 shrink-0 mt-0.5" aria-hidden="true" />
        <p>
          <strong>Why do alerts repeat?</strong> Marking an unknown alert as reviewed only clears that single sighting.
          Select one or more photos of the same person and click <strong>Make Visitor</strong>, <strong>Make Employee</strong>, or <strong>Link Existing</strong> to enroll their face so cameras recognize them next time.
        </p>
      </div>

      {/* Filters & Controls */}
      <div className="rounded-xl border border-ink-200 bg-white p-3 space-y-3" data-help-target="alerts.list">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="tablist" aria-label="Alert status" className="inline-flex rounded-lg bg-ink-100 p-0.5">
            {VIEWS.map((v) => (
              <button
                key={v.id}
                type="button"
                role="tab"
                aria-selected={view === v.id}
                onClick={() => setView(v.id)}
                className={`h-8 px-3 rounded-md text-xs font-semibold transition ${
                  view === v.id ? 'bg-white text-ink-900 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-700 cursor-pointer select-none px-2 py-1 rounded-lg hover:bg-ink-50">
              <input
                type="checkbox"
                checked={allVisibleSelected}
                onChange={toggleSelectAll}
                disabled={alerts.length === 0}
                className="h-4 w-4 rounded border-ink-300 text-brand-600 focus:ring-brand-500"
              />
              Select all ({alerts.length})
            </label>

            <div className="inline-flex rounded-lg border border-ink-200 bg-ink-50 p-0.5" role="group" aria-label="View layout">
              <button
                type="button"
                onClick={() => setLayout('grid')}
                aria-pressed={layout === 'grid'}
                title="Card grid view"
                className={`flex h-7 w-7 items-center justify-center rounded-md transition ${
                  layout === 'grid' ? 'bg-white text-brand-600 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                }`}
              >
                <LayoutGrid className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setLayout('table')}
                aria-pressed={layout === 'table'}
                title="Table view"
                className={`flex h-7 w-7 items-center justify-center rounded-md transition ${
                  layout === 'table' ? 'bg-white text-brand-600 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                }`}
              >
                <List className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-400" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search alerts"
              placeholder="Search name, code or phone"
              maxLength={120}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-9 w-full rounded-lg border border-ink-200 pl-8 pr-3 text-xs text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
            />
          </div>
          <select
            aria-label="Filter by category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="h-9 rounded-lg border border-ink-200 bg-white px-2 text-xs text-ink-800"
          >
            <option value="">All categories</option>
            {Object.keys(CATEGORIES).map((name) => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
          <select
            aria-label="Filter by severity"
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="h-9 rounded-lg border border-ink-200 bg-white px-2 text-xs text-ink-800"
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>
          <select
            aria-label="Filter by person type"
            value={personType}
            onChange={(e) => setPersonType(e.target.value)}
            className="h-9 rounded-lg border border-ink-200 bg-white px-2 text-xs text-ink-800"
          >
            <option value="">All people</option>
            <option value="unknown">Unknown only</option>
            <option value="visitor">Visitors</option>
            <option value="employee">Employees</option>
          </select>
          <div className="flex items-center gap-1.5">
            <input
              type="date"
              aria-label="From date"
              value={from}
              onChange={(e) => {
                setFrom(e.target.value);
                if (e.target.value && (!to || to < e.target.value)) setTo(e.target.value);
              }}
              className="h-9 min-w-0 flex-1 rounded-lg border border-ink-200 px-1.5 text-xs text-ink-800"
            />
            <input
              type="date"
              aria-label="Through date"
              value={to}
              onChange={(e) => {
                setTo(e.target.value);
                if (e.target.value && from > e.target.value) setFrom(e.target.value);
              }}
              className="h-9 min-w-0 flex-1 rounded-lg border border-ink-200 px-1.5 text-xs text-ink-800"
            />
          </div>
        </div>

        {(filtered || search) && (
          <div className="flex items-center justify-between text-xs text-ink-500">
            <span>Showing {alerts.length} of {total} matching alert{total === 1 ? '' : 's'} (org timezone dates)</span>
            <button type="button" onClick={clearFilters} className="font-semibold text-brand-600 hover:text-brand-800 underline">
              Clear filters
            </button>
          </div>
        )}
      </div>

      {/* Bulk Action Bar */}
      {selectedIds.length > 0 && (
        <div
          role="region"
          aria-label="Bulk alert actions"
          className="sticky top-16 z-20 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-brand-300 bg-brand-50 px-3.5 py-2.5 shadow-md"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-brand-900">
            <span className="inline-flex h-6 min-w-[1.5rem] items-center justify-center rounded-full bg-brand-600 px-2 text-xs text-white">
              {selectedIds.length}
            </span>
            <span>selected</span>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="ml-1 text-xs font-medium text-brand-700 underline hover:text-brand-950"
            >
              Clear
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {someUnhandledSelected && (
              <button
                type="button"
                onClick={handleBulkReview}
                disabled={bulkBusy}
                className="ah-btn ah-btn-sm bg-emerald-600 text-white border border-emerald-600 hover:bg-emerald-700 disabled:opacity-60"
              >
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Mark reviewed
              </button>
            )}
            {canAssign && (
              assignableSelected.length > 0 ? (
                <>
                  <button
                    type="button"
                    onClick={() => openAssign(assignableSelected, 'new_visitor')}
                    disabled={bulkBusy}
                    className="ah-btn ah-btn-secondary ah-btn-sm"
                  >
                    <UserPlus className="h-3.5 w-3.5" aria-hidden="true" />
                    Make Visitor{assignableSelected.length < selectedAlerts.length ? ` (${assignableSelected.length})` : ''}
                  </button>
                  <button
                    type="button"
                    onClick={() => openAssign(assignableSelected, 'new_employee')}
                    disabled={bulkBusy}
                    className="ah-btn ah-btn-secondary ah-btn-sm"
                  >
                    <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    Make Employee{assignableSelected.length < selectedAlerts.length ? ` (${assignableSelected.length})` : ''}
                  </button>
                  <button
                    type="button"
                    onClick={() => openAssign(assignableSelected, 'existing_employee')}
                    disabled={bulkBusy}
                    className="ah-btn ah-btn-secondary ah-btn-sm"
                  >
                    <Users className="h-3.5 w-3.5" aria-hidden="true" />
                    Link Existing{assignableSelected.length < selectedAlerts.length ? ` (${assignableSelected.length})` : ''}
                  </button>
                </>
              ) : (
                <span className="text-xs font-medium text-ink-600 px-1">
                  No unidentified face alerts selected to assign
                </span>
              )
            )}
            {canDeleteSelectedPhotos && (
              <button
                type="button"
                onClick={handleDeletePhotos}
                disabled={bulkBusy}
                className="ah-btn ah-btn-sm bg-white text-red-600 border border-red-200 hover:bg-red-50 disabled:opacity-60"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Delete photos
              </button>
            )}
          </div>
        </div>
      )}

      {/* Content */}
      {loading ? (
        <div className="py-16 flex justify-center rounded-xl border border-ink-200 bg-white">
          <Loader size="medium" text="Loading alerts..." />
        </div>
      ) : alerts.length === 0 ? (
        <div className="py-16 text-center rounded-xl border border-ink-200 bg-white">
          <CheckCircle2 className="h-10 w-10 text-emerald-500 mx-auto mb-2" aria-hidden="true" />
          <p className="text-sm font-semibold text-ink-800">
            {filtered ? 'No alerts match these filters.'
              : view === 'open' ? 'All clear. Nothing to review right now.'
              : view === 'reviewed' ? 'No reviewed alerts yet.' : 'No alerts recorded yet.'}
          </p>
        </div>
      ) : layout === 'grid' ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {alerts.map((alert) => {
            const styles = getSeverityStyles(alert.severity);
            const hasImage = Boolean(alert.annotatedImageBase64);
            const isSelected = selectedIds.includes(alert.id);
            const busy = Boolean(handlingIds[alert.id]);

            return (
              <article
                key={alert.id}
                className={`rounded-xl border border-l-4 transition shadow-sm bg-white overflow-hidden flex flex-col ${
                  alert.isReviewed ? 'border-l-emerald-400 bg-ink-50/30' : styles.border
                } ${
                  isSelected ? 'border-brand-400 ring-2 ring-brand-200' : 'border-ink-200'
                } ${
                  highlightId === alert.id ? 'ring-2 ring-red-500 ring-offset-1' : ''
                }`}
              >
                <div className="p-3 flex gap-3 flex-1">
                  {/* Photo + checkbox */}
                  <div className="relative shrink-0">
                    <button
                      type="button"
                      onClick={() => hasImage && setPreviewId(alert.id)}
                      disabled={!hasImage}
                      className={`h-24 w-24 overflow-hidden rounded-xl border border-ink-200 bg-ink-50 flex items-center justify-center ${
                        hasImage ? 'cursor-zoom-in hover:ring-2 hover:ring-brand-300' : ''
                      }`}
                      aria-label={hasImage ? 'Enlarge alert photo' : 'No photo available'}
                    >
                      {hasImage ? (
                        <img
                          src={toImageSrc(alert.annotatedImageBase64)}
                          alt={alert.visitorName || 'Alert snapshot'}
                          className="h-full w-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        <UserRound className="h-8 w-8 text-ink-300" aria-hidden="true" />
                      )}
                    </button>
                    <label
                      className="absolute top-1.5 left-1.5 flex h-6 w-6 cursor-pointer items-center justify-center rounded-md bg-white/95 shadow border border-ink-300"
                      title="Select alert"
                    >
                      <input
                        type="checkbox"
                        aria-label={`Select alert ${alert.visitorName || alert.id}`}
                        checked={isSelected}
                        onChange={() => toggleSelect(alert.id)}
                        className="h-3.5 w-3.5 rounded border-ink-300 text-brand-600 focus:ring-brand-500"
                      />
                    </label>
                  </div>

                  {/* Metadata */}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`text-[11px] px-1.5 py-0.5 rounded-full border font-semibold capitalize ${styles.badge}`}>
                        {alert.severity}
                      </span>
                      {renderPersonBadge(alert)}
                      {renderEnrollmentBadge(alert)}
                    </div>
                    <h3 className="text-sm font-bold text-ink-900 truncate" title={alert.visitorName || alert.typeLabel}>
                      {alert.visitorName || alert.typeLabel}
                    </h3>
                    <p className="text-xs font-medium text-ink-600 capitalize truncate">{alert.typeLabel}</p>
                    {alert.reasonLabel && (
                      <p className="text-xs text-red-700 break-words">{alert.reasonLabel}</p>
                    )}
                    <p className="text-[11px] text-ink-500 flex items-center gap-1">
                      <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
                      <span className="truncate">
                        {alert.alertTimeLabel}
                        {alert.sightings > 1 ? ` · ${alert.sightings}×` : ''}
                      </span>
                    </p>
                    {(alert.where || alert.cameraName) && (
                      <p className="text-[11px] text-ink-600 flex items-center gap-1 truncate">
                        {alert.where ? <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" /> : <CameraIcon className="h-3 w-3 shrink-0" aria-hidden="true" />}
                        <span className="truncate">{[alert.where, alert.cameraName].filter(Boolean).join(' · ')}</span>
                      </p>
                    )}
                  </div>
                </div>

                {/* Card footer actions */}
                <div className="border-t border-ink-100 bg-ink-50/40 px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                  {alert.isReviewed ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 truncate">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="truncate">{reviewedLine(alert)}</span>
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleMarkReviewed(alert.id)}
                      disabled={busy}
                      className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-white px-2.5 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                    >
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                      {busy ? 'Saving…' : 'Review'}
                    </button>
                  )}

                  {canAssign && canAssignAlert(alert) && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => openAssign([alert], 'new_visitor')}
                        className="rounded-lg border border-ink-200 bg-white px-2 py-1 text-[11px] font-semibold text-ink-700 hover:bg-ink-100"
                        title="Register as visitor"
                      >
                        Visitor
                      </button>
                      <button
                        type="button"
                        onClick={() => openAssign([alert], 'new_employee')}
                        className="rounded-lg border border-ink-200 bg-white px-2 py-1 text-[11px] font-semibold text-ink-700 hover:bg-ink-100"
                        title="Register as new employee"
                      >
                        Employee
                      </button>
                      <button
                        type="button"
                        onClick={() => openAssign([alert], 'existing_employee')}
                        className="rounded-lg border border-brand-200 bg-brand-50 px-2 py-1 text-[11px] font-semibold text-brand-700 hover:bg-brand-100"
                        title="Link to existing employee or visitor"
                      >
                        Link
                      </button>
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        /* Table layout */
        <div className="overflow-x-auto rounded-xl border border-ink-200 bg-white">
          <table className="min-w-full divide-y divide-ink-200 text-sm">
            <thead className="bg-ink-50 text-left text-xs font-semibold uppercase tracking-wider text-ink-500">
              <tr>
                <th className="w-10 px-3 py-2.5">
                  <input
                    type="checkbox"
                    aria-label="Select all alerts in table"
                    checked={allVisibleSelected}
                    onChange={toggleSelectAll}
                    className="h-4 w-4 rounded border-ink-300 text-brand-600"
                  />
                </th>
                <th className="px-3 py-2.5">Person</th>
                <th className="px-3 py-2.5">Issue</th>
                <th className="px-3 py-2.5">Where / Camera</th>
                <th className="px-3 py-2.5">Time</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-100">
              {alerts.map((alert) => {
                const styles = getSeverityStyles(alert.severity);
                const hasImage = Boolean(alert.annotatedImageBase64);
                const isSelected = selectedIds.includes(alert.id);
                const busy = Boolean(handlingIds[alert.id]);
                return (
                  <tr
                    key={alert.id}
                    className={`transition ${isSelected ? 'bg-brand-50/60' : 'hover:bg-ink-50/60'}`}
                  >
                    <td className="px-3 py-2.5">
                      <input
                        type="checkbox"
                        aria-label={`Select alert ${alert.visitorName || alert.id}`}
                        checked={isSelected}
                        onChange={() => toggleSelect(alert.id)}
                        className="h-4 w-4 rounded border-ink-300 text-brand-600"
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2.5">
                        <button
                          type="button"
                          onClick={() => hasImage && setPreviewId(alert.id)}
                          disabled={!hasImage}
                          className="h-10 w-10 shrink-0 overflow-hidden rounded-lg border border-ink-200 bg-ink-50 flex items-center justify-center"
                        >
                          {hasImage ? (
                            <img src={toImageSrc(alert.annotatedImageBase64)} alt="" className="h-full w-full object-cover" loading="lazy" />
                          ) : (
                            <UserRound className="h-4 w-4 text-ink-300" aria-hidden="true" />
                          )}
                        </button>
                        <div className="min-w-0">
                          <p className="font-semibold text-ink-900 truncate max-w-[11rem]">{alert.visitorName || alert.typeLabel}</p>
                          <div className="mt-0.5 flex flex-wrap gap-1">
                            {renderPersonBadge(alert)}
                            {renderEnrollmentBadge(alert)}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold capitalize ${styles.badge}`}>
                        {alert.severity}
                      </span>
                      <p className="text-xs font-medium text-ink-800 mt-0.5 capitalize">{alert.typeLabel}</p>
                      {alert.reasonLabel && <p className="text-[11px] text-red-700">{alert.reasonLabel}</p>}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-ink-600">
                      <p className="font-medium text-ink-800">{alert.where || '—'}</p>
                      <p>{alert.cameraName || ''}</p>
                    </td>
                    <td className="px-3 py-2.5 text-xs text-ink-600 whitespace-nowrap">
                      <p>{alert.alertTimeLabel}</p>
                      {alert.sightings > 1 && <p className="text-ink-400">Seen {alert.sightings}×</p>}
                    </td>
                    <td className="px-3 py-2.5 text-xs">
                      {alert.isReviewed ? (
                        <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Reviewed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" /> Open
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        {!alert.isReviewed && (
                          <button
                            type="button"
                            onClick={() => handleMarkReviewed(alert.id)}
                            disabled={busy}
                            className="rounded-lg border border-emerald-200 bg-white px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                          >
                            {busy ? '…' : 'Review'}
                          </button>
                        )}
                        {canAssign && canAssignAlert(alert) && (
                          <button
                            type="button"
                            onClick={() => openAssign([alert], 'new_visitor')}
                            className="rounded-lg border border-brand-200 bg-brand-50 px-2 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-100"
                          >
                            Identify
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {!loading && alerts.length < total && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={() => loadAlerts({ more: true })}
            disabled={loadingMore}
            className="ah-btn ah-btn-secondary ah-btn-sm"
          >
            {loadingMore ? 'Loading…' : `Load more (${total - alerts.length} remaining)`}
          </button>
        </div>
      )}

      {/* Photo Preview Modal */}
      <TabPhotoViewer
        alerts={alerts}
        previewId={previewId}
        onChange={setPreviewId}
        onReview={handleMarkReviewed}
        onAssign={(alert) => {
          setPreviewId(null);
          openAssign([alert], 'new_visitor');
        }}
        canAssign={canAssign}
        reviewing={handlingIds}
      />

      {/* Assign / Convert Modal */}
      <AlertAssignModal
        open={assignModal.open}
        organizationId={organizationId}
        alerts={assignModal.alerts}
        initialMode={assignModal.mode}
        onClose={() => setAssignModal((prev) => ({ ...prev, open: false }))}
        onAssigned={handleAssigned}
      />
    </div>
  );
};

const TabPhotoViewer = ({ alerts, previewId, onChange, onReview, onAssign, canAssign, reviewing }) => {
  const withPhotos = alerts.filter((a) => a.annotatedImageBase64);
  const index = withPhotos.findIndex((a) => a.id === previewId);
  const alert = index >= 0 ? withPhotos[index] : null;
  const close = useCallback(() => onChange(null), [onChange]);
  const go = useCallback((step) => {
    const next = withPhotos[index + step];
    if (index >= 0 && next) onChange(next.id);
  }, [index, withPhotos, onChange]);

  useEffect(() => {
    if (!alert) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') close();
      if (e.key === 'ArrowRight') go(1);
      if (e.key === 'ArrowLeft') go(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [alert, close, go]);

  if (!alert) return null;
  const src = toImageSrc(alert.annotatedImageBase64);
  const busy = Boolean(reviewing[alert.id]);

  const download = () => {
    const a = document.createElement('a');
    a.href = src;
    a.download = `alert-${alert.id}.${src.startsWith('data:image/webp') ? 'webp' : 'jpg'}`;
    a.click();
  };

  return createPortal(
    <div className="fixed inset-0 z-[1020] flex items-center justify-center bg-black/80 sm:p-6" onClick={close} role="dialog" aria-modal="true" aria-label="Alert photo preview">
      <div className="flex h-full w-full flex-col overflow-hidden bg-white shadow-2xl sm:h-auto sm:max-h-[90vh] sm:max-w-4xl sm:rounded-2xl lg:flex-row" onClick={(e) => e.stopPropagation()}>
        <div className="relative flex min-h-[45vh] flex-1 items-center justify-center bg-[#0B0B14] px-12 py-10">
          <img src={src} alt={alert.visitorName || alert.typeLabel} className="h-[min(55vh,28rem)] w-auto max-w-full rounded-lg object-contain" />
          <span className="absolute left-3 top-3 rounded-full bg-black/60 px-2.5 py-1 text-xs font-medium text-white">
            {index + 1} of {withPhotos.length}
          </span>
          {index > 0 && (
            <button type="button" onClick={() => go(-1)} aria-label="Previous alert" className="absolute left-3 top-1/2 -translate-y-1/2 flex h-10 w-10 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80">
              <ChevronLeft className="h-5 w-5" />
            </button>
          )}
          {index < withPhotos.length - 1 && (
            <button type="button" onClick={() => go(1)} aria-label="Next alert" className="absolute right-3 top-1/2 -translate-y-1/2 flex h-10 w-10 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80">
              <ChevronRight className="h-5 w-5" />
            </button>
          )}
        </div>
        <div className="flex w-full flex-col lg:w-80 lg:shrink-0">
          <div className="flex items-start justify-between gap-2 border-b border-ink-100 px-5 py-4">
            <div className="min-w-0">
              <h3 className="text-lg font-bold text-ink-900 truncate">{alert.visitorName || alert.typeLabel}</h3>
              <p className="text-xs text-ink-500 capitalize">{alert.typeLabel}</p>
            </div>
            <button type="button" onClick={close} aria-label="Close" className="flex h-8 w-8 items-center justify-center rounded-lg text-ink-500 hover:bg-ink-100">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="flex-1 space-y-3 px-5 py-4 text-sm text-ink-700">
            {alert.reasonLabel && <p className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs font-medium text-red-700">{alert.reasonLabel}</p>}
            <p className="flex items-center gap-2 text-xs"><Clock className="h-4 w-4 text-ink-400" /> {alert.alertTimeLabel}</p>
            {alert.where && <p className="flex items-center gap-2 text-xs"><MapPin className="h-4 w-4 text-ink-400" /> {alert.where}</p>}
            {alert.cameraName && <p className="flex items-center gap-2 text-xs"><CameraIcon className="h-4 w-4 text-ink-400" /> {alert.cameraName}</p>}
            {alert.sightings > 1 && <p className="flex items-center gap-2 text-xs"><Eye className="h-4 w-4 text-ink-400" /> Seen {alert.sightings} times</p>}
          </div>
          <div className="space-y-2 border-t border-ink-100 px-5 py-4">
            {canAssign && canAssignAlert(alert) && (
              <button
                type="button"
                onClick={() => onAssign(alert)}
                className="flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-brand-600 text-sm font-semibold text-white hover:bg-brand-700"
              >
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                Assign as Visitor / Employee
              </button>
            )}
            {alert.isReviewed ? (
              <p className="flex items-center justify-center gap-2 rounded-xl bg-emerald-50 px-3 py-2.5 text-xs font-medium text-emerald-800">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> {reviewedLine(alert)}
              </p>
            ) : (
              <button
                type="button"
                onClick={async () => { await onReview(alert.id); close(); }}
                disabled={busy}
                className="flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                {busy ? 'Saving…' : 'Mark as reviewed'}
              </button>
            )}
            <button type="button" onClick={download} className="flex h-9 w-full items-center justify-center gap-2 rounded-xl border border-ink-200 text-xs font-semibold text-ink-700 hover:bg-ink-50">
              <Download className="h-3.5 w-3.5" aria-hidden="true" /> Download photo
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
};

OrganizationAlertsTab.propTypes = {
  organizationId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]).isRequired,
  onAlertCountChange: PropTypes.func,
  canClean: PropTypes.bool,
  canAssign: PropTypes.bool,
  focusAlertId: PropTypes.string,
  onFocusDone: PropTypes.func,
};

TabPhotoViewer.propTypes = {
  alerts: PropTypes.array.isRequired,
  previewId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  onChange: PropTypes.func.isRequired,
  onReview: PropTypes.func.isRequired,
  onAssign: PropTypes.func.isRequired,
  canAssign: PropTypes.bool,
  reviewing: PropTypes.object.isRequired,
};

export default OrganizationAlertsTab;
