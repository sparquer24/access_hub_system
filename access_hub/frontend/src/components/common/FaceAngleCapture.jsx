import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Camera, Check, Loader2, X } from 'lucide-react';
import { faceService } from '../../services/faceService';
import { openCamera, stopCamera } from '../../utils/camera';
import { ANGLE_STEPS, judgeAngle, judgeAuto, poseProgress, toDataUrl } from '../../utils/faceAngles';
import { passportPhotoFromCanvas } from '../../utils/passportPhoto';

const ICONS = { left: ArrowLeft, right: ArrowRight, up: ArrowUp, down: ArrowDown };

// After an angle is taken, wait this long before looking for the next pose
const AUTO_PAUSE_MS = 1500;

const firstMissing = (value, after = -1) => {
  const order = [...ANGLE_STEPS.slice(after + 1), ...ANGLE_STEPS.slice(0, after + 1)];
  return order.find((s) => !value[s.key])?.key || null;
};

/**
 * Guided capture of the extra face angles for enrollment (see utils/faceAngles.js).
 *
 * straightPhoto: the main photo (base64 or data URL); every angle is judged against it.
 * value:         { [angleKey]: { image, check } } of the accepted angles.
 * onChange:      receives the new value after an angle is accepted.
 * onDone:        the person has finished (all angles, or stopping early).
 */
