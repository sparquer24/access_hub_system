import React, { useState, useEffect, useCallback, useRef } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import {
  X, UserRound, MapPin, Camera as CameraIcon, Clock, ChevronLeft, ChevronRight, Download, Eye, CheckCircle2,
} from 'lucide-react';
import { auditAPI } from '../../../services/apiServices';
import { visitorService } from '../../../services/visitorService';
import { socketService } from '../../../services/socketService';
import { useToast } from '../../../contexts/ToastContext';
import Loader from '../../common/Loader';
import { Check as LuCheck } from 'lucide-react';

const TAB_HEADERS = {
  info: 'Home',
  employees: 'Employees',
  visitors: 'Visitors',
  lpr: 'Vehicles',
  cameras: 'Cameras',
  locations: 'Sites & Areas',
  rules: 'Rules',
  statistics: 'Analytics'
};

const TYPE_LABELS = {
  unknown_visitor: 'Unknown person',
  unknown: 'Unknown person',
  unauthorized: 'Unauthorized visitor',
  spoof: 'Spoof attempt (photo / screen)',
  blacklist_hit: 'Blocked person',
  blocklist: 'Blocked person',
  watchlist: 'Watchlist sighting',
  restricted_zone: 'Restricted zone',
  after_hours: 'After hours',
  former_employee: 'Former employee',
  overstay: 'Overstay',
  person_no_face: 'Left without face seen',
};

const SEVERITIES = ['critical', 'warning', 'info'];

const NAMELESS_TYPES = {
  unknown_visitor: 'Unknown person',
  unknown: 'Unknown person',
  spoof: 'Spoof attempt',
  person_no_face: 'Person (face not seen)',
};

// What the camera's face check found during a person's visit (tracking sessions)
const FACE_STATUS_LABELS = {
  never_detected: 'Face never seen',
  poor_quality_only: 'Only unclear face images',
  recognition_unavailable: 'Face recognition was unavailable',
  usable: 'Face checked',
};
const EXIT_STATUS_LABELS = {
  confirmed: 'Left the camera view',
  camera_lost: 'Camera stopped sending video',
};

const timeLabel = (iso) => (iso ? new Date(iso).toLocaleTimeString('en-IN') : null);
const durationLabel = (seconds) => {
  const s = Math.round(Number(seconds) || 0);
  if (s < 60) return `${s} s`;
  return `${Math.floor(s / 60)} min ${s % 60} s`;
};

const toUiTracking = (tracking) => {
  if (!tracking) return null;
  const faces = Number(tracking.faces_detected) || 0;
  const usable = Number(tracking.usable_faces) || 0;
  return {
    id: tracking.session_id,
    entryLabel: timeLabel(tracking.entry_at),
    exitLabel: timeLabel(tracking.exit_at),
    durationLabel: tracking.duration_seconds != null ? durationLabel(tracking.duration_seconds) : null,
    faceStatusLabel: FACE_STATUS_LABELS[tracking.face_status] || null,
    faceLine: `${Number(tracking.face_attempts) || 0} frames checked · ${faces} face${faces === 1 ? '' : 's'} found · ${usable} clear`,
    exitLabelText: EXIT_STATUS_LABELS[tracking.exit_status] || null,
    // "hair=black, shirt=blue" -> "Hair black · shirt blue"
    appearance: tracking.appearance
      ? tracking.appearance.split(',').map((p) => p.trim().replace('=', ' ')).filter(Boolean).join(' · ')
        .replace(/^./, (c) => c.toUpperCase())
      : null,
  };
};

const normalizeType = (alertType) => {
  const value = (alertType || '').toLowerCase();
  if (['unauthorized', 'blacklist_hit', 'critical', 'unknown_visitor', 'unknown', 'spoof'].includes(value)) return 'critical';
  if (['overstay', 'warning'].includes(value)) return 'warning';
  if (['authorized', 'success'].includes(value)) return 'success';
  return 'info';
};

const toImageSrc = (annotatedImageBase64) => {
  if (!annotatedImageBase64) return null;
  if (annotatedImageBase64.startsWith('data:image')) return annotatedImageBase64;
  return `data:image/jpeg;base64,${annotatedImageBase64}`;
};

