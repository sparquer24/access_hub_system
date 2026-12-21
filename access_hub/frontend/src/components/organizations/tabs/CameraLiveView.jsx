import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Modal, Switch, Segmented } from 'antd';
import { Maximize2, Camera as CameraIcon, ExternalLink, ScanFace, Video } from 'lucide-react';
import { io } from 'socket.io-client';
import { camerasService } from '../../../services/organizationsService';
import { tokenUtils } from '../../../utils/tokenUtils';
import { SOCKET_URL } from '../../../config';

// Frames are pushed over the websocket; polling is the fallback when it can't connect.
// How long to wait for the websocket subscription before falling back
const SOCKET_TIMEOUT_MS = 5000;
// Delay between polls while frames arrive (the pipeline publishes at most ~5 fps)
const POLL_MS = 200;
// Delay between polls while there is nothing to show, or the tab is hidden
const IDLE_POLL_MS = 1500;
// A frame older than this is shown as delayed instead of live
const STALE_SECONDS = 3;
const RECENT_LIMIT = 15;

// spoof: a face shown on a phone / screen / photo; verifying: tracked, identity not confirmed yet
const COLORS = { known: '#16a34a', unknown: '#f59e0b', spoof: '#dc2626', verifying: '#3b82f6', unverified: '#d97706' };
const STATUS_LABELS = { unknown: 'Unknown', spoof: 'Spoof (photo/screen)', verifying: 'Verifying…', unverified: 'Person · face unclear' };

const isBrowserPlayable = (url) => /^https?:\/\//i.test(url || '');

// An https page (the public domain) may not embed http:// media: the browser blocks it
// as mixed content and shows nothing. Opening it in its own tab still works.
const isMixedContent = (url) =>
  typeof window !== 'undefined' && window.location.protocol === 'https:' && /^http:\/\//i.test(url || '');

const directStreamKind = (url) => {
  const path = (url || '').split('?')[0].toLowerCase();
  if (/\.(m3u8|mp4|webm|ogg)$/.test(path)) return 'video';
  if (/(\.jpe?g|\.mjpe?g|mjpeg|snapshot|\.cgi)$/.test(path)) return 'image';
  return 'page'; // e.g. a mediamtx WebRTC/HLS player page
};

const faceLabel = (face, show) => {
  let label = face.status === 'known' ? (show.names && face.name) || 'Known' : STATUS_LABELS[face.status] || 'Unknown';
  if (face.track_id != null) label += ` #${face.track_id}`;
  if (show.scores && face.score != null) label += ` ${(face.score * 100).toFixed(0)}%`;
  return label;
};

const formatCaptureTime = (ts) => {
  if (!ts) return '–';
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
};

