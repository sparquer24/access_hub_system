import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Modal, Form, Input, InputNumber, Select, Button, Popconfirm, Segmented, Empty, Tooltip } from 'antd';
import { DoorOpen, Plus, RefreshCw, Settings2, Pencil, Trash2, AlertTriangle, Camera as CameraIcon, Check, X } from 'lucide-react';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import { locationsService } from '../../../services/organizationsService';
import {
  entrancesService, ENTRANCE_ROLES, CONFIG_STATUS, CROSSING_STATUS, UNCERTAIN_REASONS,
} from '../../../services/entrancesService';
import EntranceCameraEditor from '../entrances/EntranceCameraEditor';
import StatusPill from '../entrances/StatusPill';

const OVERVIEW_REFRESH_MS = 10000;
const apiError = (e, fallback) => e?.response?.data?.message || fallback;
const roleLabel = (role) => ENTRANCE_ROLES.find((r) => r.value === role)?.label || '—';
const localTime = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString() : '—');
const seconds = (v) => (v === null || v === undefined ? '—' : v < 60 ? `${v.toFixed(1)} s` : `${Math.round(v / 60)} min`);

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

const OrganizationEntrances = ({ organizationId }) => {
  const { success, error: showError } = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [locations, setLocations] = useState([]);
  const [entranceModal, setEntranceModal] = useState(null); // null | {} (new) | entrance
  const [form] = Form.useForm();
  const [editor, setEditor] = useState(null); // {camera, entranceId}
  const [crossings, setCrossings] = useState([]);
  const [crossingFilter, setCrossingFilter] = useState('uncertain');

  const loadOverview = useCallback(async (quiet = false) => {
    try {
      if (!quiet) setLoading(true);
      const res = await entrancesService.overview(organizationId);
      setData(res.data);
    } catch (e) {
      if (!quiet) showError(apiError(e, 'Could not load the entrances.'));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [organizationId, showError]);

  const loadCrossings = useCallback(async () => {
    try {
      const res = await entrancesService.crossings(organizationId, {
        status: crossingFilter === 'all' ? 'pending,recorded,uncertain,dismissed,ignored' : crossingFilter, limit: 100,
      });
      setCrossings(res.data || []);
    } catch (e) { /* keep last */ }
  }, [organizationId, crossingFilter]);

  useEffect(() => {
    loadOverview();
    locationsService.list({ organization_id: organizationId, per_page: 100 })
      .then((res) => setLocations(res.data?.items || []))
      .catch(() => setLocations([]));
  }, [organizationId, loadOverview]);

  useEffect(() => { loadCrossings(); }, [loadCrossings]);

  useEffect(() => {
    const timer = setInterval(() => { loadOverview(true); loadCrossings(); }, OVERVIEW_REFRESH_MS);
    return () => clearInterval(timer);
  }, [loadOverview, loadCrossings]);

  const entrances = data?.entrances || [];
  const unassigned = data?.unassigned_cameras || [];

  const openEntranceModal = (entrance) => {
    setEntranceModal(entrance || {});
    form.setFieldsValue(entrance ? {
      name: entrance.name, description: entrance.description, location_id: entrance.location_id,
      correlation_window_seconds: entrance.correlation_window_seconds, hold_seconds: entrance.hold_seconds,
      realtime_delay_seconds: entrance.realtime_delay_seconds, max_delay_seconds: entrance.max_delay_seconds,
    } : {
      name: '', description: '', location_id: undefined, correlation_window_seconds: 10, hold_seconds: 4,
      realtime_delay_seconds: 15, max_delay_seconds: 300,
    });
  };

  const saveEntrance = async () => {
    const values = await form.validateFields();
    try {
      if (entranceModal?.id) {
        await entrancesService.update(organizationId, entranceModal.id, values);
        success('Entrance saved');
      } else {
        await entrancesService.create(organizationId, values);
        success('Entrance added. Now add the cameras that watch it.');
      }
      setEntranceModal(null);
      loadOverview(true);
    } catch (e) {
      showError(apiError(e, 'Could not save the entrance.'));
    }
  };

  const deleteEntrance = async (entrance) => {
    try {
      await entrancesService.remove(organizationId, entrance.id);
      success('Entrance removed');
      loadOverview(true);
    } catch (e) {
      showError(apiError(e, 'Could not remove the entrance.'));
    }
  };

  const review = async (crossing, action, direction) => {
    try {
      await entrancesService.review(organizationId, crossing.id, { action, direction });
      success(action === 'approve' ? 'Recorded' : 'Dismissed');
      loadCrossings();
    } catch (e) {
      showError(apiError(e, 'Could not update the crossing.'));
    }
  };

  const uncertainCount = useMemo(() => crossings.filter((c) => c.status === 'uncertain').length, [crossings]);

  if (loading && !data) return <Loader />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-ink-900">Entrances &amp; direction</h2>
          <p className="max-w-3xl text-sm text-ink-600">
            Tell each camera where the doorway is and which side is inside. Attendance is then recorded only when someone actually
            crosses: standing at the door or walking around inside counts for nothing, and two cameras watching the same door
            record one entry, not two. Cameras not set up here keep working by their check-in / check-out type.
          </p>
        </div>
        <div className="flex gap-2">
          <Button icon={<RefreshCw className="h-4 w-4" />} onClick={() => { loadOverview(); loadCrossings(); }}>Refresh</Button>
          <Button type="primary" icon={<Plus className="h-4 w-4" />} onClick={() => openEntranceModal(null)}>Add entrance</Button>
        </div>
      </div>

      {entrances.length === 0 && (
        <div className="rounded-xl border border-dashed border-ink-200 p-8 text-center">
          <DoorOpen className="mx-auto h-8 w-8 text-ink-400" />
          <p className="mt-2 text-sm text-ink-600">No entrances yet. Add your main gate or reception door to begin.</p>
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
            <div className="flex flex-wrap gap-2">
              {unassigned.length > 0 && (
                <Select size="small" className="w-56" placeholder="Add a camera to this entrance" value={null}
                  options={unassigned.map((item) => ({ value: item.camera.id, label: item.camera.name }))}
                  onChange={(cameraId) => {
                    const item = unassigned.find((u) => u.camera.id === cameraId);
                    setEditor({ camera: item.camera, entranceId: entrance.id });
                  }} />
              )}
              <Button size="small" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => openEntranceModal(entrance)}>Edit</Button>
              <Popconfirm title="Remove this entrance? Its cameras must be deactivated first." onConfirm={() => deleteEntrance(entrance)}>
                <Button size="small" danger icon={<Trash2 className="h-3.5 w-3.5" />} />
              </Popconfirm>
            </div>
          </div>
          {entrance.cameras.length === 0 ? (
            <div className="p-4 text-sm text-ink-500">No cameras yet: add the cameras that watch this entrance (from any side).</div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-ink-50 text-left text-xs uppercase tracking-wide text-ink-500">
                <tr>
                  <th className="px-4 py-2">Camera</th>
                  <th className="px-4 py-2">Records</th>
                  <th className="px-4 py-2">Configuration</th>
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
                        <div className="text-xs text-ink-500">Label: {item.camera.camera_type} (not used for attendance once active)</div>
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
                          onClick={() => setEditor({ camera: item.camera, entranceId: entrance.id })}>Set up</Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      ))}

      {unassigned.length > 0 && entrances.length > 0 && (
        <div className="rounded-xl border border-ink-200 bg-white p-4">
          <div className="mb-2 text-sm font-semibold text-ink-900">Cameras not at an entrance</div>
          <div className="flex flex-wrap gap-2">
            {unassigned.map((item) => (
              <span key={item.camera.id} className="rounded-lg bg-ink-50 px-2 py-1 text-xs text-ink-700">
                {item.camera.name} · {item.camera.camera_type} <StatusPill status="not_configured" meta={CONFIG_STATUS} />
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-xl border border-ink-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-100 px-4 py-3">
          <div className="font-semibold text-ink-900">
            Crossings {crossingFilter === 'uncertain' && uncertainCount > 0 && <span className="text-amber-700">({uncertainCount} to review)</span>}
          </div>
          <Segmented size="small" value={crossingFilter} onChange={setCrossingFilter}
            options={[{ value: 'uncertain', label: 'Needs review' }, { value: 'recorded', label: 'Recorded' }, { value: 'all', label: 'All' }]} />
        </div>
        {crossings.length === 0 ? (
          <Empty className="py-6" image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={crossingFilter === 'uncertain' ? 'Nothing to review' : 'No crossings yet'} />
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-ink-50 text-left text-xs uppercase tracking-wide text-ink-500">
              <tr>
                <th className="px-4 py-2">Crossed at</th>
                <th className="px-4 py-2">Person</th>
                <th className="px-4 py-2">Direction</th>
                <th className="px-4 py-2">Entrance</th>
                <th className="px-4 py-2">Seen by</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-100">
              {crossings.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-2">
                    {localTime(c.capture_time)}
                    {c.delayed && <div className="text-xs text-amber-700">delayed footage ({seconds(c.delay_seconds)})</div>}
                  </td>
                  <td className="px-4 py-2">{c.employee_name || '—'}</td>
                  <td className="px-4 py-2 font-medium">{c.direction}</td>
                  <td className="px-4 py-2">{c.entrance_name}</td>
                  <td className="px-4 py-2 text-xs">
                    {[...new Set((c.observations || []).map((o) => `${o.camera_name || 'camera'} (${o.direction})`))].join(', ')}
                  </td>
                  <td className="px-4 py-2">
                    <StatusPill status={c.status} meta={CROSSING_STATUS} />
                    {c.uncertain_reason && (
                      <div className="mt-0.5 text-xs text-ink-500">{UNCERTAIN_REASONS[c.uncertain_reason] || c.uncertain_reason}</div>
                    )}
                  </td>
                  <td className="px-4 py-2 text-right">
                    {c.status === 'uncertain' && (
                      <div className="flex justify-end gap-1">
                        {c.attendance_record_id ? (
                          <Button size="small" icon={<Check className="h-3.5 w-3.5" />} onClick={() => review(c, 'approve')}>Confirm</Button>
                        ) : (
                          <>
                            <Button size="small" onClick={() => review(c, 'approve', 'ENTRY')}>Record entry</Button>
                            <Button size="small" onClick={() => review(c, 'approve', 'EXIT')}>Record exit</Button>
                          </>
                        )}
                        <Button size="small" icon={<X className="h-3.5 w-3.5" />} onClick={() => review(c, 'dismiss')}>Dismiss</Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <Modal open={!!entranceModal} onCancel={() => setEntranceModal(null)} onOk={saveEntrance}
        title={entranceModal?.id ? 'Edit entrance' : 'Add entrance'} okText="Save" destroyOnHidden>
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="Name" rules={[{ required: true, message: 'Give the entrance a name' }]}>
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

      <EntranceCameraEditor
        open={!!editor}
        organizationId={organizationId}
        camera={editor?.camera}
        defaultEntranceId={editor?.entranceId}
        entrances={entrances}
        onClose={() => { setEditor(null); loadOverview(true); }}
        onChanged={() => loadOverview(true)}
      />
    </div>
  );
};

export default OrganizationEntrances;
