import React, { memo, useEffect, useRef, useState } from 'react';
import { VideoOff, Loader2, Ban } from 'lucide-react';
import { camerasService } from '../../../services/organizationsService';

const SIZES = {
  sm: 'w-32 h-[5.1429rem]',
  lg: 'w-full aspect-video',
};

const placeholderFor = (connection) => {
  switch (connection) {
    case 'disabled':
      return { icon: Ban, text: 'Disabled' };
    case 'connecting':
      return { icon: Loader2, text: 'Connecting…', spin: true };
    case 'not_configured':
      return { icon: VideoOff, text: 'No stream URL' };
    default:
      return { icon: VideoOff, text: 'No signal' };
  }
};

/**
 * Latest thumbnail of one camera's own stream. Fetched only while the row is on screen
 * and only when the server reports a newer frame (previewTs), so a long camera list costs
 * nothing for rows that are scrolled away. Shows a placeholder when no frame is available.
 */
const CameraPreview = ({ cameraId, previewTs, connection, size = 'sm', onClick }) => {
  const ref = useRef(null);
  const urlRef = useRef(null);
  const [visible, setVisible] = useState(false);
  const [url, setUrl] = useState(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === 'undefined') {
      setVisible(true);
      return undefined;
    }
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { rootMargin: '100px' });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!previewTs) {
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
      setUrl(null);
      return undefined;
    }
    if (!visible) return undefined;
    const controller = new AbortController();
    camerasService
      .getPreview(cameraId, { signal: controller.signal })
      .then((blob) => {
        if (controller.signal.aborted) return;
        const next = blob ? URL.createObjectURL(blob) : null;
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = next;
        setUrl(next);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [cameraId, previewTs, visible]);

  useEffect(() => () => urlRef.current && URL.revokeObjectURL(urlRef.current), []);

  const live = connection === 'online';
  const placeholder = placeholderFor(connection);
  const Icon = placeholder.icon;

  return (
    <div
      ref={ref}
      onClick={onClick}
      className={`${SIZES[size]} relative overflow-hidden rounded-lg bg-ink-900/90 ring-1 ring-inset ring-ink-200 ${onClick ? 'cursor-pointer' : ''}`}
      title={live ? 'Latest frame from this camera' : placeholder.text}
    >
      {url ? (
        <>
          <img
            src={url}
            alt="Camera preview"
            className={`h-full w-full object-cover ${live ? '' : 'opacity-50 grayscale'}`}
            draggable={false}
          />
          {!live && (
            <span className="absolute bottom-1 left-1 rounded bg-black/60 px-1.5 py-0.5 text-[0.7143rem] font-semibold text-white">
              Last frame
            </span>
          )}
        </>
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1 text-ink-300">
          <Icon className={`h-4 w-4 ${placeholder.spin ? 'animate-spin' : ''}`} aria-hidden="true" />
          <span className="text-[0.7143rem] font-medium">{placeholder.text}</span>
        </div>
      )}
    </div>
  );
};

export default memo(CameraPreview);