const CameraLiveView = ({ camera, open, onClose }) => {
  const canvasRef = useRef(null);
  const containerRef = useRef(null);
  const imageRef = useRef(null);
  const facesRef = useRef([]);
  const lastTsRef = useRef(null);
  const frameTimesRef = useRef([]);
  const objectUrlRef = useRef(null);

  const [mode, setMode] = useState('recognition');
  const [live, setLive] = useState(null); // last update without the image, plus receivedAt
  const [transport, setTransport] = useState(null); // 'websocket' | 'polling'
  const [clock, setClock] = useState(() => Date.now());
  const [error, setError] = useState(null);
  const [fps, setFps] = useState(0);
  const [recent, setRecent] = useState([]);
  const [hasImage, setHasImage] = useState(false);
  const [show, setShow] = useState({ boxes: true, names: true, scores: true });

  const settings = live?.settings || {
    live_view_enabled: camera?.live_view_enabled ?? true,
    face_overlay_enabled: camera?.face_overlay_enabled ?? true,
    overlay_show_names: camera?.overlay_show_names ?? true,
    overlay_show_confidence: camera?.overlay_show_confidence ?? false,
  };

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    const img = imageRef.current;
    if (!canvas || !img) return;
    if (canvas.width !== img.width || canvas.height !== img.height) {
      canvas.width = img.width;
      canvas.height = img.height;
    }
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0);
    if (!show.boxes) return;

    const scale = Math.max(1, img.width / 640);
    ctx.font = `600 ${Math.round(13 * scale)}px Inter, system-ui, sans-serif`;
    ctx.textBaseline = 'top';
    facesRef.current.forEach((face) => {
      const [x1, y1, x2, y2] = face.box;
      const color = COLORS[face.status] || COLORS.unknown;
      if (Array.isArray(face.body_box) && face.body_box.length === 4) {
        const [bx1, by1, bx2, by2] = face.body_box;
        ctx.save();
        ctx.lineWidth = 1.5 * scale;
        ctx.strokeStyle = color;
        ctx.globalAlpha = 0.7;
        ctx.setLineDash([6 * scale, 4 * scale]);
        ctx.strokeRect(bx1, by1, bx2 - bx1, by2 - by1);
        ctx.restore();
      }
      ctx.lineWidth = (face.event ? 3 : 2) * scale;
      ctx.strokeStyle = color;
      ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);

      const label = faceLabel(face, show);
      const pad = 4 * scale;
      const textH = 13 * scale + pad * 2;
      const textW = ctx.measureText(label).width + pad * 2;
      const labelY = y1 - textH >= 0 ? y1 - textH : y2;
      ctx.fillStyle = color;
      ctx.fillRect(x1 - ctx.lineWidth / 2, labelY, textW, textH);
      ctx.fillStyle = '#ffffff';
      ctx.fillText(label, x1 + pad - ctx.lineWidth / 2, labelY + pad);
    });
  }, [show]);

  useEffect(() => { draw(); }, [draw]);

  // Keep the local toggles within what the camera's settings allow
  useEffect(() => {
    setShow((s) => ({
      boxes: s.boxes && settings.face_overlay_enabled,
      names: s.names && settings.overlay_show_names,
      scores: s.scores && settings.overlay_show_confidence,
    }));
  }, [settings.face_overlay_enabled, settings.overlay_show_names, settings.overlay_show_confidence]);

  // Reset when another camera is opened
  useEffect(() => {
    if (!open) return;
    imageRef.current = null;
    facesRef.current = [];
    lastTsRef.current = null;
    frameTimesRef.current = [];
    setLive(null);
    setTransport(null);
    setError(null);
    setFps(0);
    setRecent([]);
    setHasImage(false);
    setShow({
      boxes: camera?.face_overlay_enabled ?? true,
      names: camera?.overlay_show_names ?? true,
      scores: camera?.overlay_show_confidence ?? false,
    });
    setMode(camera?.live_view_enabled === false && isBrowserPlayable(camera?.stream_url) ? 'direct' : 'recognition');
  }, [open, camera?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Receive frames while the recognition view is open
  useEffect(() => {
    if (!open || mode !== 'recognition' || !camera?.id) return undefined;
    let cancelled = false;
    let timer = null;
    let socket = null;
    let polling = false;

    const rememberRecent = (faces, ts) => {
      const known = faces.filter((f) => f.status === 'known' && f.name);
      if (!known.length) return;
      setRecent((prev) => {
        const next = prev.filter((r) => !known.some((f) => f.name === r.name));
        known.forEach((f) => next.unshift({ name: f.name, person_type: f.person_type, ts }));
        return next.slice(0, RECENT_LIMIT);
      });
    };

    // One update, pushed or polled. imageSrc is null when the frame hasn't changed.
    const apply = (data, imageSrc) => {
      const { image, ...rest } = data;
      setLive({ ...rest, receivedAt: Date.now() });
      setError(null);
      if (!data.available) {
        if (imageSrc?.startsWith('blob:')) URL.revokeObjectURL(imageSrc);
        return;
      }
      facesRef.current = data.faces || [];
      if (!imageSrc) {
        draw();
        return;
      }
      lastTsRef.current = data.ts;
      const times = frameTimesRef.current;
      times.push(performance.now());
      while (times.length > 10) times.shift();
      if (times.length > 1) {
        setFps((times.length - 1) / ((times[times.length - 1] - times[0]) / 1000));
      }
      rememberRecent(facesRef.current, data.ts);
      const img = new Image();
      img.onload = () => {
        const previous = objectUrlRef.current;
        objectUrlRef.current = imageSrc.startsWith('blob:') ? imageSrc : null;
        if (previous && previous !== imageSrc) URL.revokeObjectURL(previous);
        if (cancelled) return;
        imageRef.current = img;
        setHasImage(true);
        draw();
      };
      img.src = imageSrc;
    };

    const tick = async () => {
      let delay = IDLE_POLL_MS;
      if (!document.hidden) {
        try {
          const { data } = await camerasService.getLive(camera.id, lastTsRef.current);
          if (cancelled) return;
          apply(data, data.image ? `data:image/jpeg;base64,${data.image}` : null);
          if (data.available) delay = POLL_MS;
        } catch (err) {
          if (cancelled) return;
          const status = err.response?.status;
          setError(
            status === 403
              ? "You don't have access to this camera's live view."
              : err.response?.data?.message || 'Could not reach the live view service.'
          );
        }
      }
      if (!cancelled) timer = setTimeout(tick, delay);
    };

    // The polling path goes through the API client, which refreshes an expired token
    // and reports permission errors, so a refused subscription also lands here.
    const startPolling = () => {
      if (polling || cancelled) return;
      polling = true;
      clearTimeout(timer);
      socket?.disconnect();
      setTransport('polling');
      tick();
    };

    const subscribe = () => {
      socket.emit('live_view_subscribe', { camera_id: camera.id, token: tokenUtils.getAccessToken() }, (ack) => {
        if (cancelled || polling) return;
        if (ack?.ok) {
          clearTimeout(timer);
          setTransport('websocket');
        } else {
          startPolling();
        }
      });
    };

    // Stop the stream while the tab is hidden; it costs bandwidth for nothing
    const onVisibility = () => {
      if (polling || !socket?.connected) return;
      if (document.hidden) socket.emit('live_view_unsubscribe', { camera_id: camera.id });
      else subscribe();
    };

    socket = io(SOCKET_URL, { transports: ['websocket'], reconnectionAttempts: 5 });
    timer = setTimeout(startPolling, SOCKET_TIMEOUT_MS);
    // Fires again after a reconnect, which needs a fresh subscription
    socket.on('connect', () => {
      if (!document.hidden) subscribe();
    });
    socket.on('live_view_frame', (data) => {
      if (cancelled || polling || data.camera_id !== camera.id) return;
      apply(data, data.image ? URL.createObjectURL(new Blob([data.image], { type: 'image/jpeg' })) : null);
    });
    socket.io.on('reconnect_failed', startPolling);
    document.addEventListener('visibilitychange', onVisibility);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
      socket.disconnect();
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    };
  }, [open, mode, camera?.id, draw]);

  // Pushed frames carry their age when sent, so keep counting while none arrive
  useEffect(() => {
    if (!open || mode !== 'recognition') return undefined;
    const id = setInterval(() => setClock(Date.now()), 250);
    return () => clearInterval(id);
  }, [open, mode]);

  const handleFullscreen = () => {
    containerRef.current?.requestFullscreen?.();
  };

  const handleSnapshot = () => {
    const canvas = canvasRef.current;
    if (!canvas || !imageRef.current) return;
    const link = document.createElement('a');
    link.download = `${camera.name || 'camera'}-${new Date().toISOString().replace(/[:.]/g, '-')}.jpg`;
    link.href = canvas.toDataURL('image/jpeg', 0.92);
    link.click();
  };

  const hasFrame = live?.available && hasImage;
  const frameAge = live?.available ? live.age_seconds + Math.max(0, clock - live.receivedAt) / 1000 : 0;
  const delayed = live?.available && frameAge > STALE_SECONDS;
  // The camera's plain stream, shown because the face recognizer isn't publishing frames
  const streamOnly = live?.available && live.source === 'stream';

  const statusBadge = () => {
    if (mode === 'direct') return null;
    if (live?.available) {
      return (
        <span
          title={transport === 'websocket' ? 'Frames pushed over WebSocket' : 'WebSocket unavailable, polling for frames'}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold ${delayed ? 'bg-orange-100 text-orange-700' : 'bg-green-100 text-green-700'}`}>
          <span className={`h-2 w-2 rounded-full ${delayed ? 'bg-orange-500' : 'bg-green-500 animate-pulse'}`} />
          {delayed ? `Delayed ${frameAge.toFixed(1)}s` : `Live · ${fps ? fps.toFixed(1) : '–'} fps (${frameAge.toFixed(1)}s age)`}
          {transport === 'polling' && <span className="font-normal opacity-75">· polling</span>}
          {streamOnly && <span className="font-normal opacity-75">· no recognition</span>}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-ink-100 text-ink-600">
        <span className="h-2 w-2 rounded-full bg-ink-400" />
        No signal
      </span>
    );
  };

  const placeholder = () => {
    let title = 'Waiting for frames…';
    let text = "Connecting to the camera stream. If nothing appears within a few seconds, open the camera's Status & logs to see whether its stream is connected.";
    if (error) {
      title = 'Live view unavailable';
      text = error;
    } else if (live && !live.server_enabled) {
      title = 'Live view is not configured on the server';
      text = 'Set LIVE_VIEW_REDIS_URL for the backend and the face recognizer.';
    } else if (live && !settings.live_view_enabled) {
      title = 'Live view is turned off for this camera';
      text = 'Turn on "Live View" in Edit Camera → Live View & Face Recognition.';
    } else if (camera && !camera.is_active) {
      title = 'Camera is disabled';
      text = 'Enable the camera so the pipeline starts processing its stream.';
    }
    return (
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center px-6">
        <Video className="w-10 h-10 text-ink-500 mb-3" aria-hidden="true" />
        <div className="text-sm font-semibold text-white">{title}</div>
        <p className="mt-1 text-xs text-ink-300 max-w-md">{text}</p>
      </div>
    );
  };

  const currentFaces = live?.available ? live.faces || [] : [];
  const knownCount = currentFaces.filter((f) => f.status === 'known').length;

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={825}
      title={
        <div className="flex flex-wrap items-center gap-3 pr-8">
          <span className="font-display text-lg font-bold text-fg">{camera?.name}</span>
          {statusBadge()}
          {camera?.location?.name && (
            <span className="text-xs text-ink-500">{camera.location.name}</span>
          )}
        </div>
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <Segmented
          value={mode}
          onChange={setMode}
          options={[
            { value: 'recognition', label: <span className="inline-flex items-center gap-1.5"><ScanFace className="w-4 h-4" />Face recognition view</span> },
            {
              value: 'direct',
              label: <span className="inline-flex items-center gap-1.5"><Video className="w-4 h-4" />Direct stream</span>,
              disabled: !camera?.stream_url,
            },
          ]}
        />
        {mode === 'recognition' && (
          <div className="flex flex-wrap items-center gap-4 text-sm text-ink-700">
            <label className="inline-flex items-center gap-2">
              <Switch size="small" checked={show.boxes} disabled={!settings.face_overlay_enabled}
                onChange={(v) => setShow((s) => ({ ...s, boxes: v }))} />
              Face boxes
            </label>
            <label className="inline-flex items-center gap-2">
              <Switch size="small" checked={show.names} disabled={!settings.overlay_show_names || !show.boxes}
                onChange={(v) => setShow((s) => ({ ...s, names: v }))} />
              Names
            </label>
            <label className="inline-flex items-center gap-2">
              <Switch size="small" checked={show.scores} disabled={!settings.overlay_show_confidence || !show.boxes}
                onChange={(v) => setShow((s) => ({ ...s, scores: v }))} />
              Confidence
            </label>
            <button type="button" onClick={handleSnapshot} disabled={!hasFrame} title="Save snapshot"
              className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-brand-600 hover:bg-brand-50 disabled:opacity-40 disabled:cursor-not-allowed">
              <CameraIcon className="w-4 h-4" />
            </button>
            <button type="button" onClick={handleFullscreen} title="Full screen"
              className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-brand-600 hover:bg-brand-50">
              <Maximize2 className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>

      {mode === 'recognition' ? (
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_260px] gap-4">
          <div ref={containerRef} className="relative bg-black rounded-xl overflow-hidden aspect-video flex items-center justify-center">
            <canvas
              ref={canvasRef}
              className={`max-w-full max-h-full ${hasFrame ? '' : 'invisible'}`}
              style={{ objectFit: 'contain' }}
            />
            {hasFrame && (
              <div className="absolute bottom-3 left-3 flex items-center gap-2 px-2.5 py-1 rounded-md bg-black/75 backdrop-blur-sm text-white text-xs font-mono select-none pointer-events-none z-10 border border-white/10">
                <span className={`h-2 w-2 rounded-full ${delayed ? 'bg-amber-400' : 'bg-green-400 animate-pulse'}`} />
                <span className="font-semibold">{formatCaptureTime(live?.ts)}</span>
                <span className="text-white/40">·</span>
                <span className={delayed ? 'text-amber-300 font-semibold' : 'text-emerald-300'}>
                  {delayed ? `Delayed (${frameAge.toFixed(1)}s)` : `${frameAge.toFixed(1)}s age`}
                </span>
                {live?.width && live?.height && (
                  <>
                    <span className="text-white/40">·</span>
                    <span className="text-white/60">{live.width}×{live.height}</span>
                  </>
                )}
              </div>
            )}
            {!hasFrame && placeholder()}
          </div>

          <div className="space-y-4">
            {hasFrame && (
              <div className="rounded-xl border border-ink-200 p-3 bg-ink-50/50">
                <div className="text-[0.7857rem] font-semibold uppercase tracking-wider text-fg-subtle mb-2">Capture Details</div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <span className="text-ink-400 block text-[0.7143rem]">Capture Time</span>
                    <span className="font-mono text-ink-800 font-semibold">{formatCaptureTime(live?.ts)}</span>
                  </div>
                  <div>
                    <span className="text-ink-400 block text-[0.7143rem]">Frame Age</span>
                    <span className={`font-mono font-semibold ${delayed ? 'text-amber-600' : 'text-emerald-600'}`}>
                      {frameAge.toFixed(1)}s {delayed ? '(delayed)' : ''}
                    </span>
                  </div>
                  {live?.width && live?.height && (
                    <div>
                      <span className="text-ink-400 block text-[0.7143rem]">Resolution</span>
                      <span className="font-mono text-ink-800">{live.width}×{live.height}</span>
                    </div>
                  )}
                  <div>
                    <span className="text-ink-400 block text-[0.7143rem]">Framerate</span>
                    <span className="font-mono text-ink-800">{fps ? `${fps.toFixed(1)} fps` : '–'}</span>
                  </div>
                </div>
              </div>
            )}

            <div className="rounded-xl border border-ink-200 p-4">
              <div className="text-xs font-semibold uppercase tracking-wider text-fg-subtle mb-2">In frame now</div>
              {streamOnly ? (
                <p className="text-xs text-amber-700">
                  Showing the camera stream without face recognition: the recognition service is not
                  processing this camera (stopped, or detection is turned off for it).
                </p>
              ) : !settings.face_overlay_enabled ? (
                <p className="text-xs text-ink-500">Face overlay is turned off for this camera.</p>
              ) : currentFaces.length === 0 ? (
                <p className="text-xs text-ink-500">No people detected.</p>
              ) : (
                <>
                  <p className="text-sm text-ink-700 mb-2">
                    {currentFaces.length} {currentFaces.length === 1 ? 'person' : 'people'} · {knownCount} recognised
                  </p>
                  <ul className="space-y-1.5">
                    {currentFaces.map((f, i) => (
                      <li key={i} className="flex items-center justify-between gap-2 text-sm">
                        <span className="inline-flex items-center gap-2 min-w-0">
                          <span className="h-2.5 w-2.5 rounded-full shrink-0" style={{ background: COLORS[f.status] || COLORS.unknown }} />
                          <span className="truncate text-ink-800">
                            {f.status === 'known' ? f.name || 'Known person' : STATUS_LABELS[f.status] || 'Unknown'}
                          </span>
                        </span>
                        {f.score != null && <span className="text-xs text-ink-500">{(f.score * 100).toFixed(0)}%</span>}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>

            {settings.face_overlay_enabled && settings.overlay_show_names && (
              <div className="rounded-xl border border-ink-200 p-4">
                <div className="text-xs font-semibold uppercase tracking-wider text-fg-subtle mb-2">Recently recognised</div>
                {recent.length === 0 ? (
                  <p className="text-xs text-ink-500">Nobody recognised since you opened this view.</p>
                ) : (
                  <ul className="space-y-1.5 max-h-56 overflow-y-auto">
                    {recent.map((r) => (
                      <li key={r.name} className="flex items-center justify-between gap-2 text-sm">
                        <span className="truncate text-ink-800">{r.name}</span>
                        <span className="text-xs text-ink-500 shrink-0">
                          {new Date(r.ts * 1000).toLocaleTimeString()}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="relative bg-black rounded-xl overflow-hidden aspect-video flex items-center justify-center">
          {!isBrowserPlayable(camera?.stream_url) ? (
            <div className="text-center px-6">
              <div className="text-sm font-semibold text-white">This stream can't play in a browser</div>
              <p className="mt-1 text-xs text-ink-300 max-w-md">
                Browsers can't open RTSP. Use the face recognition view, or set the camera's Stream / Live URL to an
                HTTP(S) stream (HLS .m3u8, MP4, MJPEG or a WebRTC player page).
              </p>
            </div>
          ) : isMixedContent(camera.stream_url) ? (
            <div className="text-center px-6">
              <div className="text-sm font-semibold text-white">This stream can't be shown inside a secure page</div>
              <p className="mt-1 text-xs text-ink-300 max-w-md">
                The camera's Stream / Live URL starts with http://, and browsers block http:// video inside an
                https:// page. Use "Open in new tab", the face recognition view, or give the camera an https:// URL.
              </p>
            </div>
          ) : directStreamKind(camera.stream_url) === 'video' ? (
            <video src={camera.stream_url} className="w-full h-full" controls autoPlay muted playsInline />
          ) : directStreamKind(camera.stream_url) === 'image' ? (
            <img src={camera.stream_url} alt={`${camera.name} stream`} className="max-w-full max-h-full object-contain" />
          ) : (
            <iframe src={camera.stream_url} title={`${camera.name} stream`} className="w-full h-full border-0" allow="autoplay; fullscreen" />
          )}
          {isBrowserPlayable(camera?.stream_url) && (
            <a href={camera.stream_url} target="_blank" rel="noopener noreferrer"
              className="absolute top-3 right-3 inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-black/60 text-white text-xs hover:bg-black/80">
              <ExternalLink className="w-3.5 h-3.5" /> Open in new tab
            </a>
          )}
        </div>
      )}
    </Modal>
  );
};

export default CameraLiveView;
