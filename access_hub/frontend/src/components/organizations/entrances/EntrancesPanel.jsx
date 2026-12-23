import React, { useState } from 'react';
import { Modal, Form, Input, InputNumber, Select, Button, Popconfirm, Tooltip } from 'antd';
import { DoorOpen, Plus, Settings2, Pencil, Trash2, AlertTriangle, Camera as CameraIcon } from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import { entrancesService, ENTRANCE_ROLES, CONFIG_STATUS } from '../../../services/entrancesService';
import StatusPill from './StatusPill';

export const ENTRANCE_DEFAULTS = {
  correlation_window_seconds: 10, hold_seconds: 4, realtime_delay_seconds: 15, max_delay_seconds: 300,
};

const apiError = (e, fallback) => e?.response?.data?.message || fallback;
const roleLabel = (role) => ENTRANCE_ROLES.find((r) => r.value === role)?.label || '—';
export const seconds = (v) => (v === null || v === undefined ? '—' : v < 60 ? `${v.toFixed(1)} s` : `${Math.round(v / 60)} min`);

const Health = ({ health }) => {
  if (!health) return null;
  const online = health.connection_status === 'online';
  return (
    <div className="text-xs leading-5 text-ink-600">
      <div className="flex items-center gap-1.5">
        <span className={`h-2 w-2 rounded-full ${online ? 'bg-green-500' : 'bg-red-500'}`} />
        {online ? 'Online' : (health.connection_status || 'unknown').replace('_', ' ')}
        {health.processing_status && online && <span className="text-ink-400">· {health.processing_status}</span>}
      </div>
      <div>
        FPS {health.processed_fps ?? '—'} · {health.last_frame_age_seconds == null ? 'no frames yet'
          : `last frame ${seconds(health.last_frame_age_seconds)} ago`}
      </div>
      <div className={health.delayed ? 'font-semibold text-amber-700' : ''}>
        Stream delay {seconds(health.frame_delay_seconds)}
        {health.delayed && (
          <Tooltip title="Frames reach recognition late. Crossings are recorded at the time they were filmed and marked as delayed; very old footage is held for review.">
            <AlertTriangle className="ml-1 inline h-3.5 w-3.5" />
          </Tooltip>
        )}
      </div>
    </div>
  );
};

/**
 * Doors & direction: the organization's entrances, each with the cameras that watch it
 * and their door-line status, and the entrance timing settings. Drawing a camera's
 * door line happens in EntranceCameraEditor, opened by the parent through onSetUp.
 */
