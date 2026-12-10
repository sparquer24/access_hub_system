import React, { useEffect, useState } from 'react';
import { Image } from 'antd';

/**
 * A camera snapshot (or any photo) shown as sharp as the picture allows.
 *
 * Camera snapshots are crops of a video frame, often only 150-300 px wide. Stretched
 * across a big box the browser can only add blur, so the image is enlarged to at most
 * `maxUpscale` times its own size and centred; a large image simply fills the box.
 *
 * fit:     'contain' shows the whole picture, 'cover' fills the box (cropping the edges).
 * preview: clicking opens the full-size viewer.
 * The parent sets the box: give it a width (and a height for 'cover').
 */
const SnapshotImage = ({ src, alt, fit = 'contain', maxUpscale = 2, preview = true, className = '' }) => {
  const [limit, setLimit] = useState(null);

  // The picture's own size. Measured on a separate image: antd's Image replaces the
  // onLoad handler of the <img> it renders with its own.
  useEffect(() => {
    setLimit(null);
    if (!src) return undefined;
    let current = true;
    const probe = new window.Image();
    probe.onload = () => {
      if (current && probe.naturalWidth && probe.naturalHeight) {
        setLimit({ maxWidth: probe.naturalWidth * maxUpscale, maxHeight: probe.naturalHeight * maxUpscale });
      }
    };
    probe.src = src;
    return () => {
      current = false;
    };
  }, [src, maxUpscale]);

  return (
    <Image
      src={src}
      alt={alt}
      preview={preview}
      width="100%"
      height="100%"
      rootClassName={`ah-snapshot ${className}`}
      style={{ objectFit: fit, ...limit }}
    />
  );
};

export default SnapshotImage;