const toUiAlert = (alert) => {
  const alertType = alert?.alert_type || 'unknown';
  const alertTime = alert?.alert_time ? new Date(alert.alert_time) : null;
  return {
    id: alert?.id,
    visitorId: alert?.visitor_id || 'N/A',
    visitorName: alert?.visitor_name || alert?.name || NAMELESS_TYPES[alertType] || null,
    cameraId: alert?.camera_id || null,
    cameraName: alert?.camera_name || null,
    where: [alert?.location_name, alert?.floor].filter(Boolean).join(' · '),
    reasonLabel: alert?.reason_label || null,
    sightings: alert?.sighting_count || 1,
    typeLabel: TYPE_LABELS[alertType] || alertType.replace(/_/g, ' '),
    alertType,
    // Alerts from the access rules carry their own severity; older ones are judged by type
    severity: SEVERITIES.includes(alert?.severity) ? alert.severity : normalizeType(alertType),
    alertTimeLabel: alertTime ? alertTime.toLocaleString('en-IN') : 'Unknown time',
    status: alert?.alert_status || 'yet_to_handle',
    isReviewed: alert?.alert_status === 'handled',
    reviewedBy: alert?.handled_by_name || null,
    reviewedAtLabel: alert?.handled_at ? new Date(alert.handled_at).toLocaleString('en-IN') : null,
    annotatedImageBase64: alert?.annotated_image_base64 || null,
    tracking: toUiTracking(alert?.tracking),
  };
};

// The panel's toggle: which alerts to list (status= on the alerts API)
const VIEWS = [
  { id: 'open', label: 'To review' },
  { id: 'reviewed', label: 'Reviewed' },
  { id: 'all', label: 'All' },
];
const PAGE_SIZE = 50;

// Which kind of alert to list (filters on the alerts API, on top of the view)
const CATEGORIES = [
  { id: 'any', label: 'All types', params: {} },
  { id: 'known', label: 'Recognized person', params: { person: 'known' } },
  { id: 'unknown', label: 'Unknown person', params: { person: 'unknown', alert_type: 'unknown_visitor,unknown,unauthorized' } },
  { id: 'no_face', label: 'Left without face', params: { alert_type: 'person_no_face' } },
  { id: 'spoof', label: 'Spoof', params: { alert_type: 'spoof' } },
];
const categoryParams = (id) => (CATEGORIES.find((c) => c.id === id) || CATEGORIES[0]).params;

/** "Reviewed by Asha · 8/12/2026, 5:40 pm" */
const reviewedLine = (alert) => ['Reviewed', alert.reviewedBy && `by ${alert.reviewedBy}`]
  .filter(Boolean).join(' ') + (alert.reviewedAtLabel ? ` · ${alert.reviewedAtLabel}` : '');

const extractAlerts = (responsePayload) => {
  if (Array.isArray(responsePayload?.data?.alerts)) return responsePayload.data.alerts;
  if (Array.isArray(responsePayload?.data)) return responsePayload.data;
  return [];
};

