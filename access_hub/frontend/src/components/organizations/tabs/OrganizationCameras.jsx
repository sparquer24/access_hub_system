import React, { useState, useEffect, useCallback, useMemo, memo } from 'react';
import { Modal, Form, Input, Select, InputNumber, Switch, Tooltip, Drawer, Dropdown } from 'antd';
import {
  camerasService,
  locationsService,
  CAMERA_TYPES,
  CAMERA_SOURCE_TYPES,
} from '../../../services/organizationsService';
import { entrancesService, CONFIG_STATUS } from '../../../services/entrancesService';
import { accessRulesService, zoneType, ZONE_TONES, ZONE_TYPE_ORDER } from '../../../services/accessRulesService';
import Loader from '../../common/Loader';
import CameraLiveView from './CameraLiveView';
import CameraPreview from '../cameras/CameraPreview';
import CameraLogsDrawer from '../cameras/CameraLogsDrawer';
import useCameraStatus from '../cameras/useCameraStatus';
import { CONNECTION, PROCESSING, STAGE, ISSUE_STATES, timeAgo, formatDateTime } from '../cameras/cameraStatus';
import EntranceCameraEditor from '../entrances/EntranceCameraEditor';
import EntrancesPanel from '../entrances/EntrancesPanel';
import CrossingsPanel from '../entrances/CrossingsPanel';
import ConfigPill from '../entrances/StatusPill';
import ZonesPanel from '../zones/ZonesPanel';
import ZoneEditor, { faceCheckingOff } from '../zones/ZoneEditor';
import ZoneBadge from '../zones/ZoneBadge';
import { useToast } from '../../../contexts/ToastContext';
import { useAuth } from '../../../contexts/AuthContext';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';
import { hasAlerts } from '../../../utils/modules';
import {
  Lock as LuLock, MonitorPlay, ScrollText, RotateCw, DoorOpen, ShieldAlert, AlertTriangle, ListChecks, Siren, ChevronRight,
} from 'lucide-react';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';

// Live status refresh for the whole table (one request, any number of cameras)
const STATUS_POLL_MS = 10000;
const STREAM_URL_PATTERN = /^rtsps?:\/\/[^\s/]+/i;

const { Option } = Select;

const LIVE_VIEW_DEFAULTS = {
  live_view_enabled: true,
  face_overlay_enabled: true,
  overlay_show_names: true,
  overlay_show_confidence: false,
};

const MANAGEMENT_FLAG_PRESETS = {
  ATTENDANCE: {
    attendance_enabled: true,
    visitor_tracking_enabled: false,
    people_logs_enabled: false,
  },
  VISITORS: {
    attendance_enabled: false,
    visitor_tracking_enabled: true,
    people_logs_enabled: false,
  },
  PEOPLE_LOGS: {
    attendance_enabled: false,
    visitor_tracking_enabled: false,
    people_logs_enabled: true,
  },
  MIXED: {
    attendance_enabled: true,
    visitor_tracking_enabled: true,
    people_logs_enabled: true,
  },
};

const TYPE_LABELS = { CHECK_IN: 'Entry', CHECK_OUT: 'Exit', CCTV: 'CCTV' };

