import React, { useCallback, useEffect, useState } from 'react';
import { Drawer, Table, Tag, Segmented, Tooltip } from 'antd';
import { RefreshCw, Copy, RotateCw } from 'lucide-react';
import { camerasService } from '../../../services/organizationsService';
import CameraPreview from './CameraPreview';
import {
  CONNECTION, PROCESSING, STAGE, LOG_STATUS, eventLabel, timeAgo, formatDateTime,
} from './cameraStatus';

const PAGE_SIZE = 25;
const REFRESH_MS = 15000;
const FILTERS = [
  { label: 'All', value: '' },
  { label: 'Errors', value: 'error' },
  { label: 'Warnings', value: 'warning,error' },
  { label: 'Success', value: 'success' },
];

const Field = ({ label, children }) => (
  <div className="min-w-0">
    <div className="text-[0.7857rem] font-semibold uppercase tracking-wide text-fg-subtle">{label}</div>
    <div className="mt-0.5 truncate text-sm text-ink-800">{children ?? '—'}</div>
  </div>
);

const Pill = ({ config, fallback }) => {
  const c = config || fallback;
  return (
    <Tooltip title={c.hint}>
      <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${c.cls}`}>
        {c.dot && <span className={`h-1.5 w-1.5 rounded-full ${c.dot}`} />}
        {c.label}
      </span>
    </Tooltip>
  );
};

/**
 * Camera details (live status, stream and processing counters) and its logs.
 */
const CameraLogsDrawer = ({ camera, status, open, onClose, onRestart, now = Date.now() }) => {
  const [logs, setLogs] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState(null);

  const cameraId = camera?.id;

  const load = useCallback(async () => {
    if (!cameraId) return;
    setLoading(true);
    try {
      const [res, st] = await Promise.all([
        camerasService.getLogs(cameraId, { page, per_page: PAGE_SIZE, ...(filter ? { status: filter } : {}) }),
        camerasService.getStatus(cameraId).catch(() => null),
      ]);
      setLogs(res?.data?.items || []);
      setTotal(res?.data?.pagination?.total || 0);
      if (st?.data) setDetail(st.data);
    } catch (e) {
      console.error('Error loading camera logs:', e);
    } finally {
      setLoading(false);
    }
  }, [cameraId, page, filter]);

  useEffect(() => {
    if (!open) return undefined;
    load();
    const id = setInterval(() => !document.hidden && load(), REFRESH_MS);
    return () => clearInterval(id);
  }, [open, load]);

  useEffect(() => {
    setPage(1);
    setFilter('');
    setDetail(null);
  }, [cameraId]);

  const s = detail || status || {};
  const stream = s.stream || {};
  const proc = s.processing || {};
  const location = camera?.location;

  const columns = [
    {
      title: 'Time',
      dataIndex: 'created_at',
      width: 128,
      render: (v) => (
        <Tooltip title={formatDateTime(v)}>
          <span className="whitespace-nowrap text-xs text-ink-700">{timeAgo(v, now)}</span>
        </Tooltip>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      width: 68,
      render: (v) => <Tag color={LOG_STATUS[v]?.color}>{LOG_STATUS[v]?.label || v}</Tag>,
    },
    {
      title: 'Event',
      dataIndex: 'event_type',
      width: 128,
      render: (v) => <span className="text-xs font-semibold text-ink-800">{eventLabel(v)}</span>,
    },
    {
      title: 'Details',
      dataIndex: 'message',
      render: (v, row) => (
        <div className="text-xs text-ink-700">
          <div className="break-words">{v}</div>
          {row.details?.debug && <div className="mt-1 break-words font-mono text-[0.7857rem] text-ink-500">{row.details.debug}</div>}
        </div>
      ),
    },
    {
      title: 'Source',
      dataIndex: 'source',
      width: 75,
      render: (v) => <span className="text-xs text-ink-500">{v}</span>,
    },
  ];

  return (
    <Drawer
      title={
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate font-display text-lg font-bold text-fg">{camera?.name}</div>
            <div className="text-xs font-normal text-ink-500">Camera status &amp; logs</div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {onRestart && camera?.is_active && (
              <button
                type="button"
                onClick={() => onRestart(camera)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-xs font-semibold text-ink-700 hover:bg-ink-50"
              >
                <RotateCw className="h-3.5 w-3.5" /> Restart stream
              </button>
            )}
            <button
              type="button"
              onClick={load}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-xs font-semibold text-ink-700 hover:bg-ink-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </button>
          </div>
        </div>
      }
      open={open}
      onClose={onClose}
      width={Math.min(735, typeof window !== 'undefined' ? window.innerWidth : 735)}
      destroyOnClose
    >
      {camera && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 md:grid-cols-[320px_1fr]">
            <CameraPreview cameraId={camera.id} previewTs={s.preview_ts} connection={s.connection_status} size="lg" />
            <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
              <Field label="Connection"><Pill config={CONNECTION[s.connection_status]} fallback={CONNECTION.offline} /></Field>
              <Field label="Processing"><Pill config={PROCESSING[s.processing_status]} fallback={PROCESSING.stopped} /></Field>
              <Field label="Detection / Recognition">
                <span className="inline-flex gap-1.5">
                  <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${(STAGE[s.detection_status] || STAGE.idle).cls}`}>
                    Det {(STAGE[s.detection_status] || STAGE.idle).label}
                  </span>
                  <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${(STAGE[s.recognition_status] || STAGE.idle).cls}`}>
                    Rec {(STAGE[s.recognition_status] || STAGE.idle).label}
                  </span>
                </span>
              </Field>
              <Field label="Camera ID">
                <button
                  type="button"
                  className="inline-flex max-w-full items-center gap-1 font-mono text-xs hover:text-brand-700"
                  onClick={() => navigator.clipboard?.writeText(camera.id)}
                  title="Copy camera ID"
                >
                  <span className="truncate">{camera.id}</span> <Copy className="h-3 w-3 shrink-0" />
                </button>
              </Field>
              <Field label="Organization">{camera.organization_name}</Field>
              <Field label="Location">
                {[location?.name, location?.building, location?.floor && `Floor ${location.floor}`].filter(Boolean).join(' · ') || '—'}
              </Field>
              <Field label="Last frame">
                <Tooltip title={formatDateTime(s.last_frame_at)}>{timeAgo(s.last_frame_at, now)}</Tooltip>
              </Field>
              <Field label="Last activity">
                <Tooltip title={formatDateTime(s.last_activity_at)}>{timeAgo(s.last_activity_at, now)}</Tooltip>
              </Field>
              <Field label="Stream">{stream.width ? `${stream.width}×${stream.height}` : '—'}</Field>
              <Field label="Frames read / sent">
                {stream.frames_read != null ? `${stream.frames_read} / ${stream.frames_published ?? 0}` : '—'}
              </Field>
              <Field label="Faces detected / recognised">
                {proc.faces_detected != null || proc.faces_recognized != null
                  ? `${proc.faces_detected ?? 0} / ${proc.faces_recognized ?? 0}` : '—'}
              </Field>
              <Field label="Source URL">
                <span className="font-mono text-xs" title={camera.source_url_masked}>{camera.source_url_masked || '—'}</span>
              </Field>
            </div>
          </div>

          {(s.error_message || proc.last_error) && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
              {s.error_message && <div><span className="font-semibold">Stream: </span>{s.error_message}</div>}
              {proc.last_error && (
                <div className="mt-1">
                  <span className="font-semibold">Recognition: </span>{proc.last_error}
                  <span className="text-red-600"> ({timeAgo(proc.last_error_at, now)})</span>
                </div>
              )}
            </div>
          )}

          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-fg">Logs <span className="font-normal text-ink-500">({total})</span></h3>
              <Segmented
                size="small"
                options={FILTERS}
                value={filter}
                onChange={(v) => { setFilter(v); setPage(1); }}
              />
            </div>
            <Table
              rowKey="id"
              size="small"
              columns={columns}
              dataSource={logs}
              loading={loading && logs.length === 0}
              scroll={{ x: 760 }}
              pagination={{
                current: page,
                pageSize: PAGE_SIZE,
                total,
                showSizeChanger: false,
                onChange: setPage,
              }}
              locale={{ emptyText: 'No log entries yet' }}
            />
          </div>
        </div>
      )}
    </Drawer>
  );
};

export default CameraLogsDrawer;