const FaceAngleCapture = ({ straightPhoto, value = {}, onChange, onDone }) => {
  const videoRef = useRef(null);
  const [baseline, setBaseline] = useState(null);
  const [baselineError, setBaselineError] = useState(null);
  const [cameraError, setCameraError] = useState(null);
  const [cameraReady, setCameraReady] = useState(false);
  const [current, setCurrent] = useState(() => firstMissing(value));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const checkedCacheRef = useRef({});
  // Live guide: { progress: 0..1 or null, text } from the latest live check
  const [live, setLive] = useState(null);
  const [autoOn, setAutoOn] = useState(true);

  // Measure any prefilled angle photos that came from stored DB records without check metadata
  useEffect(() => {
    let active = true;
    ANGLE_STEPS.forEach(({ key }) => {
      const entry = value[key];
      if (!entry?.image || entry.check) return;
      if (checkedCacheRef.current[key]?.image === entry.image) return;
      faceService.checkPhoto(entry.image)
        .then((check) => {
          if (!active) return;
          checkedCacheRef.current[key] = { image: entry.image, check };
        })
        .catch(() => {});
    });
    return () => {
      active = false;
    };
  }, [value]);

  // The straight photo is the reference for every angle
  useEffect(() => {
    let active = true;
    setBaseline(null);
    setBaselineError(null);
    if (!straightPhoto) return undefined;
    faceService.checkPhoto(straightPhoto)
      .then((check) => {
        if (!active) return;
        if (check.usable) setBaseline(check);
        else setBaselineError(`The main photo can't be used: ${check.message || 'no clear face.'} Take a new main photo first.`);
      })
      .catch(() => active && setBaselineError('Could not check the main photo. Try again in a moment.'));
    return () => {
      active = false;
    };
  }, [straightPhoto]);

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('This browser cannot use the camera.');
      return undefined;
    }
    let stream = null;
    let active = true;
    openCamera({
      video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    })
      .then((s) => {
        stream = s;
        if (!active) {
          stopCamera(s);
          return;
        }
        if (videoRef.current) {
          videoRef.current.srcObject = s;
          videoRef.current.play().catch(() => {});
        }
      })
      .catch(() => active && setCameraError('Camera not available. Allow camera access in the browser and try again.'));
    return () => {
      active = false;
      stopCamera(stream);
    };
  }, []);

  // Latest value and step for the live loop, which runs between renders
  const valueRef = useRef(value);
  valueRef.current = value;
  const currentRef = useRef(current);
  currentRef.current = current;
  const busyRef = useRef(false);
  const pauseUntilRef = useRef(0);

  /** The current camera frame on a canvas, as the camera sees it (the preview is mirrored). */
  const grabFrame = useCallback(() => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return null;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas;
  }, []);

  /** { [angleKey]: check } of the angles already taken, for judging `step` against its pair. */
  const takenFor = useCallback(async (step) => {
    const taken = {};
    for (const [k, v] of Object.entries(valueRef.current)) {
      if (!v) continue;
      if (v.check) {
        taken[k] = v.check;
      } else if (checkedCacheRef.current[k]?.image === v.image) {
        taken[k] = checkedCacheRef.current[k].check;
      } else if (k === step.pair && v.image) {
        try {
          const pairCheck = await faceService.checkPhoto(v.image);
          checkedCacheRef.current[k] = { image: v.image, check: pairCheck };
          taken[k] = pairCheck;
        } catch {
          taken[k] = null;
        }
      }
    }
    return taken;
  }, []);

  const accept = useCallback((step, canvas, check) => {
    // Saved with passport framing like the main photo; the pose measured on the full
    // frame is the same in the crop (the crop only removes the room around the person)
    const image = passportPhotoFromCanvas(canvas, check);
    const next = { ...valueRef.current, [step.key]: { image, check } };
    valueRef.current = next;
    onChange?.(next);
    const nextKey = firstMissing(next, ANGLE_STEPS.indexOf(step));
    currentRef.current = nextKey;
    setCurrent(nextKey);
    setLive(null);
    // Time to read the next instruction before the live check looks again
    pauseUntilRef.current = Date.now() + AUTO_PAUSE_MS;
    const nextStep = ANGLE_STEPS.find((s) => s.key === nextKey);
    setMessage({ type: 'ok', text: nextStep ? `${step.title}: done. Next: ${nextStep.title.toLowerCase()}.` : 'All angles added.' });
  }, [onChange]);

  const capture = useCallback(async () => {
    const step = ANGLE_STEPS.find((s) => s.key === current);
    const canvas = grabFrame();
    if (!step || !canvas) return;
    busyRef.current = true;
    setBusy(true);
    setMessage(null);
    try {
      const check = await faceService.checkPhoto(canvas.toDataURL('image/jpeg', 0.95));
      const taken = await takenFor(step);
      const verdict = judgeAngle(step, check, baseline, taken);
      if (!verdict.ok) {
        setMessage({ type: 'warn', text: verdict.message });
        return;
      }
      accept(step, canvas, check);
    } catch {
      setMessage({ type: 'warn', text: 'Could not check the photo. Try again.' });
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [current, baseline, grabFrame, takenFor, accept]);

  // Live check: measure the camera frame again and again (one request at a time; about one
  // to two seconds each on a CPU server), show how far the head has turned, and take the
  // photo as soon as the pose is right. The Capture button stays as a fallback.
  useEffect(() => {
    if (!autoOn || !cameraReady || !baseline || cameraError) {
      setLive(null);
      return undefined;
    }
    let stopped = false;
    let timer = null;
    const stillOn = (step) => !stopped && !busyRef.current && currentRef.current === step.key;
    const tick = async () => {
      const step = ANGLE_STEPS.find((s) => s.key === currentRef.current);
      if (!step || busyRef.current || document.hidden || Date.now() < pauseUntilRef.current) {
        schedule(300);
        return;
      }
      const canvas = grabFrame();
      if (!canvas) {
        schedule(300);
        return;
      }
      try {
        const check = await faceService.checkPhoto(canvas.toDataURL('image/jpeg', 0.92));
        if (!stillOn(step)) return schedule(100);
        const taken = await takenFor(step);
        if (!stillOn(step)) return schedule(100);
        const verdict = judgeAuto(step, check, baseline, taken);
        if (verdict.ok) {
          accept(step, canvas, check);
        } else {
          setLive({ progress: poseProgress(step, check, baseline, taken), text: verdict.message });
        }
        schedule(150);
      } catch {
        if (!stopped) setLive({ progress: null, text: 'Live check not available right now. Use Capture.' });
        schedule(3000);
      }
    };
    const schedule = (ms) => {
      if (!stopped) timer = setTimeout(tick, ms);
    };
    schedule(500);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [autoOn, cameraReady, baseline, cameraError, grabFrame, takenFor, accept]);

  const removeAngle = useCallback((key) => {
    const next = { ...value };
    delete next[key];
    onChange?.(next);
    setCurrent((prev) => prev || key);
    setMessage(null);
  }, [value, onChange]);

  const step = ANGLE_STEPS.find((s) => s.key === current);
  const StepIcon = step ? ICONS[step.key] : Check;
  const doneCount = ANGLE_STEPS.filter((s) => value[s.key]).length;
  const canCapture = !!step && !!baseline && cameraReady && !busy && !cameraError;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2" role="tablist" aria-label="Face angles">
        {ANGLE_STEPS.map((s) => {
          const Icon = ICONS[s.key];
          const done = !!value[s.key];
          const selected = s.key === current;
          return (
            <div key={s.key} className="relative">
              <button
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => { setCurrent(s.key); setMessage(null); }}
                title={done ? `${s.title}: done. Click to take it again.` : s.instruction}
                className={`flex w-full flex-col items-center gap-1 rounded-lg border p-1.5 text-[0.7857rem] font-semibold transition ${
                  selected ? 'border-brand-500 ring-2 ring-brand-200 text-brand-700' : done ? 'border-green-300 text-green-700' : 'border-ink-200 text-ink-500'
                }`}
              >
                {done ? (
                  <img src={toDataUrl(value[s.key].image)} alt={s.title} className="h-12 aspect-[7/9] rounded object-cover" />
                ) : (
                  <span className="flex h-12 aspect-[7/9] items-center justify-center rounded bg-ink-50"><Icon className="h-4 w-4" /></span>
                )}
                {s.title}
              </button>
              {done && (
                <>
                  <span className="pointer-events-none absolute -left-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-green-600 text-white">
                    <Check className="h-3 w-3" />
                  </span>
                  <button
                    type="button"
                    onClick={() => removeAngle(s.key)}
                    aria-label={`Remove ${s.title}`}
                    title={`Remove ${s.title}`}
                    className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-red-600 text-white hover:bg-red-700"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </>
              )}
            </div>
          );
        })}
      </div>

      {/* Portrait like the saved photo (passport framing); the camera frame is cropped to its centre */}
      <div className="relative mx-auto aspect-[7/9] w-full max-w-[22.8571rem] overflow-hidden rounded-lg bg-ink-900">
        <video
          ref={videoRef}
          playsInline
          muted
          onLoadedData={() => setCameraReady(true)}
          className="h-full w-full object-cover"
          style={{ transform: 'scaleX(-1)' }}
        />
        {/* Where to put the face */}
        <div className="pointer-events-none absolute left-1/2 top-[45%] h-[52%] aspect-[3/4] -translate-x-1/2 -translate-y-1/2 rounded-[50%] border-2 border-dashed border-white/70" />
        {step && (
          <div className="absolute inset-x-0 top-0 flex items-center justify-center gap-2 bg-black/55 px-3 py-2 text-sm font-semibold text-white">
            <StepIcon className="h-5 w-5" aria-hidden="true" />
            {step.instruction}
          </div>
        )}
        {step && autoOn && cameraReady && baseline && !cameraError && (
          <div className="absolute inset-x-0 bottom-0 bg-black/60 px-3 py-2 text-xs text-white" aria-live="polite">
            {live?.progress != null && (
              <div
                className="mb-1.5 h-1.5 w-full overflow-hidden rounded bg-white/25"
                role="progressbar"
                aria-label="How far the head has moved"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(live.progress * 100)}
              >
                <div
                  className={`h-full rounded transition-all duration-300 ${live.progress >= 1 ? 'bg-green-400' : 'bg-white'}`}
                  style={{ width: `${Math.round(live.progress * 100)}%` }}
                />
              </div>
            )}
            <p>{live?.text || 'Hold the pose. The photo is taken automatically.'}</p>
          </div>
        )}
        {(cameraError || !cameraReady) && (
          <div className="absolute inset-0 flex items-center justify-center p-4 text-center text-sm text-white/80">
            {cameraError || 'Starting camera…'}
          </div>
        )}
      </div>

      {baselineError && <p className="text-sm text-red-600">{baselineError}</p>}
      {!baseline && !baselineError && straightPhoto && (
        <p className="text-xs text-ink-500">Checking the main photo…</p>
      )}
      {message && (
        <p role="status" className={`text-sm ${message.type === 'ok' ? 'text-green-700' : 'text-amber-700'}`}>{message.text}</p>
      )}

      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <span className="text-xs text-ink-500">{doneCount} of {ANGLE_STEPS.length} angles</span>
          <label className="flex items-center gap-1.5 text-xs text-ink-600">
            <input type="checkbox" checked={autoOn} onChange={(e) => setAutoOn(e.target.checked)} />
            Take automatically
          </label>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={onDone} className="ah-btn ah-btn-secondary ah-btn-sm">
            Done
          </button>
          {step && (
            <button type="button" onClick={capture} disabled={!canCapture} className="ah-btn ah-btn-primary ah-btn-sm disabled:opacity-50">
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Camera className="h-4 w-4" />}
              {busy ? 'Checking…' : 'Capture'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default FaceAngleCapture;