const StatusPill = ({ config, fallback }) => {
  const c = config || fallback;
  return (
    <Tooltip title={c.hint}>
      <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${c.cls}`}>
        {c.dot && <span className={`h-1.5 w-1.5 rounded-full ${c.dot}`} />}
        {c.label}
      </span>
    </Tooltip>
  );
};

const StageToggle = ({ label, stage, enabled, disabled, onClick }) => {
  const c = STAGE[stage] || STAGE.idle;
  return (
    <Tooltip title={disabled ? 'Enable the camera first' : `${label}: ${enabled ? 'on' : 'off'} — click to turn ${enabled ? 'off' : 'on'}`}>
      <button
        type="button"
        disabled={disabled}
        onClick={(e) => { e.stopPropagation(); onClick(); }}
        className={`rounded px-1.5 py-0.5 text-[0.7857rem] font-semibold ring-1 ring-inset transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${c.cls} hover:brightness-95`}
      >
        {label} {c.label}
      </button>
    </Tooltip>
  );
};

const iconBtn = 'w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle transition-colors';

// Doors & zones change only on edits; the door overview (camera health, crossings to review) is refreshed this often
const DOORS_POLL_MS = 30000;
const DRAWER_WIDTH = 'min(980px, 100vw)';

/** Entry point to one of the camera-setup panels, with what it holds at a glance. */
const SetupChip = ({ icon: Icon, title, text, tone = 'ink', onClick, helpTarget }) => {
  const tones = {
    ink: 'border-line bg-surface hover:border-brand-300 hover:bg-brand-50/60',
    amber: 'border-amber-300 bg-amber-50 hover:bg-amber-100',
    red: 'border-red-300 bg-red-50 hover:bg-red-100',
  };
  const iconTones = { ink: 'text-brand-700', amber: 'text-amber-700', red: 'text-red-600' };
  return (
    <button type="button" onClick={onClick} data-help-target={helpTarget}
      className={`group inline-flex min-w-0 max-w-full items-center gap-2 rounded-lg border px-3 py-1.5 text-left transition-colors ${tones[tone]}`}>
      <Icon className={`h-4 w-4 shrink-0 ${iconTones[tone]}`} />
      <span className="min-w-0 truncate text-xs">
        <span className="font-semibold text-fg">{title}</span>
        {text && <span className="text-ink-600"> · {text}</span>}
      </span>
      <ChevronRight className="h-3.5 w-3.5 shrink-0 text-ink-400 group-hover:text-brand-700" />
    </button>
  );
};

/**
 * Door line and zone of one camera, each a click away from its setup, plus a warning when
 * either is in use while the camera can't check faces (switched off, Det or Rec off).
 */
const DoorAndZoneCell = ({ camera, door, zone, doorsOn, zonesOn, canEdit, zoneMenu, onDoor, onZonePick, onOpenZones }) => {
  const doorRunning = !!door?.item?.config?.active_version;
  const zoneOn = !!zone?.is_active;
  const blind = (doorRunning || zoneOn) && faceCheckingOff(camera);
  const zoneBadge = zone ? <ZoneBadge policy={zone.policy} name={zone.name} inactive={!zone.is_active} /> : null;
  return (
    <div className="flex min-w-[11rem] max-w-[16rem] flex-col items-start gap-1">
      {doorsOn && (door ? (
        <button type="button" onClick={() => onDoor(camera, door.entrance.id)} title="Door line: click to set up"
          className="inline-flex max-w-full items-center gap-1.5 rounded text-xs hover:text-brand-700">
          <DoorOpen className="h-3.5 w-3.5 shrink-0 text-ink-500" />
          <span className="truncate font-medium text-ink-800">{door.entrance.name}</span>
          <ConfigPill status={door.item.display_status} meta={CONFIG_STATUS} />
        </button>
      ) : canEdit ? (
        <button type="button" onClick={() => onDoor(camera, null)}
          className="text-xs font-medium text-brand-700 hover:underline">+ Door line</button>
      ) : null)}
      {zonesOn && (canEdit ? (
        <Dropdown trigger={['click']}
          menu={{
            items: zoneMenu, selectable: true, selectedKeys: [zone?.id || 'none'],
            onClick: ({ key }) => onZonePick(camera, key),
          }}>
          <button type="button" className="max-w-full text-left" aria-label={`Zone of ${camera.name}`}>
            {zoneBadge || <span className="text-xs font-medium text-brand-700 hover:underline">+ Zone</span>}
          </button>
        </Dropdown>
      ) : zoneBadge && (
        <button type="button" className="max-w-full text-left" onClick={onOpenZones}>{zoneBadge}</button>
      ))}
      {blind && (
        <Tooltip title="Switch the camera on and turn on Det and Rec: the door line and zone work only on recognized faces.">
          <span className="inline-flex items-center gap-1 text-[0.7857rem] font-semibold text-red-600">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            {doorRunning && zoneOn ? 'Face checking off: no attendance, no zone alerts'
              : doorRunning ? 'Face checking off: door line records nothing' : 'Face checking off: no zone alerts'}
          </span>
        </Tooltip>
      )}
    </div>
  );
};

/** One camera row. Memoized: a status poll re-renders only rows whose status changed. */
const CameraRow = memo(({
  index, camera, status, now, busy,
  onLive, onLogs, onEdit, onDelete, onToggleEnabled, onToggleProcessing, onRestart,
  showRules, door, zone, doorsOn, zonesOn, canEditRules, zoneMenu, onDoor, onZonePick, onOpenZones,
}) => {
  const location = camera.location;
  const connection = status.connection_status || (camera.is_active ? 'offline' : 'disabled');
  return (
    <tr className={`hover:bg-ink-50/70 transition-colors ${camera.is_active ? '' : 'opacity-70'}`}>
      <td className="px-3 py-2.5 text-ink-500 font-semibold text-sm">{index}</td>
      <td className="px-3 py-2.5">
        <CameraPreview
          cameraId={camera.id}
          previewTs={status.preview_ts}
          connection={connection}
          onClick={() => onLive(camera)}
        />
      </td>
      <td className="px-3 py-2.5 max-w-[15.7143rem]">
        <div className="font-semibold text-ink-900 truncate" title={camera.name}>{camera.name}</div>
        <div className="mt-0.5 flex items-center gap-1.5 text-[0.7857rem] text-ink-500">
          <span className="rounded bg-brand-50 px-1.5 py-0.5 font-semibold text-brand-700">{TYPE_LABELS[camera.camera_type] || camera.camera_type}</span>
          <button
            type="button"
            className="font-mono truncate hover:text-brand-700"
            title={`Camera ID ${camera.id} (click to copy)`}
            onClick={(e) => { e.stopPropagation(); navigator.clipboard?.writeText(camera.id); }}
          >
            {camera.id.slice(0, 8)}
          </button>
        </div>
      </td>
      <td className="px-3 py-2.5 text-sm text-ink-700 max-w-[12.8571rem]">
        <div className="truncate" title={location?.name}>{location?.name || '—'}</div>
        <div className="text-[0.7857rem] text-ink-500 truncate">
          {[location?.building, location?.floor && `Floor ${location.floor}`].filter(Boolean).join(' · ')}
        </div>
      </td>
      {showRules && (
        <td className="px-3 py-2.5">
          <DoorAndZoneCell camera={camera} door={door} zone={zone} doorsOn={doorsOn} zonesOn={zonesOn}
            canEdit={canEditRules} zoneMenu={zoneMenu} onDoor={onDoor} onZonePick={onZonePick} onOpenZones={onOpenZones} />
        </td>
      )}
      <td className="px-3 py-2.5">
        <StatusPill config={CONNECTION[connection]} fallback={CONNECTION.offline} />
        {status.error_message && (
          <Tooltip title={status.error_message}>
            <div className="mt-1 max-w-[11.4286rem] truncate text-[0.7857rem] text-red-600">{status.error_message}</div>
          </Tooltip>
        )}
      </td>
      <td className="px-3 py-2.5">
        <StatusPill config={PROCESSING[status.processing_status]} fallback={PROCESSING.stopped} />
        <div className="mt-1 flex gap-1">
          <StageToggle
            label="Det"
            stage={status.detection_status || (camera.detection_enabled ? 'idle' : 'disabled')}
            enabled={camera.detection_enabled}
            disabled={busy || !camera.is_active}
            onClick={() => onToggleProcessing(camera, 'detection_enabled')}
          />
          <StageToggle
            label="Rec"
            stage={status.recognition_status || (camera.recognition_enabled ? 'idle' : 'disabled')}
            enabled={camera.recognition_enabled}
            disabled={busy || !camera.is_active || !camera.detection_enabled}
            onClick={() => onToggleProcessing(camera, 'recognition_enabled')}
          />
        </div>
      </td>
      <td className="px-3 py-2.5 text-xs text-ink-700 whitespace-nowrap">
        <Tooltip title={formatDateTime(status.last_frame_at)}>{timeAgo(status.last_frame_at, now)}</Tooltip>
      </td>
      <td className="px-3 py-2.5 text-xs text-ink-700 whitespace-nowrap">
        <Tooltip title={formatDateTime(status.last_activity_at)}>{timeAgo(status.last_activity_at, now)}</Tooltip>
      </td>
      <td className="px-3 py-2.5">
        <Switch
          size="small"
          checked={camera.is_active}
          loading={busy}
          onChange={() => onToggleEnabled(camera)}
          aria-label={camera.is_active ? 'Disable camera' : 'Enable camera'}
        />
      </td>
      <td className="px-3 py-2.5">
        <div className="flex gap-1">
          <button type="button" onClick={() => onLive(camera)} aria-label="View live feed" title="View live"
            className={`${iconBtn} hover:text-brand-600 hover:bg-brand-50`}>
            <MonitorPlay className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => onLogs(camera.id)} aria-label="Camera logs" title="Status and history"
            className={`${iconBtn} hover:text-brand-600 hover:bg-brand-50`}>
            <ScrollText className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => onRestart(camera)} aria-label="Reconnect camera" title="Reconnect camera"
            disabled={!camera.is_active}
            className={`${iconBtn} hover:text-brand-600 hover:bg-brand-50 disabled:opacity-40 disabled:cursor-not-allowed`}>
            <RotateCw className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => onEdit(camera)} aria-label="Edit camera" title="Edit"
            className={`${iconBtn} hover:text-brand-600 hover:bg-brand-50`}>
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
            </svg>
          </button>
          <button type="button" onClick={() => onDelete(camera.id, camera.name)} aria-label="Delete camera" title="Delete"
            className={`${iconBtn} hover:text-red-600 hover:bg-red-50`}>
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6M9 7V4a1 1 0 011-1h4a1 1 0 011 1v3m-7 0h8" />
            </svg>
          </button>
        </div>
      </td>
    </tr>
  );
});
CameraRow.displayName = 'CameraRow';

const OrganizationCameras = ({ organizationId, organization, modules }) => {
  const { success, error: showError } = useToast();
  const { hasRole, hasPermission } = useAuth();
  // Door lines record attendance; zones raise alerts (Visitor Management or Access Control)
  const doorsOn = !!modules?.employee_attendance;
  const alertsModule = hasAlerts(modules);
  const [zonesAllowed, setZonesAllowed] = useState(true); // false after a 403 (e.g. module or role)
  const zonesOn = alertsModule && zonesAllowed;
  const canEditRules = hasRole('super_admin') || hasRole('org_admin') || hasPermission('cameras', 'update');
  const [overview, setOverview] = useState(null);   // doors with their cameras (entrances overview)
  const [reviewCount, setReviewCount] = useState(0); // door crossings waiting for a decision
  const [zones, setZones] = useState([]);
  const [emergency, setEmergency] = useState(null);
  const [panel, setPanel] = useState(null);           // 'doors' | 'crossings' | 'zones'
  const [doorEditor, setDoorEditor] = useState(null); // {camera, entranceId}
  const [zoneEditor, setZoneEditor] = useState(null); // {zone, preset}
  const [filterRule, setFilterRule] = useState('all'); // all | door | zone
  const [cameras, setCameras] = useState([]);
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingCamera, setEditingCamera] = useState(null);
  const [form] = Form.useForm();
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterType, setFilterType] = useState('all');
  const [headerFilter, setHeaderFilter] = useState('all');
  const [hasCreatePermission, setHasCreatePermission] = useState(true);
  const [liveCamera, setLiveCamera] = useState(null);
  // Help explains whatever is open: the camera form, live view, or a setup panel
  useHelpFocus('cameras.editor', showModal, { editing: Boolean(editingCamera) });
  useHelpFocus('cameras.live', Boolean(liveCamera));
  useHelpFocus(panel ? `cameras.${panel}` : null, Boolean(panel));
  useHelpFocus('cameras.doors', Boolean(doorEditor));
  const [logsCameraId, setLogsCameraId] = useState(null);
  const [busy, setBusy] = useState({}); // camera id -> true while a toggle is saving
  const liveViewEnabled = Form.useWatch('live_view_enabled', form);
  const faceOverlayEnabled = Form.useWatch('face_overlay_enabled', form);
  const detectionEnabled = Form.useWatch('detection_enabled', form);
  const { statuses, refresh: refreshStatus, now } = useCameraStatus(organizationId, { intervalMs: STATUS_POLL_MS });

  // Status from the latest poll, falling back to the one returned with the camera list
  const statusOf = useCallback((camera) => statuses[camera.id] || camera.runtime || {}, [statuses]);

  const replaceCamera = useCallback((updated) => {
    if (!updated?.id) return;
    setCameras((list) => list.map((c) => (c.id === updated.id ? { ...c, ...updated } : c)));
  }, []);

  const getManagementFlags = (managementType) =>
    MANAGEMENT_FLAG_PRESETS[managementType] || MANAGEMENT_FLAG_PRESETS.ATTENDANCE;

  const deriveManagementType = (camera = {}) => {
    const explicitType = camera.management_type;
    if (explicitType && MANAGEMENT_FLAG_PRESETS[explicitType]) {
      return explicitType;
    }
    if (camera.attendance_enabled && camera.visitor_tracking_enabled && camera.people_logs_enabled) {
      return 'MIXED';
    }
    if (camera.visitor_tracking_enabled) return 'VISITORS';
    if (camera.people_logs_enabled) return 'PEOPLE_LOGS';
    return 'ATTENDANCE';
  };

  const fetchLocations = useCallback(async () => {
    try {
      const response = await locationsService.list({
        organization_id: organizationId,
        per_page: 100,
        is_active: true,
      });
      setLocations(response.data?.items || []);
    } catch (error) {
      console.error('Error fetching locations:', error);
    }
  }, [organizationId]);

  const fetchCameras = useCallback(async () => {
    try {
      setLoading(true);
      const { data } = await camerasService.list({
        organization_id: organizationId,
        per_page: 500,
      });
      setCameras(data?.items || []);
    } catch (error) {
      console.error('Error fetching cameras:', error);
      showError(error.response?.data?.message || 'Failed to load cameras');
    } finally {
      setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    fetchCameras();
    fetchLocations();
  }, [fetchCameras, fetchLocations]);

  // ── doors & zones ─────────────────────────────────────────────────────────

  const loadDoors = useCallback(async () => {
    if (!doorsOn) return;
    try {
      const res = await entrancesService.overview(organizationId);
      setOverview(res.data);
    } catch (e) { /* keep the last overview */ }
    try {
      const res = await entrancesService.crossings(organizationId, { status: 'uncertain', limit: 100 });
      setReviewCount((res.data || []).length);
    } catch (e) { /* keep the last count */ }
  }, [organizationId, doorsOn]);

  const loadZones = useCallback(async () => {
    if (!alertsModule) return;
    try {
      const [list, state] = await Promise.all([
        accessRulesService.listZones(organizationId),
        accessRulesService.getEmergency(organizationId),
      ]);
      setZones(list.data?.zones || []);
      setEmergency(state.data || null);
      setZonesAllowed(true);
    } catch (e) {
      if (e?.response?.status === 403) setZonesAllowed(false);
    }
  }, [organizationId, alertsModule]);

  useEffect(() => {
    loadDoors();
    const timer = setInterval(loadDoors, DOORS_POLL_MS);
    return () => clearInterval(timer);
  }, [loadDoors]);

  useEffect(() => { loadZones(); }, [loadZones]);

  const doorByCamera = useMemo(() => {
    const map = {};
    (overview?.entrances || []).forEach((entrance) => (entrance.cameras || []).forEach((item) => {
      map[item.camera.id] = { entrance, item };
    }));
    return map;
  }, [overview]);

  const zoneByCamera = useMemo(() => {
    const map = {};
    zones.forEach((z) => (z.camera_ids || []).forEach((id) => { map[id] = z; }));
    return map;
  }, [zones]);

  const emergencyActive = !!(emergency?.active && emergency.until && new Date(emergency.until).getTime() > now);

  // Strictest zones first in a camera's zone menu
  const zoneMenu = useMemo(() => {
    const sorted = [...zones].sort((a, b) => ZONE_TYPE_ORDER.indexOf(a.policy) - ZONE_TYPE_ORDER.indexOf(b.policy)
      || a.name.localeCompare(b.name));
    return [
      ...(sorted.length ? [{
        type: 'group',
        label: 'Put this camera in',
        children: sorted.map((z) => ({
          key: z.id,
          label: (
            <span className="flex items-center gap-2">
              <span className={`h-2 w-2 shrink-0 rounded-full ${ZONE_TONES[zoneType(z.policy).tone].dot}`} />
              <span>{z.name}</span>
              <span className="text-xs text-ink-400">{zoneType(z.policy).label}</span>
            </span>
          ),
        })),
      }] : []),
      { key: 'none', label: 'No zone (default rules)' },
      { type: 'divider' },
      { key: '__new', label: 'New zone with this camera…' },
      { key: '__manage', label: 'Manage zones & alerts' },
    ];
  }, [zones]);

  const openDoorEditor = useCallback((camera, entranceId) => setDoorEditor({ camera, entranceId }), []);
  const openZones = useCallback(() => setPanel('zones'), []);

  // Put a camera in a zone, or take it out (a camera is in one zone at most; the API moves it)
  const setCameraZone = useCallback(async (cameraId, zoneId) => {
    const current = zoneByCamera[cameraId];
    if ((current?.id || null) === (zoneId || null)) return;
    if (zoneId) {
      const target = zones.find((z) => z.id === zoneId);
      await accessRulesService.setZoneCameras(organizationId, zoneId, [...new Set([...(target?.camera_ids || []), cameraId])]);
    } else if (current) {
      await accessRulesService.setZoneCameras(organizationId, current.id, current.camera_ids.filter((id) => id !== cameraId));
    }
  }, [organizationId, zones, zoneByCamera]);

  const handleZonePick = useCallback(async (camera, key) => {
    if (key === '__manage') { setPanel('zones'); return; }
    if (key === '__new') { setZoneEditor({ zone: null, preset: { policy: 'restricted', cameraIds: [camera.id] } }); return; }
    const zoneId = key === 'none' ? null : key;
    try {
      await setCameraZone(camera.id, zoneId);
      const zone = zones.find((z) => z.id === zoneId);
      success(zone ? `${camera.name} is now in ${zoneType(zone.policy).label} · ${zone.name}` : `${camera.name} now follows the default rules`);
      loadZones();
    } catch (e) {
      showError(e?.response?.status === 403 ? 'Only an administrator can change zones.'
        : e?.response?.data?.message || 'Could not change the zone.');
    }
  }, [setCameraZone, zones, success, showError, loadZones]);

  const handleCreateCamera = () => {
    setEditingCamera(null);
    form.resetFields();
    const defaultType = 'ATTENDANCE';
    form.setFieldsValue({
      fps: 10,
      resolution: '640x480',
      confidence_threshold: 0.6,
      liveness_check_enabled: true,
      // Attendance management defaults
      management_type: defaultType,
      ...getManagementFlags(defaultType),
      auto_check_out_hours: 12,
      require_manual_approval: false,
      notification_enabled: true,
      high_mount: false,
      person_evidence: getManagementFlags(defaultType).visitor_tracking_enabled,
      crowd_mode: false,
      detection_enabled: true,
      recognition_enabled: true,
      zone_id: null,
      ...LIVE_VIEW_DEFAULTS,
    });
    setShowModal(true);
  };

  const handleEditCamera = (camera) => {
    setEditingCamera(camera);
    const normalizedType = deriveManagementType(camera);
    form.setFieldsValue({
      ...LIVE_VIEW_DEFAULTS,
      detection_enabled: true,
      recognition_enabled: true,
      ...camera,
      high_mount: camera.source_config?.high_mount === true,
      person_evidence: camera.source_config?.person_evidence ?? !!camera.visitor_tracking_enabled,
      crowd_mode: camera.source_config?.crowd_mode === true,
      // The stream URL is never sent to the browser; empty = keep the current one
      source_url: '',
      management_type: normalizedType,
      ...getManagementFlags(normalizedType),
      zone_id: zoneByCamera[camera.id]?.id || null,
    });
    setShowModal(true);
  };

  const handleDeleteCamera = async (cameraId, cameraName) => {
    if (!window.confirm(`Are you sure you want to delete camera "${cameraName}"?`)) {
      return;
    }

    try {
      await camerasService.delete(cameraId, false);
      success('Camera deleted successfully!');
      fetchCameras();
    } catch (error) {
      console.error('Error deleting camera:', error);
      const statusCode = error.response?.status;
      const errorMessage = error.response?.data?.message;

      if (statusCode === 403) {
        showError('Insufficient Permissions: You cannot delete cameras. Contact your administrator.');
      } else {
        showError(errorMessage || 'Failed to delete camera');
      }
    }
  };

  const reportUpdateError = (error, what) => {
    console.error(`Error updating camera ${what}:`, error);
    if (error.response?.status === 403) {
      showError(`Insufficient Permissions: You cannot change ${what}. Contact your administrator.`);
    } else {
      showError(error.response?.data?.message || `Failed to update ${what}`);
    }
  };

  // Enable/disable only touches this camera's row; the rest of the table stays as it is
  const handleToggleStatus = async (camera) => {
    setBusy((b) => ({ ...b, [camera.id]: true }));
    try {
      const res = camera.is_active
        ? await camerasService.disable(camera.id)
        : await camerasService.enable(camera.id);
      replaceCamera(res?.data);
      success(camera.is_active ? 'Camera switched off' : 'Camera switched on. It may take a few seconds to connect.');
      refreshStatus();
    } catch (error) {
      reportUpdateError(error, 'camera status');
    } finally {
      setBusy((b) => ({ ...b, [camera.id]: false }));
    }
  };

  const handleToggleProcessing = async (camera, field) => {
    const label = field === 'detection_enabled' ? 'face detection' : 'face recognition';
    setBusy((b) => ({ ...b, [camera.id]: true }));
    try {
      const res = await camerasService.update(camera.id, { [field]: !camera[field] });
      replaceCamera(res?.data);
      success(`${label[0].toUpperCase()}${label.slice(1)} ${camera[field] ? 'disabled' : 'enabled'} for ${camera.name}`);
      refreshStatus();
    } catch (error) {
      reportUpdateError(error, label);
    } finally {
      setBusy((b) => ({ ...b, [camera.id]: false }));
    }
  };

  const handleRestart = async (camera) => {
    try {
      await camerasService.restart(camera.id);
      success(`Reconnecting ${camera.name}...`);
      setTimeout(refreshStatus, 3000);
    } catch (error) {
      reportUpdateError(error, 'the camera stream');
    }
  };

  const handleSubmit = async (values) => {
    let savedCameraId = null;
    try {
      const managementFlags = getManagementFlags(values.management_type);
      const sourceConfig = {
        ...editingCamera?.source_config,
        high_mount: !!values.high_mount,
        person_evidence: !!values.person_evidence,
        crowd_mode: !!values.crowd_mode,
      };

      if (editingCamera) {
        const payload = {
          name: values.name,
          camera_type: values.camera_type,
          source_type: values.source_type,
          location_id: values.location_id,
          // Only sent when a new URL was typed; the current one is kept otherwise
          ...(values.source_url?.trim() ? { source_url: values.source_url.trim() } : {}),
          source_config: sourceConfig,
          stream_url: values.stream_url, // Add stream_url to payload
          resolution: values.resolution,
          fps: values.fps,
          confidence_threshold: values.confidence_threshold,
          liveness_check_enabled: values.liveness_check_enabled,
          is_active: values.is_active,
          detection_enabled: values.detection_enabled,
          recognition_enabled: values.recognition_enabled,
          // Attendance Management Fields
          ...managementFlags,
          management_type: values.management_type,
          auto_check_out_hours: values.auto_check_out_hours,
          require_manual_approval: values.require_manual_approval,
          notification_enabled: values.notification_enabled,
          // Live view
          live_view_enabled: values.live_view_enabled,
          face_overlay_enabled: values.face_overlay_enabled,
          overlay_show_names: values.overlay_show_names,
          overlay_show_confidence: values.overlay_show_confidence,
        };
        await camerasService.update(editingCamera.id, payload);
        savedCameraId = editingCamera.id;
        success('Camera updated successfully!');
      } else {
        const payload = {
          organization_id: organizationId,
          name: values.name,
          camera_type: values.camera_type,
          source_type: values.source_type,
          location_id: values.location_id,
          source_url: values.source_url?.trim() || null,
          source_config: sourceConfig,
          stream_url: values.stream_url, // Add stream_url to payload
          resolution: values.resolution,
          fps: values.fps,
          confidence_threshold: values.confidence_threshold,
          liveness_check_enabled: values.liveness_check_enabled,
          detection_enabled: values.detection_enabled,
          recognition_enabled: values.recognition_enabled,
          // Attendance Management Fields
          ...managementFlags,
          management_type: values.management_type,
          auto_check_out_hours: values.auto_check_out_hours,
          require_manual_approval: values.require_manual_approval,
          notification_enabled: values.notification_enabled,
          // Live view
          live_view_enabled: values.live_view_enabled,
          face_overlay_enabled: values.face_overlay_enabled,
          overlay_show_names: values.overlay_show_names,
          overlay_show_confidence: values.overlay_show_confidence,
        };
        const created = await camerasService.create(payload);
        savedCameraId = created?.data?.id || null;
        success('Camera created successfully!');
        setHasCreatePermission(true);
      }

      // The zone is kept by the access rules, not the camera: set it once the camera is saved
      if (zonesOn && canEditRules && savedCameraId
          && (values.zone_id || null) !== (zoneByCamera[savedCameraId]?.id || null)) {
        try {
          await setCameraZone(savedCameraId, values.zone_id || null);
          loadZones();
        } catch (zoneError) {
          showError(`The camera was saved, but its zone could not be changed: ${zoneError?.response?.data?.message || 'please try again from the camera list.'}`);
        }
      }

      setShowModal(false);
      form.resetFields();
      fetchCameras();
      refreshStatus();
      loadDoors();
    } catch (error) {
      console.error('Error saving camera:', error);
      const statusCode = error.response?.status;
      const errorMessage = error.response?.data?.message;

      // Handle permission errors
      if (statusCode === 403) {
        if (!editingCamera) {
          setHasCreatePermission(false);
        }
        showError(`Insufficient Permissions: You cannot ${editingCamera ? 'update' : 'create'} cameras. Contact your administrator.`);
      } else {
        showError(errorMessage || `Failed to ${editingCamera ? 'update' : 'create'} camera`);
      }
    }
  };

  // A door line or zone in use on a camera that can't check faces
  const isBlind = useCallback((cam) => !!(doorByCamera[cam.id]?.item?.config?.active_version || zoneByCamera[cam.id]?.is_active)
    && faceCheckingOff(cam), [doorByCamera, zoneByCamera]);

  const filteredCameras = useMemo(() => cameras.filter((cam) => {
    const term = searchTerm.toLowerCase();
    const matchesSearch = !term
      || cam.name?.toLowerCase().includes(term)
      || cam.id?.toLowerCase().includes(term)
      || cam.location?.name?.toLowerCase().includes(term);
    const connection = statusOf(cam).connection_status;
    const matchesStatus =
      filterStatus === 'all' ||
      (filterStatus === 'active' && cam.is_active) ||
      (filterStatus === 'inactive' && !cam.is_active) ||
      (filterStatus === 'online' && connection === 'online') ||
      (filterStatus === 'issues' && ISSUE_STATES.has(connection));
    const matchesType = filterType === 'all' || cam.camera_type === filterType;
    const matchesRule = filterRule === 'all'
      || (filterRule === 'door' && !!doorByCamera[cam.id])
      || (filterRule === 'zone' && !!zoneByCamera[cam.id])
      || (filterRule === 'blind' && faceCheckingOff(cam));
    return matchesSearch && matchesStatus && matchesType && matchesRule;
  }), [cameras, searchTerm, filterStatus, filterType, filterRule, statusOf, doorByCamera, zoneByCamera]);

  const { page, setPage, pageSize, setPageSize, total: cameraTotal, offset, pageItems: pagedCameras } = usePagination(filteredCameras, {
    initialPageSize: 25,
    resetKey: `${searchTerm}|${filterStatus}|${filterType}|${filterRule}`,
  });
  const tableWrap = useStickyTableHead();

  const summary = useMemo(() => {
    const counts = { total: cameras.length, online: 0, issues: 0, disabled: 0 };
    cameras.forEach((cam) => {
      const connection = statusOf(cam).connection_status;
      if (connection === 'online') counts.online += 1;
      else if (ISSUE_STATES.has(connection)) counts.issues += 1;
      if (!cam.is_active) counts.disabled += 1;
    });
    return counts;
  }, [cameras, statusOf]);

  const logsCamera = cameras.find((c) => c.id === logsCameraId) || null;

  const doors = overview?.entrances || [];
  const doorLineCount = Object.keys(doorByCamera).length;
  const doorText = doors.length
    ? `${doors.length} door${doors.length === 1 ? '' : 's'}, ${doorLineCount} camera${doorLineCount === 1 ? '' : 's'} with a door line`
    : 'not set up: count attendance only when people cross';
  const zoneText = (() => {
    if (emergencyActive) {
      return `emergency: alerts paused until ${new Date(emergency.until).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
    }
    if (!zones.length) return 'none yet: alert on anyone in a red zone or restricted area';
    const counts = ZONE_TYPE_ORDER.map((policy) => [policy, zones.filter((z) => z.policy === policy && z.is_active).length])
      .filter(([, n]) => n > 0)
      .map(([policy, n]) => `${n} ${zoneType(policy).nouns[n === 1 ? 0 : 1]}`);
    const off = zones.filter((z) => !z.is_active).length;
    return [...counts, off ? `${off} switched off` : null].filter(Boolean).join(', ');
  })();
  const blindCount = cameras.filter(isBlind).length;
  const showRules = doorsOn || zonesOn;
  const headers = ['#', 'Preview', 'Camera', 'Place', ...(showRules ? ['Door & zone'] : []),
    'Connection', 'Face checking', 'Last picture', 'Last activity', 'Switched on', 'Actions'];

  const handleHeaderFilterChange = (value) => {
    setHeaderFilter(value);
    setFilterRule(['door', 'zone', 'blind'].includes(value) ? value : 'all');

    switch (value) {
      case 'active':
        setFilterStatus('active');
        setFilterType('all');
        break;
      case 'inactive':
        setFilterStatus('inactive');
        setFilterType('all');
        break;
      case 'online':
        setFilterStatus('online');
        setFilterType('all');
        break;
      case 'issues':
        setFilterStatus('issues');
        setFilterType('all');
        break;
      case 'check_in':
        setFilterStatus('all');
        setFilterType(CAMERA_TYPES.CHECK_IN);
        break;
      case 'check_out':
        setFilterStatus('all');
        setFilterType(CAMERA_TYPES.CHECK_OUT);
        break;
      case 'cctv':
        setFilterStatus('all');
        setFilterType(CAMERA_TYPES.CCTV);
        break;
      case 'atypes':
      case 'all':
      default:
        setFilterStatus('all');
        setFilterType('all');
        break;
    }
  };


  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader size="large" />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="ah-card overflow-visible relative">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between relative z-30">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100">
                <svg className="w-[1.2857rem] h-[1.2857rem] text-brand-700" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
                </svg>
              </span>
              <h2 className="font-display text-lg sm:text-xl font-bold tracking-tight text-fg">
                Cameras
              </h2>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-ink-600">
              {organization?.name ? `${organization.name} · ` : ''}
              {summary.total} camera{summary.total === 1 ? '' : 's'}
              {' · '}<span className="font-semibold text-green-700">{summary.online} online</span>
              {summary.issues > 0 && <>{' · '}<span className="font-semibold text-red-700">{summary.issues} need attention</span></>}
              {summary.disabled > 0 && <>{' · '}{summary.disabled} disabled</>}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 xl:justify-end w-full xl:w-auto">
            <div className="relative w-full sm:w-64 md:w-72">
              <svg className="w-4 h-4 text-ink-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-4.35-4.35M16 10.5A5.5 5.5 0 115 10.5a5.5 5.5 0 0111 0z" />
              </svg>
              <input
                type="text"
                placeholder="Search by name, ID or location..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="ah-input h-10 pl-9 pr-3"
              />
            </div>

            <div className="relative min-w-[12.8571rem]">
              <svg className="w-4 h-4 text-ink-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4h18M6 10h12M10 16h4" />
              </svg>
              <Select
                value={headerFilter}
                onChange={handleHeaderFilterChange}
                className="camera-filter-ant-select w-[13.5714rem]"
                dropdownClassName="camera-filter-ant-dropdown"
                suffixIcon={(
                  <svg className="w-4 h-4 text-ink-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                  </svg>
                )}
                options={[
                  { value: 'all', label: 'All' },
                  { value: 'online', label: 'Working' },
                  { value: 'issues', label: 'Needs attention' },
                  { value: 'active', label: 'Switched on' },
                  { value: 'inactive', label: 'Switched off' },
                  { value: 'check_in', label: 'Entry' },
                  { value: 'check_out', label: 'Exit' },
                  { value: 'cctv', label: 'CCTV' },
                  ...(doorsOn ? [{ value: 'door', label: 'With a door line' }] : []),
                  ...(zonesOn ? [{ value: 'zone', label: 'In a zone' }] : []),
                  ...(showRules ? [{ value: 'blind', label: 'Face checking off' }] : []),
                ]}
              />
            </div>

            <div className="group relative shrink-0" data-help-target="cameras.add">
              <button
                onClick={handleCreateCamera}
                disabled={!hasCreatePermission}
                className={`px-4 py-2.5 text-sm rounded-lg font-semibold transition-all duration-200 ease-out border ${hasCreatePermission
                  ? 'bg-brand-600 text-white border-brand-600 hover:bg-brand-700 hover:border-brand-700 hover:shadow-lg hover:-translate-y-0.5 cursor-pointer'
                  : 'bg-ink-300 text-ink-500 cursor-not-allowed opacity-60'
                  }`}
              >
                <span className="inline-flex items-center gap-2">
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
                  </svg>
                  Add Camera
                </span>
              </button>
              {!hasCreatePermission && (
                <div className="absolute bottom-full right-0 mb-2 w-max bg-ink-900 text-white text-xs py-2 px-3 rounded-lg opacity-0 group-hover:opacity-100 transition-opacity whitespace-nowrap">
                  <LuLock className="ah-icon" aria-hidden="true" /> You don't have permission to create cameras
                </div>
              )}
            </div>
          </div>
        </div>
        {showRules && (
          <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5 sm:px-5">
            {doorsOn && (
              <SetupChip icon={DoorOpen} title="Doors" text={doorText} onClick={() => setPanel('doors')} helpTarget="cameras.doors" />
            )}
            {doorsOn && doors.length > 0 && (
              <SetupChip icon={reviewCount ? AlertTriangle : ListChecks} tone={reviewCount ? 'amber' : 'ink'}
                title={reviewCount ? `${reviewCount} crossing${reviewCount === 1 ? '' : 's'} to review` : 'Crossings'}
                text={reviewCount ? null : 'nothing to review'} onClick={() => setPanel('crossings')} helpTarget="cameras.crossings" />
            )}
            {zonesOn && (
              <SetupChip icon={emergencyActive ? Siren : ShieldAlert} tone={emergencyActive ? 'red' : 'ink'}
                title="Zones & alerts" text={zoneText} onClick={() => setPanel('zones')} helpTarget="cameras.zones" />
            )}
            {blindCount > 0 && (
              <button type="button" onClick={() => handleHeaderFilterChange('blind')}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-red-600 hover:underline">
                <AlertTriangle className="h-3.5 w-3.5" />
                {blindCount} zone/door camera{blindCount === 1 ? '' : 's'} with face checking off
              </button>
            )}
          </div>
        )}
      </div>

      {/* Cameras Table */}
      {filteredCameras.length === 0 ? (
        <div className="ah-card text-center py-14 px-6">
          <div className="mb-4 flex justify-center">
            <svg className="w-12 h-12 text-ink-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
            </svg>
          </div>
          <h3 className="text-base font-semibold text-fg mb-1">No cameras found</h3>
          <p className="text-sm text-fg-muted mb-5">
            {searchTerm || filterStatus !== 'all' || filterType !== 'all'
              ? 'Try adjusting your search or filters'
              : 'Get started by adding your first camera'}
          </p>
          {!searchTerm && filterStatus === 'all' && filterType === 'all' && (
            <button
              onClick={handleCreateCamera}
              className="inline-flex items-center gap-2 px-5 py-2.5 bg-brand-600 text-white text-sm font-semibold rounded-lg border border-brand-600 hover:bg-brand-700 hover:border-brand-700 hover:shadow-lg hover:-translate-y-0.5 transition-all duration-200 ease-out"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
              </svg>
              Add Camera
            </button>
          )}
        </div>
      ) : (
        <div className="ah-card">
          <div ref={tableWrap.ref} className={tableWrap.className}>
            <table className="min-w-full">
              <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                <tr>
                  {headers.map((h) => (
                    <th key={h} className="px-3 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {pagedCameras.map((camera, idx) => (
                  <CameraRow
                    key={camera.id}
                    index={offset + idx + 1}
                    camera={camera}
                    status={statusOf(camera)}
                    now={now}
                    busy={!!busy[camera.id]}
                    onLive={setLiveCamera}
                    onLogs={setLogsCameraId}
                    onEdit={handleEditCamera}
                    onDelete={handleDeleteCamera}
                    onToggleEnabled={handleToggleStatus}
                    onToggleProcessing={handleToggleProcessing}
                    onRestart={handleRestart}
                    showRules={showRules}
                    door={doorByCamera[camera.id]}
                    zone={zoneByCamera[camera.id]}
                    doorsOn={doorsOn}
                    zonesOn={zonesOn}
                    canEditRules={canEditRules}
                    zoneMenu={zoneMenu}
                    onDoor={openDoorEditor}
                    onZonePick={handleZonePick}
                    onOpenZones={openZones}
                  />
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar page={page} pageSize={pageSize} total={cameraTotal} onPageChange={setPage} onPageSizeChange={setPageSize} itemLabel="cameras" />
        </div>
      )}

      {/* Create/Edit Modal */}
      <Modal
        title={
          <div className="py-1">
            <div className="font-display text-xl font-bold text-fg leading-tight">
              {editingCamera ? 'Edit Camera' : 'Add a Camera'} <HelpLink className="ml-1 align-middle" />
            </div>
            {!editingCamera && (
              <p className="text-sm text-ink-500 mt-2">
                Tell us about the camera. Fields marked <span className="text-red-500 font-semibold">*</span> are needed.
              </p>
            )}
          </div>
        }
        open={showModal}
        onCancel={() => {
          setShowModal(false);
          form.resetFields();
        }}
        footer={null}
        width={735}
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={handleSubmit}
          className="mt-4"
        >
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl border border-ink-200 p-5">
              <h3 className="text-[1.0714rem] font-semibold text-fg mb-4">About this camera</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Form.Item
                  name="name"
                  label="Camera Name"
                  rules={[{ required: true, message: 'Please give the camera a name' }]}
                >
                  <Input placeholder="e.g. Main Gate Camera 1" />
                </Form.Item>
                <Form.Item
                  name="camera_type"
                  label="What is this camera for?"
                  rules={[{ required: true, message: 'Please choose what the camera is for' }]}
                >
                  <Select placeholder="Choose one">
                    <Option value={CAMERA_TYPES.CHECK_IN}>Entry camera (people coming in)</Option>
                    <Option value={CAMERA_TYPES.CHECK_OUT}>Exit camera (people leaving)</Option>
                    <Option value={CAMERA_TYPES.CCTV}>General monitoring (CCTV)</Option>
                  </Select>
                </Form.Item>
                <Form.Item
                  name="source_type"
                  label="How is it connected?"
                  rules={[{ required: true, message: 'Please choose how the camera is connected' }]}
                >
                  <Select placeholder="Choose one">
                    <Option value={CAMERA_SOURCE_TYPES.IP_CAMERA}>Network (IP) camera</Option>
                    <Option value={CAMERA_SOURCE_TYPES.USB_CAMERA}>USB camera plugged into a computer</Option>
                    <Option value={CAMERA_SOURCE_TYPES.RTSP_STREAM}>Video stream link (RTSP)</Option>
                  </Select>
                </Form.Item>
                <Form.Item
                  name="location_id"
                  label="Where is it placed?"
                  rules={[{ required: true, message: 'Please choose where the camera is placed' }]}
                >
                  <Select placeholder="Choose a site or area">
                    {locations.map((loc) => (
                      <Option key={loc.id} value={loc.id}>
                        {loc.name} {loc.location_type ? `(${loc.location_type})` : ''}
                      </Option>
                    ))}
                  </Select>
                </Form.Item>
                <Form.Item
                  name="source_url"
                  label="Video link (RTSP)"
                  extra={editingCamera
                    ? `Current: ${editingCamera.source_url_masked || 'not set'}. Leave blank to keep it.`
                    : 'Ask whoever installed the camera for this link. It usually looks like rtsp://user:password@192.168.1.100:554/stream. The password is kept private on the server.'}
                  rules={[{
                    validator: (_, value) => (!value || STREAM_URL_PATTERN.test(value.trim())
                      ? Promise.resolve()
                      : Promise.reject(new Error('The link must start with rtsp:// or rtsps://'))),
                  }]}
                >
                  <Input.Password
                    visibilityToggle
                    autoComplete="off"
                    placeholder={editingCamera ? 'Leave blank to keep the current URL' : 'rtsp://192.168.1.100:554/stream'}
                  />
                </Form.Item>
                <details className="md:col-span-2 rounded-lg border border-ink-200 px-4 py-2">
                  <summary className="cursor-pointer text-sm font-medium text-fg-muted hover:text-fg">Advanced settings (usually not needed)</summary>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
                <Form.Item
                  name="stream_url"
                  label="Browser preview link (optional)"
                  extra="Only if your camera also has a web link for viewing. Use https://: when the app is opened over https, browsers block http:// links inside the page (they still open in a new tab)."
                >
                  <Input placeholder="https://example.com/stream" />
                </Form.Item>
                <Form.Item
                  name="resolution"
                  label="Video size (optional)"
                  extra="For example 640x480"
                >
                  <Input placeholder="640x480" />
                </Form.Item>
                <Form.Item
                  name="fps"
                  label="Pictures per second"
                >
                  <InputNumber className="w-full" min={1} max={60} placeholder="10" />
                </Form.Item>
                <Form.Item
                  name="confidence_threshold"
                  label="How sure a match must be"
                  extra="A number from 0 to 1. Higher means fewer wrong matches but more people missed. Leave as is if unsure."
                >
                  <InputNumber className="w-full" min={0} max={1} step={0.1} placeholder="0.6" />
                </Form.Item>
                <Form.Item
                  name="liveness_check_enabled"
                  label="Reject photos and phone screens"
                  valuePropName="checked"
                  extra="Helps stop someone holding up a photo or phone to the camera."
                >
                  <Switch />
                </Form.Item>
                  </div>
                </details>
              </div>
            </div>
            <div className="rounded-xl border border-ink-200 p-5 h-fit">
              <h3 className="text-[1.0714rem] font-semibold text-fg mb-4">What should this camera do?</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Form.Item
                  name="management_type"
                  label="Used for"
                  rules={[{ required: true, message: 'Please choose what this camera is used for' }]}
                >
                  <Select
                    placeholder="Choose one"
                    onChange={(value) => {
                      const flags = getManagementFlags(value);
                      form.setFieldsValue(flags);
                      if (!editingCamera && !form.isFieldTouched('person_evidence')) {
                        form.setFieldValue('person_evidence', flags.visitor_tracking_enabled);
                      }
                    }}
                  >
                    <Option value="ATTENDANCE">Employee attendance</Option>
                    <Option value="VISITORS">Visitors</Option>
                    <Option value="PEOPLE_LOGS">Entry log (everyone it sees)</Option>
                    <Option value="MIXED">All modules (Attendance, Visitors &amp; Entry log)</Option>
                  </Select>
                </Form.Item>
                <Form.Item name="auto_check_out_hours" label="Check people out automatically after">
                  <InputNumber className="w-full" min={1} max={24} placeholder="12" addonAfter="hours" />
                </Form.Item>
                <div className="hidden">
                <Form.Item name="attendance_enabled" label="Enable Attendance Tracking" valuePropName="checked">
                  <Switch disabled />
                </Form.Item>
                <Form.Item name="visitor_tracking_enabled" label="Enable Visitor Tracking" valuePropName="checked">
                  <Switch disabled />
                </Form.Item>
                <Form.Item name="people_logs_enabled" label="Enable People Logs" valuePropName="checked">
                  <Switch disabled />
                </Form.Item>
                </div>
                <Form.Item name="require_manual_approval" label="Ask a person to approve each match" valuePropName="checked">
                  <Switch />
                </Form.Item>
                <Form.Item
                  name="notification_enabled"
                  label="Send notifications"
                  valuePropName="checked"
                  extra="Bell alerts for unknown people, spoofs and unauthorized visitors seen here, and when this camera goes offline. Alerts are still recorded when off."
                >
                  <Switch defaultChecked />
                </Form.Item>
                {editingCamera && (
                  <Form.Item name="is_active" label="Camera switched on" valuePropName="checked">
                    <Switch />
                  </Form.Item>
                )}
                {zonesOn && canEditRules && (
                  <Form.Item
                    name="zone_id"
                    label="Security zone"
                    className="md:col-span-2"
                    extra={zones.length
                      ? 'Who may be seen here. A red zone or restricted area raises an alert for anyone who is not allowed.'
                      : 'No zones yet. Add them under "Zones & alerts" above the camera list.'}
                  >
                    <Select
                      allowClear
                      placeholder="No zone (default rules)"
                      disabled={!zones.length}
                      options={[...zones]
                        .sort((a, b) => ZONE_TYPE_ORDER.indexOf(a.policy) - ZONE_TYPE_ORDER.indexOf(b.policy) || a.name.localeCompare(b.name))
                        .map((z) => ({
                          value: z.id,
                          label: (
                            <span className="flex items-center gap-2">
                              <span className={`h-2 w-2 shrink-0 rounded-full ${ZONE_TONES[zoneType(z.policy).tone].dot}`} />
                              {z.name}
                              <span className="text-xs text-ink-400">{zoneType(z.policy).label}{z.is_active ? '' : ' (switched off)'}</span>
                            </span>
                          ),
                        }))}
                    />
                  </Form.Item>
                )}
              </div>
            </div>
          </div>
          <details className="mt-6 rounded-xl border border-ink-200 px-5 py-3">
            <summary className="cursor-pointer text-sm font-semibold text-fg">Advanced: face matching and live view (usually not needed)</summary>
          <div className="rounded-xl border border-ink-200 p-5 mt-4">
            <h3 className="text-[1.0714rem] font-semibold text-fg mb-1">Face matching</h3>
            <p className="text-xs text-ink-500 mb-4">
              Switch these off to pause face matching on this camera without removing it. Changes apply within a few seconds and do not affect other cameras.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <Form.Item name="detection_enabled" label="Look for faces" valuePropName="checked"
                extra="Off: the camera still shows a picture, but no faces are looked for.">
                <Switch />
              </Form.Item>
              <Form.Item name="high_mount" label="High-mounted camera" valuePropName="checked"
                extra="Use the main stream and more detail to find small faces. This increases bandwidth and processing load.">
                <Switch disabled={detectionEnabled === false} />
              </Form.Item>
              <Form.Item name="recognition_enabled" label="Recognise who it is" valuePropName="checked"
                extra="Off: faces are found but not matched, so no attendance or visitor entries are recorded.">
                <Switch disabled={detectionEnabled === false} />
              </Form.Item>
              <Form.Item name="crowd_mode" label="Crowded entrance" valuePropName="checked"
                extra="Check all eligible faces in each processed frame. This can reduce frame rate on slower devices.">
                <Switch disabled={detectionEnabled === false} />
              </Form.Item>
              <Form.Item name="person_evidence" label="Person evidence" valuePropName="checked"
                extra="Show people without a clear face. Save a boxed snapshot for review after repeated sightings. Camera and zone alert settings still apply.">
                <Switch disabled={detectionEnabled === false} />
              </Form.Item>
            </div>
          </div>
          <div className="rounded-xl border border-ink-200 p-5 mt-6">
            <h3 className="text-[1.0714rem] font-semibold text-fg mb-1">Live view on screen</h3>
            <p className="text-xs text-ink-500 mb-4">
              Choose what people see when they open this camera's live picture. This does not change attendance or visitor records.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <Form.Item name="live_view_enabled" label="Allow live viewing" valuePropName="checked"
                extra="Let people watch this camera's live picture">
                <Switch />
              </Form.Item>
              <Form.Item name="face_overlay_enabled" label="Draw boxes around faces" valuePropName="checked"
                extra="Shows a box around each face on the live picture">
                <Switch disabled={!liveViewEnabled} />
              </Form.Item>
              <Form.Item name="overlay_show_names" label="Show Names" valuePropName="checked"
                extra="Label recognised people by name">
                <Switch disabled={!liveViewEnabled || !faceOverlayEnabled} />
              </Form.Item>
              <Form.Item name="overlay_show_confidence" label="Show match score" valuePropName="checked"
                extra="Shows how sure the match is, next to each face">
                <Switch disabled={!liveViewEnabled || !faceOverlayEnabled} />
              </Form.Item>
            </div>
          </div>
          </details>
          <div className="flex justify-end gap-3 mt-6 pt-6 border-t">
            <button
              type="button"
              onClick={() => {
                setShowModal(false);
                form.resetFields();
              }}
              className="px-6 py-2 bg-ink-100 text-ink-700 rounded-lg hover:bg-ink-200 transition-all font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-6 py-2 bg-brand-600 text-white rounded-lg hover:shadow-lg transition-all font-semibold"
            >
              {editingCamera ? 'Save Changes' : 'Add Camera'}
            </button>
          </div>
        </Form>
      </Modal>

      <CameraLiveView
        camera={liveCamera}
        open={!!liveCamera}
        onClose={() => setLiveCamera(null)}
      />

      <CameraLogsDrawer
        camera={logsCamera}
        status={logsCamera ? statusOf(logsCamera) : null}
        open={!!logsCamera}
        onClose={() => setLogsCameraId(null)}
        onRestart={handleRestart}
        now={now}
      />

      {/* Camera setup panels: doors (door lines), crossings to review, zones & alerts */}
      <Drawer open={panel === 'doors'} onClose={() => setPanel(null)} width={DRAWER_WIDTH} destroyOnHidden
        title={<span className="inline-flex items-center gap-2"><DoorOpen className="h-5 w-5 text-brand-700" />Doors &amp; direction<HelpLink /></span>}>
        <EntrancesPanel organizationId={organizationId} overview={overview} locations={locations}
          canEdit={canEditRules} onChanged={loadDoors} onSetUp={openDoorEditor} />
      </Drawer>
      <Drawer open={panel === 'crossings'} onClose={() => setPanel(null)} width={DRAWER_WIDTH} destroyOnHidden
        title={<span className="inline-flex items-center gap-2"><ListChecks className="h-5 w-5 text-brand-700" />Door crossings<HelpLink /></span>}>
        <CrossingsPanel organizationId={organizationId} canEdit={canEditRules} onChanged={loadDoors} />
      </Drawer>
      <Drawer open={panel === 'zones'} onClose={() => setPanel(null)} width="min(860px, 100vw)" destroyOnHidden
        title={<span className="inline-flex items-center gap-2"><ShieldAlert className="h-5 w-5 text-brand-700" />Zones &amp; alerts<HelpLink /></span>}>
        <ZonesPanel organizationId={organizationId} zones={zones} cameras={cameras} emergency={emergency}
          emergencyActive={emergencyActive} canEdit={canEditRules} onChanged={loadZones}
          onEmergencyChange={setEmergency}
          onEdit={(zone, preset) => setZoneEditor({ zone, preset })} />
      </Drawer>

      <EntranceCameraEditor
        open={!!doorEditor}
        organizationId={organizationId}
        camera={doorEditor?.camera}
        defaultEntranceId={doorEditor?.entranceId}
        entrances={doors}
        onClose={() => { setDoorEditor(null); loadDoors(); }}
        onChanged={loadDoors}
      />
      <ZoneEditor
        open={!!zoneEditor}
        organizationId={organizationId}
        zone={zoneEditor?.zone || null}
        preset={zoneEditor?.preset}
        cameras={cameras}
        zones={zones}
        modules={modules}
        workingHours={organization?.working_hours}
        canEdit={canEditRules}
        onClose={() => setZoneEditor(null)}
        onSaved={() => { setZoneEditor(null); loadZones(); }}
        onRefresh={loadZones}
      />
    </div>
  );
};

export default OrganizationCameras;