const EntrancesPanel = ({ organizationId, overview, locations = [], canEdit = true, onChanged, onSetUp }) => {
  const { success, error: showError } = useToast();
  const [entranceModal, setEntranceModal] = useState(null); // null | {} (new) | entrance
  const [form] = Form.useForm();
  const entrances = overview?.entrances || [];
  const unassigned = overview?.unassigned_cameras || [];

  const openEntranceModal = (entrance) => {
    setEntranceModal(entrance || {});
    form.setFieldsValue(entrance ? {
      name: entrance.name, description: entrance.description, location_id: entrance.location_id,
      correlation_window_seconds: entrance.correlation_window_seconds, hold_seconds: entrance.hold_seconds,
      realtime_delay_seconds: entrance.realtime_delay_seconds, max_delay_seconds: entrance.max_delay_seconds,
    } : { name: '', description: '', location_id: undefined, ...ENTRANCE_DEFAULTS });
  };

  const saveEntrance = async () => {
    const values = await form.validateFields();
    try {
      if (entranceModal?.id) {
        await entrancesService.update(organizationId, entranceModal.id, values);
        success('Door saved');
      } else {
        await entrancesService.create(organizationId, values);
        success('Door added. Now draw the door line on the cameras that watch it.');
      }
      setEntranceModal(null);
      onChanged?.();
    } catch (e) {
      showError(apiError(e, 'Could not save the door.'));
    }
  };

  const deleteEntrance = async (entrance) => {
    try {
      await entrancesService.remove(organizationId, entrance.id);
      success('Door removed');
      onChanged?.();
    } catch (e) {
      showError(apiError(e, 'Could not remove the door.'));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-sm text-ink-600">
          Draw where each camera's doorway is and which side is inside. Attendance is then recorded only when someone
          actually crosses: standing at the door or walking around inside counts for nothing, and two cameras on the
          same door record one entry, not two. Cameras without a door line keep working by their Entry / Exit type.
        </p>
        {canEdit && <Button type="primary" icon={<Plus className="h-4 w-4" />} onClick={() => openEntranceModal(null)}>Add door</Button>}
      </div>

      {entrances.length === 0 && (
        <div className="rounded-xl border border-dashed border-ink-200 p-8 text-center">
          <DoorOpen className="mx-auto h-8 w-8 text-ink-400" />
          <p className="mt-2 text-sm text-ink-600">No doors yet. Add your main gate or reception door to begin.</p>
        </div>
      )}

      {entrances.map((entrance) => (
        <div key={entrance.id} className="rounded-xl border border-ink-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-100 px-4 py-3">
            <div>
              <div className="flex items-center gap-2">
                <DoorOpen className="h-5 w-5 text-ink-500" />
                <span className="font-semibold text-ink-900">{entrance.name}</span>
                {entrance.location_name && <span className="text-sm text-ink-500">· {entrance.location_name}</span>}
              </div>
              <div className="mt-0.5 text-xs text-ink-500">
                Views within {entrance.correlation_window_seconds}s are one crossing · footage over {entrance.realtime_delay_seconds}s
                late is marked delayed, over {seconds(entrance.max_delay_seconds)} late is held for review
              </div>
            </div>
            {canEdit && (
              <div className="flex flex-wrap gap-2">
                {unassigned.length > 0 && (
                  <Select size="small" className="w-56" placeholder="Add a camera to this door" value={null}
                    options={unassigned.map((item) => ({ value: item.camera.id, label: item.camera.name }))}
                    onChange={(cameraId) => {
                      const item = unassigned.find((u) => u.camera.id === cameraId);
                      onSetUp?.(item.camera, entrance.id);
                    }} />
                )}
                <Button size="small" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => openEntranceModal(entrance)}>Edit</Button>
                <Popconfirm title="Remove this door? Its cameras' door lines must be deactivated first." onConfirm={() => deleteEntrance(entrance)}>
                  <Button size="small" danger aria-label={`Remove ${entrance.name}`} icon={<Trash2 className="h-3.5 w-3.5" />} />
                </Popconfirm>
              </div>
            )}
          </div>
          {entrance.cameras.length === 0 ? (
            <div className="p-4 text-sm text-ink-500">No cameras yet: add the cameras that watch this door (from any side).</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-ink-50 text-left text-xs uppercase tracking-wide text-ink-500">
                  <tr>
                    <th className="px-4 py-2">Camera</th>
                    <th className="px-4 py-2">Records</th>
                    <th className="px-4 py-2">Door line</th>
                    <th className="px-4 py-2">Camera health</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {entrance.cameras.map((item) => {
                    const cfg = item.config;
                    const role = cfg?.active_config?.role || cfg?.config?.role;
                    return (
                      <tr key={item.camera.id}>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2 font-medium text-ink-900">
                            <CameraIcon className="h-4 w-4 text-ink-400" />{item.camera.name}
                          </div>
                          <div className="text-xs text-ink-500">Type: {item.camera.camera_type} (not used for attendance once active)</div>
                        </td>
                        <td className="px-4 py-3">{roleLabel(role)}</td>
                        <td className="px-4 py-3">
                          <StatusPill status={item.display_status} meta={CONFIG_STATUS} />
                          <div className="mt-1 text-xs text-ink-500">
                            {cfg?.active_version ? `Running v${cfg.active_version}` : 'Not running'}
                            {cfg && cfg.version !== cfg.active_version ? ` · draft v${cfg.version}` : ''}
                          </div>
                        </td>
                        <td className="px-4 py-3"><Health health={item.health} /></td>
                        <td className="px-4 py-3 text-right">
                          <Button size="small" icon={<Settings2 className="h-3.5 w-3.5" />}
                            onClick={() => onSetUp?.(item.camera, entrance.id)}>{canEdit ? 'Set up' : 'View'}</Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ))}

      {unassigned.length > 0 && entrances.length > 0 && (
        <div className="rounded-xl border border-ink-200 bg-white p-4">
          <div className="mb-2 text-sm font-semibold text-ink-900">Cameras without a door line</div>
          <div className="flex flex-wrap gap-2">
            {unassigned.map((item) => (
              <button key={item.camera.id} type="button" disabled={!canEdit}
                onClick={() => onSetUp?.(item.camera, null)}
                className="rounded-lg bg-ink-50 px-2 py-1 text-xs text-ink-700 hover:bg-brand-50 hover:text-brand-700 disabled:hover:bg-ink-50">
                {item.camera.name} · {item.camera.camera_type}
              </button>
            ))}
          </div>
        </div>
      )}

      <Modal open={!!entranceModal} onCancel={() => setEntranceModal(null)} onOk={saveEntrance}
        title={entranceModal?.id ? 'Edit door' : 'Add door'} okText="Save" destroyOnHidden>
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="Name" rules={[{ required: true, whitespace: true, message: 'Give the door a name' }]}>
            <Input placeholder="e.g. Main Gate" maxLength={120} />
          </Form.Item>
          <Form.Item name="location_id" label="Site / area">
            <Select allowClear placeholder="Optional" options={locations.map((l) => ({ value: l.id, label: l.name }))} />
          </Form.Item>
          <Form.Item name="description" label="Notes">
            <Input.TextArea rows={2} placeholder="e.g. Reception, two cameras on opposite walls" />
          </Form.Item>
          <div className="grid grid-cols-2 gap-x-4">
            <Form.Item name="correlation_window_seconds" label="Same crossing if within (s)"
              tooltip="Views of one person by different cameras this close in time are one crossing">
              <InputNumber min={1} max={120} className="w-full" />
            </Form.Item>
            <Form.Item name="hold_seconds" label="Wait for other cameras (s)"
              tooltip="How long a crossing waits for the other cameras before it is recorded">
              <InputNumber min={0} max={60} className="w-full" />
            </Form.Item>
            <Form.Item name="realtime_delay_seconds" label="Mark delayed after (s)"
              tooltip="Footage older than this when processed is recorded at its real time and marked delayed">
              <InputNumber min={1} max={600} className="w-full" />
            </Form.Item>
            <Form.Item name="max_delay_seconds" label="Hold for review after (s)"
              tooltip="Footage older than this is never recorded automatically; it waits for review">
              <InputNumber min={5} max={86400} className="w-full" />
            </Form.Item>
          </div>
        </Form>
      </Modal>
    </div>
  );
};

export default EntrancesPanel;
