import React from 'react';
import { AlertTriangle, Loader2, RotateCcw, ScanFace } from 'lucide-react';

const FACE_STATUS = {
  enrolled: { label: 'Face registered', cls: 'bg-green-50 text-green-700 ring-green-200', Icon: ScanFace },
  processing: { label: 'Registering face…', cls: 'bg-amber-50 text-amber-700 ring-amber-200', Icon: Loader2, spin: true },
  failed: { label: 'Face not registered', cls: 'bg-red-50 text-red-700 ring-red-200', Icon: AlertTriangle },
  none: { label: 'No face photo yet', cls: 'bg-ink-50 text-ink-600 ring-ink-200', Icon: ScanFace },
};

/**
 * Shared face registration badge + retry action for employees and visitors.
 */
const FaceStatusBadge = ({ entity, onRetry, retrying = false }) => {
  if (!entity) return null;
  const key = entity.face_enrollment_status || (entity.has_face_registered ? 'enrolled' : 'none');
  const s = FACE_STATUS[key];
  if (!s) return null;

  const hasPhoto = Boolean(
    entity.photo_id || entity.photo_base64 || entity.image_base64 || entity.photo || entity.photo_url
  );
  // If vectors were wiped but a stored photo exists, clarify that face is not registered yet and offer retry.
  const effectiveLabel = key === 'none' && hasPhoto ? 'Face not registered' : s.label;
  const effectiveCls = key === 'none' && hasPhoto ? 'bg-ink-50 text-ink-700 ring-ink-200' : s.cls;
  const canRetry = Boolean(onRetry) && (key === 'failed' || (key === 'none' && hasPhoto));

  return (
    <div className="mt-1 flex flex-wrap items-center gap-2">
      <span
        className={`inline-flex items-center gap-1 whitespace-nowrap shrink-0 h-5 px-2 rounded-full text-[0.7857rem] font-semibold ring-1 ring-inset ${effectiveCls}`}
        title={entity.face_enrollment_error || effectiveLabel}
      >
        <s.Icon className={`w-3 h-3 ${s.spin ? 'animate-spin' : ''}`} aria-hidden="true" />
        {effectiveLabel}
      </span>
      {canRetry && (
        <button
          type="button"
          onClick={() => onRetry(entity)}
          disabled={retrying}
          className="inline-flex items-center gap-1 text-[0.7857rem] font-semibold text-brand-600 hover:text-brand-700 disabled:opacity-50"
        >
          <RotateCcw className="w-3 h-3" aria-hidden="true" /> Try again
        </button>
      )}
      {key === 'failed' && entity.face_enrollment_error && (
        <span className="basis-full text-[0.7857rem] text-red-600 leading-snug max-w-xs">
          We could not register this face. Try again, or upload a clearer photo looking straight at the camera.
        </span>
      )}
    </div>
  );
};

export default FaceStatusBadge;
