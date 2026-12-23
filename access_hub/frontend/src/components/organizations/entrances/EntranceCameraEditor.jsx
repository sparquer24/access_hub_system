import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Modal, Input, Select, Slider, Button, Tabs, Tag, Checkbox, Empty, Popconfirm, Tooltip } from 'antd';
import {
  ArrowLeftRight, Eraser, Footprints, MousePointer2, PenLine, Play, Power, RefreshCw, Save, ShieldCheck,
  Square, Trash2, Undo2,
} from 'lucide-react';
import { camerasService } from '../../../services/organizationsService';
import { entrancesService, ENTRANCE_ROLES, CONFIG_STATUS, UNCERTAIN_REASONS } from '../../../services/entrancesService';
import { useToast } from '../../../contexts/ToastContext';
import StatusPill from './StatusPill';
import { ENTRANCE_DEFAULTS } from './EntrancesPanel';

// Drawing surface: coordinates are 0..1 of the frame, the SVG is VIEW_W wide
const VIEW_W = 1000;
const DEFAULT_ASPECT = 16 / 9;
const PREVIEW_REFRESH_MS = 5000;
const LIVE_POLL_MS = 3000;
// Sample walks are densified to this spacing (0..1 units) so they look like a tracked person
const WALK_STEP = 0.02;

const EMPTY_CONFIG = {
  role: 'BOTH', lines: [], inside_zone: null, outside_zone: null, sensitivity: 0.5, min_track_confidence: 0.5,
};

const TOOLS = [
  { id: 'select', label: 'Move', icon: MousePointer2, hint: 'Look only' },
  { id: 'line', label: 'Crossing line', icon: PenLine, hint: 'Click the two ends of the line people cross' },
  { id: 'inside_zone', label: 'Inside area', icon: Square, hint: 'Click the corners of the inside area, then Finish' },
  { id: 'outside_zone', label: 'Outside area', icon: Square, hint: 'Click the corners of the outside area, then Finish' },
  { id: 'walk', label: 'Test walk', icon: Footprints, hint: 'Click along the path someone walks, then add it as a test' },
];

const apiError = (e, fallback) => e?.response?.data?.message || fallback;

const densify = (points) => {
  if (points.length < 2) return points;
  const out = [points[0]];
  for (let i = 1; i < points.length; i += 1) {
    const [x1, y1] = points[i - 1];
    const [x2, y2] = points[i];
    const steps = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / WALK_STEP));
    for (let s = 1; s <= steps; s += 1) out.push([x1 + ((x2 - x1) * s) / steps, y1 + ((y2 - y1) * s) / steps]);
  }
  return out.map(([x, y]) => [Math.round(x * 1e4) / 1e4, Math.round(y * 1e4) / 1e4]);
};

const configFromServer = (cfg) => (cfg ? {
  ...EMPTY_CONFIG,
  ...cfg,
  lines: (cfg.lines || []).map((l) => ({ ...l, p1: [...l.p1], p2: [...l.p2] })),
} : { ...EMPTY_CONFIG });

// Key order differs between the browser and the API (which sorts keys): compare canonically
const canonical = (v) => (Array.isArray(v) ? v.map(canonical)
  : v && typeof v === 'object' ? Object.keys(v).sort().reduce((o, k) => ({ ...o, [k]: canonical(v[k]) }), {}) : v);
const sameConfig = (a, b) => JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));

/** Arrow from a line's middle towards its inside side, in SVG units. */
const insideArrow = (line, H) => {
  const x1 = line.p1[0] * VIEW_W; const y1 = line.p1[1] * H;
  const x2 = line.p2[0] * VIEW_W; const y2 = line.p2[1] * H;
  const len = Math.hypot(x2 - x1, y2 - y1) || 1;
  const nx = (-(y2 - y1) / len) * line.inside;
  const ny = ((x2 - x1) / len) * line.inside;
  const mx = (x1 + x2) / 2; const my = (y1 + y2) / 2;
  const a = 70;
  return { mx, my, ex: mx + nx * a, ey: my + ny * a, ox: mx - nx * 45, oy: my - ny * 45, ix: mx + nx * 95, iy: my + ny * 95 };
};