const OrganizationAlerts = ({
  organizationId, activeTab = 'info', showActivityLog = true, onCloseSidebar, onAlertCountChange,
  focusAlertId = null, onFocusDone,
}) => {
  const { success, error: showError } = useToast();
  const [alerts, setAlerts] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loadingAlerts, setLoadingAlerts] = useState(true);
  const [loadingLogs, setLoadingLogs] = useState(true);
  // Id of the alert whose photo is open (null = closed)
  const [previewId, setPreviewId] = useState(null);
  const [handlingAlertIds, setHandlingAlertIds] = useState({});
  const activeHeader = TAB_HEADERS[activeTab] || 'Home';
  // Opened from a notification: point out that alert, or say it was already reviewed
  const cardRefs = useRef({});
  const [highlightId, setHighlightId] = useState(null);
  const [alreadyReviewed, setAlreadyReviewed] = useState(false);
  const [wantedId, setWantedId] = useState(null);
  // To review (default) / Reviewed / All
  const [view, setView] = useState('open');
  // All types (default) / Recognized person / Unknown person / Left without face / Spoof
  const [category, setCategory] = useState('any');
  const [total, setTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  // How many are listed, for "Load more" (a ref, so loading doesn't re-trigger itself)
  const listedRef = useRef(0);
  useEffect(() => { listedRef.current = alerts.length; }, [alerts]);

  const getAlertIcon = (severity) => {
    if (severity === 'critical') return '!';
    if (severity === 'warning') return '△';
    if (severity === 'success') return <LuCheck className="ah-icon" aria-hidden="true" />;
    return 'i';
  };

  const getSeverityStyles = (severity) => {
    if (severity === 'critical') {
      return { border: 'border-l-red-400', iconWrap: 'bg-red-100 text-red-600', badge: 'bg-red-50 text-red-700 border-red-200' };
    }
    if (severity === 'warning') {
      return { border: 'border-l-amber-400', iconWrap: 'bg-amber-100 text-amber-700', badge: 'bg-amber-50 text-amber-700 border-amber-200' };
    }
    if (severity === 'success') {
      return { border: 'border-l-emerald-400', iconWrap: 'bg-emerald-100 text-emerald-700', badge: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
    }
    return { border: 'border-l-ink-400', iconWrap: 'bg-ink-100 text-ink-700', badge: 'bg-ink-50 text-ink-700 border-ink-200' };
  };

  // The organization's "to review" count (the Alerts button badge), whatever the view
  const refreshOpenCount = useCallback(async () => {
    if (!organizationId || typeof onAlertCountChange !== 'function') return;
    try {
      const response = await visitorService.getAlerts(organizationId, { status: 'open', count_only: true });
      onAlertCountChange(Number(response?.data?.count) || 0);
    } catch (err) {
      // the badge catches up on its own poll
    }
  }, [organizationId, onAlertCountChange]);

  const loadAlerts = useCallback(async ({ silent = false, more = false } = {}) => {
    if (!organizationId) return;
    try {
      if (more) setLoadingMore(true);
      else if (!silent) setLoadingAlerts(true);
      const response = await visitorService.getAlerts(organizationId, {
        status: view,
        ...categoryParams(category),
        limit: PAGE_SIZE,
        offset: more ? listedRef.current : 0,
      });
      const rows = extractAlerts(response).map(toUiAlert);
      const count = Number(response?.data?.total ?? rows.length) || 0;
      setAlerts((prev) => (more ? [...prev, ...rows.filter((r) => !prev.some((p) => p.id === r.id))] : rows));
      setTotal(count);
      // The badge is every alert to review: the list's own count only when nothing narrows it
      if (view === 'open' && category === 'any') {
        if (typeof onAlertCountChange === 'function') onAlertCountChange(count);
      } else {
        refreshOpenCount();
      }
    } catch (err) {
      console.error('Failed to fetch alerts:', err);
      showError('Failed to fetch alerts');
      if (!more) setAlerts([]);
    } finally {
      if (more) setLoadingMore(false);
      else if (!silent) setLoadingAlerts(false);
    }
  }, [organizationId, showError, onAlertCountChange, refreshOpenCount, view, category]);

  const loadLogs = useCallback(async () => {
    if (!showActivityLog || !organizationId) return;
    try {
      setLoadingLogs(true);
      const response = await auditAPI.getByEntity('organizations', organizationId);
      setLogs(response.data || []);
    } catch (err) {
      console.error('Error fetching audit logs:', err);
      showError('Failed to fetch audit logs');
      setLogs([]);
    } finally {
      setLoadingLogs(false);
    }
  }, [organizationId, showActivityLog, showError]);

  useEffect(() => {
    loadAlerts();
    loadLogs();
  }, [loadAlerts, loadLogs]);

  useEffect(() => {
    if (!organizationId) return;

    socketService.connect(organizationId);
    setTimeout(() => {
      socketService.subscribeToAlerts(organizationId);
    }, 300);

    const handleNewAlert = (payload) => {
      // Socket payload is intentionally lightweight; fetch full row (with image) from API.
      if (!payload?.id) return;
      loadAlerts({ silent: true });
    };

    const handleAlertHandled = (payload) => {
      if (!payload?.id) return;
      // Handled elsewhere (another screen or user): reload so the count stays right
      loadAlerts({ silent: true });
    };

    socketService.on('new_alert', handleNewAlert);
    socketService.on('alert_handled', handleAlertHandled);

    return () => {
      socketService.off('new_alert', handleNewAlert);
      socketService.off('alert_handled', handleAlertHandled);
    };
  }, [organizationId, loadAlerts]);

  useEffect(() => {
    if (!focusAlertId) return;
    setWantedId(focusAlertId);
    setView('open');
    setCategory('any');
    onFocusDone?.();
  }, [focusAlertId]);

  useEffect(() => {
    if (!wantedId || loadingAlerts) return;
    const found = alerts.find((a) => a.id === wantedId);
    if (found) {
      setHighlightId(wantedId);
      setAlreadyReviewed(false);
      setWantedId(null);
      // 'nearest' scrolls the panel's list, not the whole page
      setTimeout(() => cardRefs.current[found.id]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 50);
    } else if (view === 'open') {
      setAlreadyReviewed(true);   // keeps wantedId for "Show it"
    } else {
      setAlreadyReviewed(false);
      setWantedId(null);
    }
  }, [wantedId, loadingAlerts, alerts, view]);

  // The highlight fades after a while; the "already reviewed" note stays until dismissed
  useEffect(() => {
    if (!highlightId) return undefined;
    const timer = setTimeout(() => setHighlightId(null), 6000);
    return () => clearTimeout(timer);
  }, [highlightId]);

  const handleViewImage = (alert) => {
    if (!alert.annotatedImageBase64) return;
    setPreviewId(alert.id);
  };

  const handleMarkHandled = async (alertId) => {
    if (!organizationId || !alertId) return;

    setHandlingAlertIds((prev) => ({ ...prev, [alertId]: true }));
    try {
      await visitorService.acknowledgeAlert(organizationId, alertId);
      if (view === 'open') {
        setAlerts((prev) => {
          const next = prev.filter((item) => item.id !== alertId);
          if (category === 'any' && typeof onAlertCountChange === 'function' && next.length !== prev.length) {
            onAlertCountChange(Math.max(0, total - 1));
          }
          return next;
        });
        setTotal((t) => Math.max(0, t - 1));
        if (category !== 'any') refreshOpenCount();
      } else {
        // Reviewed / All: the card stays, now marked as reviewed
        setAlerts((prev) => prev.map((item) => (item.id === alertId
          ? { ...item, status: 'handled', isReviewed: true, reviewedBy: 'you', reviewedAtLabel: new Date().toLocaleString('en-IN') }
          : item)));
        refreshOpenCount();
      }
      success('Alert marked as reviewed');
      if (highlightId === alertId) setHighlightId(null);
    } catch (err) {
      console.error('Failed to mark alert handled:', err);
      showError('Could not save this. Please try again.');
    } finally {
      setHandlingAlertIds((prev) => {
        const next = { ...prev };
        delete next[alertId];
        return next;
      });
    }
  };

  const renderAlertCard = (alert) => {
    const styles = getSeverityStyles(alert.severity);
    const hasImage = Boolean(alert.annotatedImageBase64);

    return (
      <div
        key={alert.id}
        ref={(el) => { cardRefs.current[alert.id] = el; }}
        className={`p-2 rounded-lg border border-ink-100 border-l-4 ${alert.isReviewed ? 'border-l-emerald-400 bg-ink-50/40' : `${styles.border} bg-white`} shadow-sm transition-shadow ${
          highlightId === alert.id ? 'ring-2 ring-brand-500 ring-offset-1' : ''
        }`}
        aria-current={highlightId === alert.id ? 'true' : undefined}
      >
        <div className="flex items-start gap-2">
          {/* Photo of the person the camera saw; click to enlarge */}
          {hasImage ? (
            <button
              type="button"
              onClick={() => handleViewImage(alert)}
              className="relative w-14 h-14 shrink-0 overflow-hidden rounded-md ring-1 ring-ink-200 hover:ring-brand-400 transition"
              aria-label="Enlarge person photo"
              title="Click to enlarge"
            >
              <img
                src={toImageSrc(alert.annotatedImageBase64)}
                alt={alert.visitorName || 'Person'}
                className="h-full w-full object-cover"
                loading="lazy"
              />
              <span className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full flex items-center justify-center text-[0.6429rem] font-semibold ${styles.iconWrap}`}>
                {getAlertIcon(alert.severity)}
              </span>
            </button>
          ) : (
            <div
              className="relative w-14 h-14 shrink-0 rounded-md bg-ink-50 ring-1 ring-ink-200 flex items-center justify-center text-ink-300"
              title="No photo for this alert"
            >
              <UserRound className="w-6 h-6" aria-hidden="true" />
              <span className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full flex items-center justify-center text-[0.6429rem] font-semibold ${styles.iconWrap}`}>
                {getAlertIcon(alert.severity)}
              </span>
            </div>
          )}
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <p className="text-xs font-semibold text-ink-800 truncate capitalize">{alert.typeLabel}</p>
              <span className={`text-[0.7857rem] px-1.5 py-0.5 rounded-full border font-semibold ${styles.badge}`}>
                {alert.severity}
              </span>
            </div>
            <p className="text-xs text-ink-700 truncate mt-1" title={alert.visitorId !== 'N/A' ? alert.visitorId : undefined}>
              {alert.visitorName || alert.visitorId}
            </p>
            {alert.reasonLabel && (
              <p className="text-[0.7857rem] text-red-700 break-words">{alert.reasonLabel}</p>
            )}
            <p className="text-[0.7857rem] text-ink-500 truncate">
              {alert.alertTimeLabel}
              {alert.sightings > 1 ? ` · seen ${alert.sightings}×` : ''}
            </p>
            {alert.where && (
              <p className="text-[0.7857rem] text-ink-700 font-medium flex items-start gap-1 break-words">
                <MapPin className="w-3 h-3 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{alert.where}</span>
              </p>
            )}
            {alert.cameraName && (
              <p className="text-[0.7857rem] text-ink-500 flex items-start gap-1 break-words">
                <CameraIcon className="w-3 h-3 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{alert.cameraName}</span>
              </p>
            )}
            {alert.tracking && (
              <div className="mt-1 rounded-md bg-ink-50 px-1.5 py-1 text-[0.7857rem] text-ink-600 space-y-0.5">
                <p className="truncate" title={alert.tracking.id}>
                  Tracking ID <span className="font-mono text-ink-800">{alert.tracking.id}</span>
                </p>
                {alert.tracking.entryLabel && (
                  <p className="flex items-start gap-1">
                    <Clock className="w-3 h-3 shrink-0 mt-0.5" aria-hidden="true" />
                    <span>
                      {alert.tracking.entryLabel}
                      {alert.tracking.exitLabel ? ` → ${alert.tracking.exitLabel}` : ''}
                      {alert.tracking.durationLabel ? ` · ${alert.tracking.durationLabel} in view` : ''}
                    </span>
                  </p>
                )}
                {alert.tracking.faceStatusLabel && (
                  <p className="break-words">{alert.tracking.faceStatusLabel} · {alert.tracking.faceLine}</p>
                )}
              </div>
            )}
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {hasImage && (
                <button
                  type="button"
                  onClick={() => handleViewImage(alert)}
                  className="text-[0.7857rem] px-2 py-1 rounded border border-ink-200 text-ink-700 hover:bg-ink-50"
                >
                  See photo
                </button>
              )}
              {alert.isReviewed ? (
                <span className="inline-flex items-center gap-1 text-[0.7857rem] font-medium text-emerald-700">
                  <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                  {reviewedLine(alert)}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => handleMarkHandled(alert.id)}
                  disabled={Boolean(handlingAlertIds[alert.id])}
                  title="Use this once you have checked the alert and taken any action needed"
                  className="text-[0.7857rem] px-2 py-1 rounded border border-emerald-200 text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                >
                  {handlingAlertIds[alert.id] ? 'Saving…' : 'Mark as reviewed'}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  };

  if (!showActivityLog) {
    return (
      <>
        <div className="bg-white rounded-xl shadow-sm border border-ink-200 overflow-hidden flex flex-col min-h-[18rem] max-h-[calc(100vh-13rem)]">
          <div className="px-3 py-2.5 border-b border-ink-200 flex items-start justify-between gap-2 shrink-0">
            <div>
              <p className={`text-lg font-semibold leading-tight ${view === 'open' && total > 0 ? 'text-red-800' : 'text-ink-900'}`}>
                {loadingAlerts ? 'Alerts'
                  : view === 'open' ? (total > 0 ? `${total} to review` : 'Alerts')
                  : view === 'reviewed' ? `${total} reviewed`
                  : `${total} alert${total === 1 ? '' : 's'}`}
              </p>
              <h3 className="text-sm font-medium text-ink-500 leading-tight mt-0.5">
                Unrecognised or unauthorised people seen by a camera
              </h3>
            </div>
            {onCloseSidebar && (
              <button
                onClick={onCloseSidebar}
                className="p-1.5 rounded-md text-ink-500 hover:text-ink-700 hover:bg-ink-100 transition-colors"
                aria-label="Close alerts panel"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Which alerts to list */}
          <div className="px-3 py-2 border-b border-ink-100 shrink-0">
            <div role="tablist" aria-label="Which alerts" className="grid grid-cols-3 gap-1 rounded-lg bg-ink-100 p-0.5">
              {VIEWS.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  role="tab"
                  aria-selected={view === v.id}
                  onClick={() => setView(v.id)}
                  className={`h-7 rounded-md text-xs font-semibold transition ${
                    view === v.id ? 'bg-white text-ink-900 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                  }`}
                >
                  {v.label}
                </button>
              ))}
            </div>
            <div role="group" aria-label="Kind of alert" className="mt-1.5 flex flex-wrap gap-1">
              {CATEGORIES.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={category === c.id}
                  onClick={() => setCategory(c.id)}
                  className={`h-6 px-2 rounded-full border text-[0.7857rem] font-semibold transition ${
                    category === c.id
                      ? 'border-brand-500 bg-brand-50 text-brand-700'
                      : 'border-ink-200 text-ink-600 hover:bg-ink-50'
                  }`}
                >
                  {c.label}
                </button>
              ))}
            </div>
          </div>

          <div className="p-2 space-y-2 flex-1 min-h-0 overflow-y-auto">
            {alreadyReviewed && !loadingAlerts && (
              <div role="status" className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-2 text-xs text-emerald-800">
                <LuCheck className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span className="flex-1">That alert has already been reviewed.</span>
                {wantedId && (
                  <button type="button" onClick={() => setView('all')}
                    className="font-semibold text-emerald-800 underline underline-offset-2 hover:text-emerald-950">
                    Show it
                  </button>
                )}
                <button type="button" onClick={() => setAlreadyReviewed(false)} aria-label="Dismiss"
                  className="text-emerald-700 hover:text-emerald-900">
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
            {loadingAlerts ? (
              <div className="py-8 flex justify-center">
                <Loader size="small" />
              </div>
            ) : alerts.length > 0 ? (
              <>
                {alerts.map(renderAlertCard)}
                {alerts.length < total && (
                  <button type="button" onClick={() => loadAlerts({ more: true })} disabled={loadingMore}
                    className="w-full h-8 rounded-lg border border-ink-200 text-xs font-semibold text-ink-700 hover:bg-ink-50 disabled:opacity-60">
                    {loadingMore ? 'Loading…' : `Load more (${total - alerts.length} more)`}
                  </button>
                )}
              </>
            ) : (
              <div className="py-8 text-center text-ink-500 text-sm">
                {category !== 'any' ? 'No alerts of this kind here.'
                  : view === 'open' ? 'All clear. Nothing to review right now.'
                  : view === 'reviewed' ? 'No reviewed alerts yet.' : 'No alerts yet.'}
              </div>
            )}
          </div>
        </div>

        <PhotoViewer
          alerts={alerts}
          previewId={previewId}
          onChange={setPreviewId}
          onReview={handleMarkHandled}
          reviewing={handlingAlertIds}
        />
      </>
    );
  }

  return (
    <div className="space-y-4 animate-fadeIn">
      <div className="bg-white rounded-xl shadow-sm border border-ink-200 overflow-hidden">
        <div className="bg-brand-50 px-4 py-3 border-b border-ink-200 flex justify-between items-center">
          <div>
            <h3 className="text-xs font-medium text-ink-500">{activeHeader}</h3>
            <p className="text-base font-bold text-ink-900">Active Alerts</p>
          </div>
          <span className="text-xs font-medium text-ink-500">{alerts.length} active</span>
        </div>
        <div className="p-3 space-y-2">
          {loadingAlerts ? (
            <div className="py-8 flex justify-center"><Loader size="small" /></div>
          ) : alerts.length > 0 ? (
            alerts.map(renderAlertCard)
          ) : (
            <div className="py-8 text-center text-ink-500">No active alerts at this time.</div>
          )}
        </div>
      </div>

      {showActivityLog && (
        <div className="bg-white rounded-xl shadow-sm border border-ink-200 overflow-hidden">
          <div className="bg-brand-50 px-6 py-4 border-b border-ink-200">
            <h3 className="text-lg font-bold text-ink-900">Activity Log</h3>
          </div>
          {loadingLogs ? (
            <div className="p-8 flex justify-center"><Loader size="medium" /></div>
          ) : logs.length > 0 ? (
            <div className="divide-y divide-ink-100">
              {logs.map((log) => (
                <div key={log.id} className="p-4 hover:bg-brand-50 transition-colors">
                  <p className="font-medium text-ink-900">{log.action}</p>
                  <p className="text-sm text-ink-600 mt-1">{log.details || 'No details provided'}</p>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-8 text-center text-ink-500">
              <p>No activity logs found for this organization.</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

const Detail = ({ icon: Icon, label, children }) => (
  <div className="flex items-start gap-3">
    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink-50 text-ink-500">
      <Icon className="h-4 w-4" aria-hidden="true" />
    </span>
    <div className="min-w-0">
      <p className="text-[0.7857rem] font-semibold uppercase tracking-wider text-ink-400">{label}</p>
      <p className="break-words text-sm font-medium text-ink-800">{children}</p>
    </div>
  </div>
);

/**
 * Alert photo viewer: the camera's photo large on a dark stage, with what was
 * seen, when and where beside it (below on phones), and the review action.
 * Arrow keys step through alerts that have photos; Esc closes.
 */
const PhotoViewer = ({ alerts, previewId, onChange, onReview, reviewing }) => {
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

  // Reviewed elsewhere and gone from the list: close
  useEffect(() => {
    if (previewId && !alert) close();
  }, [previewId, alert, close]);

  if (!alert) return null;
  const src = toImageSrc(alert.annotatedImageBase64);
  const critical = alert.severity === 'critical';
  const busy = Boolean(reviewing[alert.id]);

  // After reviewing, move on to the next alert so a backlog can be worked through
  const review = async () => {
    const next = withPhotos[index + 1] || withPhotos[index - 1] || null;
    await onReview(alert.id);
    onChange(next ? next.id : null);
  };

  const download = () => {
    const a = document.createElement('a');
    a.href = src;
    a.download = `alert-${alert.id}.jpg`;
    a.click();
  };

  const navBtn = 'absolute top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80';

  // Portal to <body>: inside the page, sticky table headers and the phone
  // bottom menu were drawn on top of the viewer
  return createPortal(
    <div className="fixed inset-0 z-[1000] flex items-center justify-center bg-black/80 sm:p-6" onClick={close} role="dialog" aria-modal="true" aria-label="Alert photo">
      <div className="flex h-full w-full flex-col overflow-hidden bg-white shadow-2xl sm:h-auto sm:max-h-[90vh] sm:max-w-5xl sm:rounded-2xl lg:flex-row" onClick={(e) => e.stopPropagation()}>
        {/* Photo */}
        <div className="relative flex min-h-[45vh] flex-1 items-center justify-center bg-[#0B0B14] px-14 py-12 lg:min-h-[34rem]">
          {/* Camera crops are small: scale them up to fill the stage */}
          <img src={src} alt={`${alert.typeLabel} seen by ${alert.cameraName || 'a camera'}`}
            className="h-[min(42vh,26rem)] w-auto max-w-full rounded-lg object-contain shadow-2xl lg:h-[min(70vh,30rem)]" />
          <span className="absolute left-3 top-3 rounded-full bg-black/60 px-2.5 py-1 text-xs font-medium text-white">
            {index + 1} of {withPhotos.length}
          </span>
          <button type="button" onClick={close} aria-label="Close"
            className="absolute right-3 top-3 flex h-9 w-9 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80 lg:hidden">
            <X className="h-5 w-5" />
          </button>
          {index > 0 && (
            <button type="button" onClick={() => go(-1)} aria-label="Previous alert" className={`${navBtn} left-3`}>
              <ChevronLeft className="h-5 w-5" />
            </button>
          )}
          {index < withPhotos.length - 1 && (
            <button type="button" onClick={() => go(1)} aria-label="Next alert" className={`${navBtn} right-3`}>
              <ChevronRight className="h-5 w-5" />
            </button>
          )}
        </div>

        {/* Details */}
        <div className="flex w-full flex-col overflow-y-auto lg:w-80 lg:shrink-0">
          <div className="flex items-start justify-between gap-3 border-b border-ink-100 px-5 py-4">
            <div className="min-w-0">
              <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[0.7857rem] font-semibold capitalize ${
                critical ? 'border-red-200 bg-red-50 text-red-700' : 'border-amber-200 bg-amber-50 text-amber-700'}`}>
                {alert.severity}
              </span>
              <h2 className="mt-1.5 text-lg font-bold capitalize leading-snug text-ink-900">{alert.typeLabel}</h2>
              {alert.visitorName && alert.visitorName.toLowerCase() !== alert.typeLabel.toLowerCase() && (
                <p className="text-sm text-ink-600">{alert.visitorName}</p>
              )}
            </div>
            <button type="button" onClick={close} aria-label="Close"
              className="hidden h-9 w-9 shrink-0 items-center justify-center rounded-lg text-ink-500 hover:bg-ink-100 lg:flex">
              <X className="h-5 w-5" />
            </button>
          </div>

          <div className="flex-1 space-y-4 px-5 py-4">
            {alert.reasonLabel && (
              <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm font-medium text-red-700">{alert.reasonLabel}</p>
            )}
            <Detail icon={Clock} label="Seen at">{alert.alertTimeLabel}</Detail>
            {alert.where && <Detail icon={MapPin} label="Where">{alert.where}</Detail>}
            {alert.cameraName && <Detail icon={CameraIcon} label="Camera">{alert.cameraName}</Detail>}
            {alert.sightings > 1 && <Detail icon={Eye} label="Sightings">Seen {alert.sightings} times</Detail>}
            {alert.tracking && (
              <>
                <Detail icon={UserRound} label="Tracking ID"><span className="font-mono">{alert.tracking.id}</span></Detail>
                {alert.tracking.entryLabel && (
                  <Detail icon={Clock} label="In view">
                    {alert.tracking.entryLabel}
                    {alert.tracking.exitLabel ? ` → ${alert.tracking.exitLabel}` : ''}
                    {alert.tracking.durationLabel ? ` (${alert.tracking.durationLabel})` : ''}
                  </Detail>
                )}
                <Detail icon={Eye} label="Face check">
                  {[alert.tracking.faceStatusLabel, alert.tracking.faceLine].filter(Boolean).join(' · ')}
                </Detail>
                {alert.tracking.exitLabelText && <Detail icon={CameraIcon} label="Exit">{alert.tracking.exitLabelText}</Detail>}
                {alert.tracking.appearance && <Detail icon={UserRound} label="Appearance">{alert.tracking.appearance}</Detail>}
              </>
            )}
          </div>

          <div className="space-y-2 border-t border-ink-100 px-5 py-4">
            {alert.isReviewed ? (
              <p className="flex items-center justify-center gap-2 rounded-xl bg-emerald-50 px-3 py-3 text-sm font-medium text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                {reviewedLine(alert)}
              </p>
            ) : (
              <button type="button" onClick={review} disabled={busy}
                className="flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                {busy ? 'Saving…' : 'Mark as reviewed'}
              </button>
            )}
            <button type="button" onClick={download}
              className="flex h-10 w-full items-center justify-center gap-2 rounded-xl border border-ink-200 text-sm font-semibold text-ink-700 hover:bg-ink-50">
              <Download className="h-4 w-4" aria-hidden="true" /> Download photo
            </button>
            <p className="hidden text-center text-[0.7857rem] text-ink-400 lg:block">← → to move between alerts · Esc to close</p>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
};

PhotoViewer.propTypes = {
  alerts: PropTypes.array.isRequired,
  previewId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  onChange: PropTypes.func.isRequired,
  onReview: PropTypes.func.isRequired,
  reviewing: PropTypes.object.isRequired,
};

OrganizationAlerts.propTypes = {
  organizationId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  activeTab: PropTypes.string,
  showActivityLog: PropTypes.bool,
  onCloseSidebar: PropTypes.func,
  onAlertCountChange: PropTypes.func,
  focusAlertId: PropTypes.string,
  onFocusDone: PropTypes.func
};

export default OrganizationAlerts;
