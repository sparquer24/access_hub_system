import React, { useState } from 'react';
import { Button, Popconfirm, Select, Switch, Tag, Tooltip } from 'antd';
import { Plus, Pencil, Trash2, Siren, ShieldBan, ShieldAlert } from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import {
  accessRulesService, zoneType, isStrict, ZONE_TONES, SEVERITY_LABELS, grantLabel, grantExpired, hoursText,
} from '../../../services/accessRulesService';
import ZoneBadge from './ZoneBadge';
import { faceCheckingOff } from './ZoneEditor';

const apiError = (e, fallback) => (e?.response?.status === 403
  ? 'Only an administrator can change zones.'
  : e?.response?.data?.message || fallback);

const EMERGENCY_DURATIONS = [
  { value: 15, label: '15 minutes' }, { value: 30, label: '30 minutes' }, { value: 60, label: '1 hour' },
  { value: 120, label: '2 hours' }, { value: 240, label: '4 hours' }, { value: 480, label: '8 hours' },
];

const timeOf = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

/** Emergency override: pause zone and after-hours alerts during an evacuation or a drill. */
const EmergencyCard = ({ organizationId, emergency, active, onChange }) => {
  const { success, error: showError } = useToast();
  const [minutes, setMinutes] = useState(30);
  const [busy, setBusy] = useState(false);

  const run = async (call, message) => {
    setBusy(true);
    try {
      const res = await call();
      onChange?.(res.data);
      success(message);
    } catch (e) {
      showError(apiError(e, 'Could not change the emergency override.'));
    } finally {
      setBusy(false);
    }
  };

  if (active) {
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-red-300 bg-red-50 p-3">
        <Siren className="h-5 w-5 shrink-0 text-red-600" />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-red-800">Emergency override on until {timeOf(emergency.until)}</div>
          <div className="text-xs text-red-700">
            Zone and after-hours alerts are paused. Blocked people, unknown faces and spoofs still raise alerts.
          </div>
        </div>
        <Button danger loading={busy} onClick={() => run(() => accessRulesService.endEmergency(organizationId), 'Emergency override ended')}>
          End now
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-ink-200 bg-ink-50 p-3">
      <Siren className="h-5 w-5 shrink-0 text-ink-500" />
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold text-ink-900">Emergency override</div>
        <div className="text-xs text-ink-600">During an evacuation or a drill, pause zone and after-hours alerts so people can move freely.</div>
      </div>
      <Select size="small" style={{ width: 130 }} value={minutes} onChange={setMinutes} options={EMERGENCY_DURATIONS} aria-label="How long" />
      <Popconfirm title="Pause zone alerts?" okText="Start" okButtonProps={{ danger: true }}
        description={`For ${EMERGENCY_DURATIONS.find((d) => d.value === minutes)?.label}, nobody raises a zone or after-hours alert.`}
        onConfirm={() => run(() => accessRulesService.startEmergency(organizationId, minutes), 'Emergency override started')}>
        <Button size="small" loading={busy}>Start</Button>
      </Popconfirm>
    </div>
  );
};

const Allowed = ({ zone }) => {
  const grants = zone.grants || [];
  const names = grants.map((g) => (grantExpired(g) ? `${grantLabel(g)} (expired)` : grantLabel(g)));
  if (zone.policy === 'public') return <span>Everyone{names.length ? `; at any time: ${names.join(', ')}` : ''}</span>;
  if (zone.policy === 'staff_only') return <span>All employees{names.length ? `, ${names.join(', ')}` : ''}</span>;
  if (!names.length) return <span className="font-medium text-red-700">Nobody: every person seen raises an alert</span>;
  return <span>{names.join(', ')}</span>;
};