const EntranceCameraEditor = ({ open, organizationId, camera, entrances, defaultEntranceId, onClose, onChanged }) => {
  const { success, error: showError, warning } = useToast();
  const surfaceRef = useRef(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [aspect, setAspect] = useState(DEFAULT_ASPECT);
  const [server, setServer] = useState(null); // config row from the API
  const [entranceId, setEntranceId] = useState(null);
  const [draft, setDraft] = useState({ ...EMPTY_CONFIG });
  const [tool, setTool] = useState('line');
  const [points, setPoints] = useState([]); // in-progress shape
  const [samples, setSamples] = useState([]);
  const [walkExpected, setWalkExpected] = useState('ENTRY');
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState('draw');
  const [live, setLive] = useState([]);
  const [liveSelected, setLiveSelected] = useState([]);
  const [history, setHistory] = useState([]);
  const [addingDoor, setAddingDoor] = useState(false);
  const [newDoorName, setNewDoorName] = useState('');
  const [extraDoors, setExtraDoors] = useState([]);

  const H = VIEW_W / aspect;
  const savedDraft = useMemo(() => configFromServer(server?.config), [server]);
  const dirty = !server || !sameConfig(draft, savedDraft) || entranceId !== server?.entrance_id;
  const status = server ? server.status : 'not_configured';
  const isTestRunning = server && server.version !== server.active_version;

  // The parent's lists refresh every few seconds: read them through a ref so a refresh never
  // reloads (and resets) the editor while someone is drawing
  const fallbackEntrance = useRef(null);
  fallbackEntrance.current = defaultEntranceId || entrances?.[0]?.id || null;
  const cameraId = camera?.id;

  const load = useCallback(async () => {
    if (!cameraId) return;
    try {
      const res = await entrancesService.getConfig(organizationId, cameraId);
      const cfg = res.data?.config || null;
      setServer(cfg);
      setDraft(configFromServer(cfg?.config));
      setEntranceId(cfg?.entrance_id || fallbackEntrance.current);
      // No door to choose yet: start with naming one
      setAddingDoor(!cfg?.entrance_id && !fallbackEntrance.current);
      setSamples((cfg?.validation_result?.samples || []).map(({ label, expected, points: p }) => ({ label, expected, points: p })));
    } catch (e) {
      showError(apiError(e, 'Could not load this camera’s configuration.'));
    }
  }, [organizationId, cameraId, showError]);

  useEffect(() => {
    if (open) {
      setTab('draw');
      setPoints([]);
      setLive([]);
      setLiveSelected([]);
      setNewDoorName('');
      setExtraDoors([]);
      load();
    }
  }, [open, load]);

  // Live preview of the camera's own stream
  useEffect(() => {
    if (!open || !camera) return undefined;
    let url = null;
    let stopped = false;
    const fetchPreview = async () => {
      try {
        const blob = await camerasService.getPreview(camera.id);
        if (stopped || !blob) return;
        const next = URL.createObjectURL(blob);
        if (url) URL.revokeObjectURL(url);
        url = next;
        setPreviewUrl(next);
      } catch (e) { /* placeholder stays */ }
    };
    fetchPreview();
    const timer = setInterval(fetchPreview, PREVIEW_REFRESH_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
      if (url) URL.revokeObjectURL(url);
      setPreviewUrl(null);
    };
  }, [open, camera]);

  // Live test crossings while the Test tab is open and a draft is being validated
  const loadLive = useCallback(async () => {
    if (!camera) return;
    try {
      const res = await entrancesService.testCrossings(organizationId, camera.id);
      setLive(res.data || []);
    } catch (e) { /* keep the last list */ }
  }, [organizationId, camera]);

  useEffect(() => {
    if (!open || tab !== 'test' || !isTestRunning) return undefined;
    loadLive();
    const timer = setInterval(loadLive, LIVE_POLL_MS);
    return () => clearInterval(timer);
  }, [open, tab, isTestRunning, loadLive]);

  useEffect(() => {
    if (!open || tab !== 'history' || !camera) return;
    entrancesService.history(organizationId, camera.id)
      .then((res) => setHistory(res.data || []))
      .catch(() => setHistory([]));
  }, [open, tab, organizationId, camera, server]);

  // ── drawing ──────────────────────────────────────────────────────────────

  const toNorm = (evt) => {
    const rect = surfaceRef.current.getBoundingClientRect();
    const x = Math.min(Math.max((evt.clientX - rect.left) / rect.width, 0), 1);
    const y = Math.min(Math.max((evt.clientY - rect.top) / rect.height, 0), 1);
    return [Math.round(x * 1e4) / 1e4, Math.round(y * 1e4) / 1e4];
  };

  const onSurfaceClick = (evt) => {
    if (tool === 'select') return;
    const p = toNorm(evt);
    if (tool === 'line') {
      if (points.length === 0) {
        setPoints([p]);
      } else {
        const [p1] = points;
        if (Math.hypot(p[0] - p1[0], p[1] - p1[1]) < 0.03) {
          warning('That line is too short. Click further away for its other end.');
          return;
        }
        setDraft((d) => ({
          ...d,
          lines: [...d.lines, { id: `line${d.lines.length + 1}`, p1, p2: p, inside: 1, kind: 'BOTH' }],
        }));
        setPoints([]);
      }
      return;
    }
    setPoints((prev) => [...prev, p]);
  };

  const finishZone = () => {
    if (points.length < 3) {
      warning('An area needs at least 3 corners.');
      return;
    }
    setDraft((d) => ({ ...d, [tool]: points }));
    setPoints([]);
    setTool('select');
  };

  const addWalk = () => {
    if (points.length < 2) {
      warning('Click at least two points along the walk.');
      return;
    }
    setSamples((s) => [...s, { label: `Walk ${s.length + 1}`, expected: walkExpected, points: densify(points) }]);
    setPoints([]);
  };

  const updateLine = (index, patch) => setDraft((d) => ({
    ...d, lines: d.lines.map((l, i) => (i === index ? { ...l, ...patch } : l)),
  }));

  const removeLine = (index) => setDraft((d) => ({
    ...d, lines: d.lines.filter((_, i) => i !== index).map((l, i) => ({ ...l, id: `line${i + 1}` })),
  }));

  // ── actions ──────────────────────────────────────────────────────────────

  const run = async (fn, okMessage) => {
    setBusy(true);
    try {
      const res = await fn();
      if (res?.data?.config !== undefined) {
        setServer(res.data.config);
      }
      if (okMessage) success(okMessage);
      onChanged?.();
      return res;
    } catch (e) {
      showError(apiError(e, 'That did not work. Please try again.'));
      return null;
    } finally {
      setBusy(false);
    }
  };

  // A door made here appears in the parent's list only after its next refresh
  const doorOptions = useMemo(() => {
    const list = [...(entrances || [])];
    extraDoors.forEach((d) => { if (!list.some((e) => e.id === d.id)) list.push(d); });
    return list.map((e) => ({ value: e.id, label: e.name }));
  }, [entrances, extraDoors]);

  const createDoor = async () => {
    const name = newDoorName.trim();
    if (!name) {
      showError('Give the door a name.');
      return;
    }
    const res = await run(() => entrancesService.create(organizationId, { name, ...ENTRANCE_DEFAULTS }), `${name} added`);
    const door = res?.data;
    if (!door?.id) return;
    setExtraDoors((list) => [...list, door]);
    setEntranceId(door.id);
    setAddingDoor(false);
    setNewDoorName('');
  };

  const save = () => {
    if (!entranceId) {
      showError('Choose the door this camera watches, or add a new one.');
      return null;
    }
    return run(() => entrancesService.saveConfig(organizationId, camera.id, entranceId, draft),
      'Saved. Test it before it is used for attendance.');
  };

  const validate = async () => {
    if (dirty) {
      const saved = await save();
      if (!saved) return;
    }
    if (!samples.length) {
      showError('Draw at least one test walk for each direction (and one where someone stands still).');
      return;
    }
    const res = await run(() => entrancesService.validate(organizationId, camera.id, samples));
    const result = res?.data?.config?.validation_result;
    if (result?.passed) success('All test walks were classified correctly. You can activate it now.');
    else if (result) showError('Some test walks were not classified as expected. See the results below.');
  };

  const confirmLive = () => run(
    () => entrancesService.confirmLiveTest(organizationId, camera.id, liveSelected),
  ).then((res) => {
    const result = res?.data?.config?.validation_result;
    if (result?.passed) success('Live test confirmed. You can activate it now.');
    else if (result) showError(`Still missing: ${(result.missing_directions || []).join(', ')} crossing.`);
  });

  const activate = () => run(() => entrancesService.activate(organizationId, camera.id),
    'Active. This camera now records attendance from crossings only.');
  const deactivate = () => run(() => entrancesService.deactivate(organizationId, camera.id),
    'Deactivated. The camera is back to its old check-in / check-out behaviour.');
  const removeConfig = async () => {
    const res = await run(() => entrancesService.removeConfig(organizationId, camera.id), 'Door line removed.');
    if (res) onClose?.();
  };

  // ── render helpers ───────────────────────────────────────────────────────

  const validation = server?.validation_result;
  const validationCurrent = validation && validation.version === server?.version;
  const canActivate = server && !dirty && server.validated_version === server.version && status !== 'active';

  const renderShapes = () => (
    <>
      {[['outside_zone', '#f97316', 'OUTSIDE'], ['inside_zone', '#22c55e', 'INSIDE']].map(([key, color, label]) => {
        const poly = draft[key];
        if (!poly) return null;
        const pts = poly.map(([x, y]) => `${x * VIEW_W},${y * H}`).join(' ');
        const cx = (poly.reduce((s, p) => s + p[0], 0) / poly.length) * VIEW_W;
        const cy = (poly.reduce((s, p) => s + p[1], 0) / poly.length) * H;
        return (
          <g key={key}>
            <polygon points={pts} fill={color} fillOpacity="0.18" stroke={color} strokeWidth="3" />
            <text x={cx} y={cy} fill={color} fontSize="26" fontWeight="700" textAnchor="middle">{label}</text>
          </g>
        );
      })}
      {draft.lines.map((line) => {
        const a = insideArrow(line, H);
        return (
          <g key={line.id}>
            <line x1={line.p1[0] * VIEW_W} y1={line.p1[1] * H} x2={line.p2[0] * VIEW_W} y2={line.p2[1] * H}
              stroke="#38bdf8" strokeWidth="6" strokeLinecap="round" />
            <line x1={a.mx} y1={a.my} x2={a.ex} y2={a.ey} stroke="#22c55e" strokeWidth="5" markerEnd="url(#arrow)" />
            <text x={a.ix} y={a.iy} fill="#22c55e" fontSize="24" fontWeight="700" textAnchor="middle">IN</text>
            <text x={a.ox} y={a.oy} fill="#f97316" fontSize="24" fontWeight="700" textAnchor="middle">OUT</text>
            <text x={line.p1[0] * VIEW_W + 8} y={line.p1[1] * H - 8} fill="#38bdf8" fontSize="20">{line.id}</text>
          </g>
        );
      })}
      {tab === 'test' && samples.map((s, i) => {
        const result = validationCurrent ? validation.samples?.[i] : null;
        const color = result ? (result.passed ? '#22c55e' : '#ef4444') : '#e5e7eb';
        return (
          <polyline key={`walk-${i}`} points={s.points.map(([x, y]) => `${x * VIEW_W},${y * H}`).join(' ')}
            fill="none" stroke={color} strokeWidth="3" strokeDasharray="10 6" markerEnd="url(#arrow-walk)" />
        );
      })}
      {points.length > 0 && (
        <g>
          <polyline points={points.map(([x, y]) => `${x * VIEW_W},${y * H}`).join(' ')} fill="none"
            stroke="#facc15" strokeWidth="4" strokeDasharray={tool === 'walk' ? '10 6' : undefined} />
          {points.map(([x, y], i) => <circle key={i} cx={x * VIEW_W} cy={y * H} r="7" fill="#facc15" />)}
        </g>
      )}
    </>
  );

  const drawPanel = (
    <div className="space-y-4">
      <div>
        <div className="mb-1 flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-ink-500">
          <span>Door</span>
          {!addingDoor && (
            <button type="button" className="normal-case tracking-normal text-brand-700 hover:underline"
              onClick={() => setAddingDoor(true)}>+ New door</button>
          )}
        </div>
        {addingDoor ? (
          <div className="flex gap-1.5">
            <Input autoFocus size="middle" placeholder="e.g. Main Gate" maxLength={120} value={newDoorName}
              onChange={(e) => setNewDoorName(e.target.value)} onPressEnter={createDoor} />
            <Button type="primary" loading={busy} onClick={createDoor}>Add</Button>
            {doorOptions.length > 0 && <Button onClick={() => { setAddingDoor(false); setNewDoorName(''); }}>Cancel</Button>}
          </div>
        ) : (
          <Select className="w-full" value={entranceId} onChange={setEntranceId} placeholder="Choose the door"
            options={doorOptions} />
        )}
        <p className="mt-1 text-xs text-ink-500">Cameras on the same door count one crossing once, not once per camera.</p>
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">What this camera records</div>
        <Select className="w-full" value={draft.role} onChange={(role) => setDraft((d) => ({ ...d, role }))}
          options={ENTRANCE_ROLES.map((r) => ({ value: r.value, label: r.label }))} />
        <p className="mt-1 text-xs text-ink-500">
          {ENTRANCE_ROLES.find((r) => r.value === draft.role)?.hint}. The camera’s name or type does not matter.
        </p>
      </div>
      <div>
        <div className="mb-1 flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-ink-500">
          <span>Crossing lines</span>
          <span className="normal-case font-normal">{draft.lines.length}/8</span>
        </div>
        {draft.lines.length === 0 && (
          <p className="text-xs text-ink-500">Pick “Crossing line” and click both ends of the doorway line on the picture.</p>
        )}
        {draft.lines.map((line, i) => (
          <div key={line.id} className="mb-2 rounded-lg border border-ink-200 p-2">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-ink-800">{line.id}</span>
              <div className="flex gap-1">
                <Tooltip title="Swap which side is inside">
                  <Button size="small" icon={<ArrowLeftRight className="h-3.5 w-3.5" />}
                    onClick={() => updateLine(i, { inside: -line.inside })}>Flip IN/OUT</Button>
                </Tooltip>
                <Button size="small" danger icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => removeLine(i)} />
              </div>
            </div>
            <Select size="small" className="mt-2 w-full" value={line.kind}
              onChange={(kind) => updateLine(i, { kind })}
              options={[{ value: 'BOTH', label: 'Counts both directions' }, { value: 'ENTRY', label: 'Counts entries only' },
                { value: 'EXIT', label: 'Counts exits only' }]} />
          </div>
        ))}
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">Inside / outside areas (optional)</div>
        <p className="mb-2 text-xs text-ink-500">
          With areas, a crossing also has to start in the outside area and end in the inside area. Areas alone (no line) work too.
        </p>
        <div className="flex flex-wrap gap-2">
          {['inside_zone', 'outside_zone'].map((key) => (draft[key] ? (
            <Button key={key} size="small" icon={<Eraser className="h-3.5 w-3.5" />}
              onClick={() => setDraft((d) => ({ ...d, [key]: null }))}>
              Clear {key === 'inside_zone' ? 'inside' : 'outside'} area
            </Button>
          ) : null))}
        </div>
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">
          Detection sensitivity: {Math.round(draft.sensitivity * 100)}%
        </div>
        <Slider min={0} max={1} step={0.05} value={draft.sensitivity}
          onChange={(sensitivity) => setDraft((d) => ({ ...d, sensitivity }))} tooltip={{ open: false }} />
        <p className="text-xs text-ink-500">Lower = a wider band around the line and more frames needed, so people standing at the door are never counted.</p>
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">
          Minimum tracking confidence: {Math.round(draft.min_track_confidence * 100)}%
        </div>
        <Slider min={0} max={1} step={0.05} value={draft.min_track_confidence}
          onChange={(min_track_confidence) => setDraft((d) => ({ ...d, min_track_confidence }))} tooltip={{ open: false }} />
        <p className="text-xs text-ink-500">Face-match score a person needs before their crossing is credited to them.</p>
      </div>
    </div>
  );

  const testPanel = (
    <div className="space-y-4">
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">1. Test walks on the picture</div>
        <p className="mb-2 text-xs text-ink-500">
          Pick “Test walk”, click along the path a person walks, say what it should count as, and add it. Add one entry, one exit,
          and one where someone just stands or walks around inside.
        </p>
        <div className="mb-2 flex gap-2">
          <Select size="small" value={walkExpected} onChange={setWalkExpected} className="w-36"
            options={[{ value: 'ENTRY', label: 'Should be ENTRY' }, { value: 'EXIT', label: 'Should be EXIT' },
              { value: 'NONE', label: 'Should be nothing' }]} />
          {tool === 'walk' ? (
            <Button size="small" onClick={addWalk} disabled={points.length < 2}>Add walk</Button>
          ) : (
            <Button size="small" icon={<Footprints className="h-3.5 w-3.5" />} onClick={() => { setTool('walk'); setPoints([]); }}>
              Draw a walk
            </Button>
          )}
        </div>
        {samples.map((s, i) => {
          const result = validationCurrent ? validation.samples?.[i] : null;
          return (
            <div key={i} className="mb-1 flex items-center justify-between rounded border border-ink-100 px-2 py-1 text-xs">
              <span>{s.label}: expected <b>{s.expected}</b>{result && <> · detected <b>{result.detected.join(', ')}</b></>}</span>
              <span className="flex items-center gap-1">
                {result && <Tag color={result.passed ? 'green' : 'red'}>{result.passed ? 'OK' : 'Wrong'}</Tag>}
                <Button size="small" type="text" icon={<Trash2 className="h-3.5 w-3.5" />}
                  onClick={() => setSamples((all) => all.filter((_, j) => j !== i))} />
              </span>
            </div>
          );
        })}
        <Button className="mt-2" type="primary" icon={<Play className="h-4 w-4" />} loading={busy} onClick={validate}
          disabled={!samples.length}>Run test walks</Button>
        {validationCurrent && validation.missing_directions?.length > 0 && (
          <p className="mt-1 text-xs text-red-600">Add a walk for: {validation.missing_directions.join(', ')}</p>
        )}
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">2. Or walk through for real</div>
        {!server ? (
          <p className="text-xs text-ink-500">Save the configuration first.</p>
        ) : !isTestRunning ? (
          <p className="text-xs text-ink-500">This version is the active one. Change and save it to test a new version live.</p>
        ) : (
          <>
            <p className="mb-2 text-xs text-ink-500">
              Version {server.version} is running in test mode: walk in and out. Crossings appear here within seconds and never
              count as attendance. Tick the ones that were classified correctly.
            </p>
            {live.length === 0 ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No test crossings yet" /> : (
              <div className="max-h-56 space-y-1 overflow-y-auto">
                {live.map((c) => (
                  <label key={c.id} className="flex cursor-pointer items-center gap-2 rounded border border-ink-100 p-1 text-xs">
                    <Checkbox checked={liveSelected.includes(c.id)}
                      onChange={(e) => setLiveSelected((sel) => (e.target.checked ? [...sel, c.id] : sel.filter((x) => x !== c.id)))} />
                    {c.snapshot && <img src={c.snapshot} alt="" className="h-9 w-9 rounded object-cover" />}
                    <Tag color={c.direction === 'ENTRY' ? 'green' : 'orange'}>{c.direction}</Tag>
                    <span className="flex-1">{c.employee_name || 'Not recognized'}</span>
                    <span className="text-ink-500">{new Date(`${c.capture_time}Z`).toLocaleTimeString()}</span>
                  </label>
                ))}
              </div>
            )}
            <div className="mt-2 flex gap-2">
              <Button size="small" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={loadLive}>Refresh</Button>
              <Button size="small" type="primary" disabled={!liveSelected.length} loading={busy} onClick={confirmLive}>
                These are correct
              </Button>
            </div>
          </>
        )}
      </div>
    </div>
  );

  const ACTIONS = {
    saved: 'Saved', validated: 'Validated', validation_failed: 'Validation failed', activated: 'Activated',
    deactivated: 'Deactivated', removed: 'Removed',
  };
  const historyPanel = history.length === 0 ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No changes yet" /> : (
    <div className="max-h-[28rem] space-y-1 overflow-y-auto">
      {history.map((h) => (
        <div key={h.id} className="rounded border border-ink-100 px-2 py-1 text-xs">
          <div className="flex justify-between">
            <b>{ACTIONS[h.action] || h.action} · v{h.version}</b>
            <span className="text-ink-500">{new Date(`${h.created_at}Z`).toLocaleString()}</span>
          </div>
          <div className="text-ink-500">
            {h.actor || 'system'}
            {h.snapshot?.config && ` · ${ENTRANCE_ROLES.find((r) => r.value === h.snapshot.config.role)?.label || h.snapshot.config.role}, ${h.snapshot.config.lines?.length || 0} line(s)`}
            {h.note && ` · ${h.note}`}
          </div>
        </div>
      ))}
    </div>
  );

  const toolHint = TOOLS.find((t) => t.id === tool)?.hint;
  const isZoneTool = tool === 'inside_zone' || tool === 'outside_zone';

  return (
    <Modal open={open} onCancel={onClose} width={1180} footer={null} destroyOnHidden
      title={(
        <div className="flex items-center gap-3">
          <span>{camera?.name}: door line</span>
          <StatusPill status={status} meta={CONFIG_STATUS} />
          {server?.active_version && (
            <span className="text-xs font-normal text-ink-500">running v{server.active_version}{isTestRunning ? ` · draft v${server.version}` : ''}</span>
          )}
        </div>
      )}>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_340px]">
        <div>
          <div className="mb-2 flex flex-wrap items-center gap-1">
            {TOOLS.map((t) => {
              const Icon = t.icon;
              return (
                <Button key={t.id} size="small" type={tool === t.id ? 'primary' : 'default'}
                  icon={<Icon className="h-3.5 w-3.5" />}
                  onClick={() => { setTool(t.id); setPoints([]); if (t.id === 'walk') setTab('test'); }}>
                  {t.label}
                </Button>
              );
            })}
            {points.length > 0 && (
              <Button size="small" icon={<Undo2 className="h-3.5 w-3.5" />} onClick={() => setPoints((p) => p.slice(0, -1))}>Undo point</Button>
            )}
            {isZoneTool && points.length >= 3 && <Button size="small" type="primary" onClick={finishZone}>Finish area</Button>}
            {tool === 'walk' && points.length >= 2 && <Button size="small" type="primary" onClick={addWalk}>Add walk as {walkExpected}</Button>}
          </div>
          <div ref={surfaceRef} onClick={onSurfaceClick}
            className={`relative w-full overflow-hidden rounded-lg bg-ink-900 ${tool === 'select' ? '' : 'cursor-crosshair'}`}
            style={{ aspectRatio: aspect }}>
            {previewUrl ? (
              <img src={previewUrl} alt="Camera view" draggable={false} className="absolute inset-0 h-full w-full select-none"
                onLoad={(e) => {
                  const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
                  if (w && h) setAspect(w / h);
                }} />
            ) : (
              <div className="absolute inset-x-0 top-2 text-center text-xs text-ink-300">
                No picture from this camera right now. You can still draw; check it once the camera is back.
              </div>
            )}
            <svg className="absolute inset-0 h-full w-full" viewBox={`0 0 ${VIEW_W} ${H}`} preserveAspectRatio="none">
              <defs>
                <marker id="arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse">
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#22c55e" />
                </marker>
                <marker id="arrow-walk" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#e5e7eb" />
                </marker>
              </defs>
              {renderShapes()}
            </svg>
          </div>
          <p className="mt-1 text-xs text-ink-500">
            {toolHint}. Put the line where people are clearly visible on both sides of it, not at the edge of the picture.
          </p>
        </div>
        <div>
          <Tabs activeKey={tab} onChange={setTab} size="small" items={[
            { key: 'draw', label: 'Set up', children: drawPanel },
            { key: 'test', label: 'Test', children: testPanel },
            { key: 'history', label: 'History', children: historyPanel },
          ]} />
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-ink-100 pt-3">
        <div className="text-xs text-ink-500">
          {dirty ? 'Unsaved changes.' : status === 'validation_required' ? 'Saved. Run a test before activating.'
            : status === 'configured' ? 'Tested and ready to activate.' : status === 'active' ? 'This version is recording attendance.' : ''}
          {server?.active_version && isTestRunning && ' The active version keeps running until you activate the new one.'}
        </div>
        <div className="flex flex-wrap gap-2">
          {server && !server.active_version && (
            <Popconfirm title="Remove this camera's door line?" onConfirm={removeConfig}>
              <Button danger disabled={busy}>Remove</Button>
            </Popconfirm>
          )}
          {server?.active_version && (
            <Popconfirm title="Deactivate? The camera goes back to recording by its check-in / check-out type."
              onConfirm={deactivate}>
              <Button icon={<Power className="h-4 w-4" />} disabled={busy}>Deactivate</Button>
            </Popconfirm>
          )}
          <Button icon={<Save className="h-4 w-4" />} onClick={save} loading={busy} disabled={!dirty}>Save</Button>
          <Popconfirm title="Activate? From now on attendance at this camera comes only from people crossing the line."
            onConfirm={activate} disabled={!canActivate}>
            <Button type="primary" icon={<ShieldCheck className="h-4 w-4" />} disabled={!canActivate} loading={busy}>
              Activate v{server?.version || 1}
            </Button>
          </Popconfirm>
        </div>
      </div>
    </Modal>
  );
};

export { UNCERTAIN_REASONS };
export default EntranceCameraEditor;