const ZoneCard = ({ zone, cameraById, canEdit, onEdit, onToggle, onDelete }) => {
  const type = zoneType(zone.policy);
  const cams = (zone.camera_ids || []).map((id) => cameraById[id]).filter(Boolean);
  const off = cams.filter(faceCheckingOff);
  const level = SEVERITY_LABELS[zone.severity || type.defaultSeverity];
  return (
    <div className={`relative overflow-hidden rounded-xl border bg-white ${zone.is_active ? 'border-ink-200' : 'border-dashed border-ink-300'}`}>
      <span className={`absolute inset-y-0 left-0 w-1.5 ${zone.is_active ? ZONE_TONES[type.tone].stripe : 'bg-ink-300'}`} />
      <div className="flex flex-wrap items-start justify-between gap-3 py-3 pl-5 pr-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-ink-900">{zone.name}</span>
            <ZoneBadge policy={zone.policy} inactive={!zone.is_active} />
            {!zone.is_active && <Tag className="m-0">Switched off</Tag>}
          </div>
          {zone.description && <p className="mt-0.5 text-xs text-ink-500">{zone.description}</p>}
          <dl className="mt-2 grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs text-ink-700">
            <dt className="text-ink-500">Cameras</dt>
            <dd>
              {cams.length ? cams.map((c) => c.name).join(', ') : <span className="font-medium text-amber-700">None yet: this zone does nothing</span>}
              {off.length > 0 && (
                <Tooltip title={`Face checking is off on ${off.map((c) => c.name).join(', ')}. Turn on Det and Rec in the camera list.`}>
                  <span className="ml-1 font-medium text-amber-700">· {off.length} with face checking off</span>
                </Tooltip>
              )}
            </dd>
            <dt className="text-ink-500">Who may be here</dt>
            <dd><Allowed zone={zone} /></dd>
            <dt className="text-ink-500">Hours</dt>
            <dd>{hoursText(zone)}</dd>
            <dt className="text-ink-500">Alerts</dt>
            <dd>
              {isStrict(zone.policy) || zone.policy === 'staff_only' ? `${level} for people not allowed`
                : zone.schedule === 'always' ? 'None for recognized people' : 'Only after hours'}
              {' · '}unknown faces {zone.alert_unknown ? 'alert' : 'logged only'}
            </dd>
          </dl>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {canEdit && (
            <Tooltip title={zone.is_active ? 'Switch this zone off' : 'Switch this zone on'}>
              <Switch size="small" checked={zone.is_active} onChange={(on) => onToggle(zone, on)}
                aria-label={zone.is_active ? `Switch ${zone.name} off` : `Switch ${zone.name} on`} />
            </Tooltip>
          )}
          <Button size="small" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => onEdit(zone)}>{canEdit ? 'Edit' : 'View'}</Button>
          {canEdit && (
            <Popconfirm title={`Delete ${zone.name}?`} okText="Delete" okButtonProps={{ danger: true }}
              description="Its cameras go back to the default rules and its permissions are removed."
              onConfirm={() => onDelete(zone)}>
              <Button size="small" danger aria-label={`Delete ${zone.name}`} icon={<Trash2 className="h-3.5 w-3.5" />} />
            </Popconfirm>
          )}
        </div>
      </div>
    </div>
  );
};

/**
 * Zones & alerts: every security zone (red zones, restricted areas, staff-only and open
 * areas) with its cameras, who may be there and its hours, plus the emergency override.
 * Editing happens in ZoneEditor (opened by the parent through onEdit).
 */
const ZonesPanel = ({
  organizationId, zones, cameras, emergency, emergencyActive, canEdit, onEdit, onChanged, onEmergencyChange,
}) => {
  const { success, error: showError } = useToast();
  const cameraById = Object.fromEntries((cameras || []).map((c) => [c.id, c]));
  const unzoned = (cameras || []).filter((c) => !zones.some((z) => (z.camera_ids || []).includes(c.id)));

  const toggle = async (zone, on) => {
    try {
      await accessRulesService.updateZone(organizationId, zone.id, { is_active: on });
      success(on ? `${zone.name} switched on` : `${zone.name} switched off`);
      onChanged?.();
    } catch (e) {
      showError(apiError(e, 'Could not change the zone.'));
    }
  };

  const remove = async (zone) => {
    try {
      await accessRulesService.deleteZone(organizationId, zone.id);
      success(`${zone.name} deleted`);
      onChanged?.();
    } catch (e) {
      showError(apiError(e, 'Could not delete the zone.'));
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-ink-600">
        A zone is a place your cameras watch, with one rule about who may be there. When someone who isn't allowed
        is seen, an alert is raised with their photo. Cameras without a zone follow the default rules.
      </p>

      <EmergencyCard organizationId={organizationId} emergency={emergency} active={emergencyActive} onChange={onEmergencyChange} />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink-900">{zones.length ? `${zones.length} zone${zones.length === 1 ? '' : 's'}` : 'No zones yet'}</h3>
        {canEdit && (
          <Button type="primary" icon={<Plus className="h-4 w-4" />} onClick={() => onEdit(null, { policy: 'restricted' })}>Add zone</Button>
        )}
      </div>

      {zones.length === 0 ? (
        <div className="rounded-xl border border-dashed border-ink-300 p-6 text-center">
          <p className="text-sm text-ink-600">Start with the places where an alert matters most.</p>
          {canEdit && (
            <div className="mt-3 flex flex-wrap justify-center gap-2">
              <Button icon={<ShieldBan className="h-4 w-4 text-red-600" />} onClick={() => onEdit(null, { policy: 'no_entry', name: '' })}>
                Add a red zone
              </Button>
              <Button icon={<ShieldAlert className="h-4 w-4 text-amber-600" />} onClick={() => onEdit(null, { policy: 'restricted', name: '' })}>
                Add a restricted area
              </Button>
            </div>
          )}
          <p className="mt-3 text-xs text-ink-500">For example: a red zone for the roof or the machine floor, a restricted area for the server room.</p>
        </div>
      ) : (
        <div className="space-y-2">
          {zones.map((zone) => (
            <ZoneCard key={zone.id} zone={zone} cameraById={cameraById} canEdit={canEdit}
              onEdit={(z) => onEdit(z)} onToggle={toggle} onDelete={remove} />
          ))}
        </div>
      )}

      {zones.length > 0 && unzoned.length > 0 && (
        <p className="text-xs text-ink-500">
          Not in a zone ({unzoned.length}): {unzoned.map((c) => c.name).join(', ')}.
        </p>
      )}
    </div>
  );
};

export default ZonesPanel;
