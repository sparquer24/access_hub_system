/**
 * Camera QR scanner. Uses the browser's BarcodeDetector where available
 * (Android, macOS, ChromeOS) and falls back to jsQR elsewhere (e.g. desktop
 * Chrome on Windows). Calls onResult(text) once per new code.
 */
import React, { useEffect, useRef, useState } from 'react';
import { CameraOff } from 'lucide-react';

const QrScanner = ({ onResult, paused = false }) => {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const lastRef = useRef({ text: '', at: 0 });
  const pausedRef = useRef(paused);
  const [error, setError] = useState('');

  pausedRef.current = paused;

  useEffect(() => {
    let stream;
    let frame;
    let stopped = false;
    let detector = null;
    let jsQR = null;

    const emit = (text) => {
      const now = Date.now();
      // The same code stays in view for a while: report it once per 3 s
      if (!text || (text === lastRef.current.text && now - lastRef.current.at < 3000)) return;
      lastRef.current = { text, at: now };
      onResult(text);
    };

    const tick = async () => {
      if (stopped) return;
      const video = videoRef.current;
      if (video && video.readyState >= 2 && !pausedRef.current) {
        try {
          if (detector) {
            const codes = await detector.detect(video);
            if (codes[0]?.rawValue) emit(codes[0].rawValue);
          } else if (jsQR) {
            const canvas = canvasRef.current;
            const w = video.videoWidth;
            const h = video.videoHeight;
            if (w && h) {
              const scale = Math.min(1, 640 / w);
              canvas.width = Math.round(w * scale);
              canvas.height = Math.round(h * scale);
              const ctx = canvas.getContext('2d', { willReadFrequently: true });
              ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
              const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
              const code = jsQR(img.data, img.width, img.height, { inversionAttempts: 'dontInvert' });
              if (code?.data) emit(code.data);
            }
          }
        } catch {
          // a frame that can't be read is simply skipped
        }
      }
      frame = window.setTimeout(() => requestAnimationFrame(tick), 150);
    };

    (async () => {
      try {
        if ('BarcodeDetector' in window) {
          const formats = await window.BarcodeDetector.getSupportedFormats?.();
          if (!formats || formats.includes('qr_code')) detector = new window.BarcodeDetector({ formats: ['qr_code'] });
        }
        if (!detector) jsQR = (await import('jsqr')).default;
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
        if (stopped) return;
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        tick();
      } catch (e) {
        setError(
          e?.name === 'NotAllowedError'
            ? 'Camera permission was refused. Allow the camera in your browser, or type the registration number.'
            : 'No camera available. Use a handheld scanner or type the registration number.',
        );
      }
    })();

    return () => {
      stopped = true;
      window.clearTimeout(frame);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) {
    return (
      <div className="flex aspect-[4/3] w-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-line-strong bg-surface-muted p-6 text-center text-sm text-fg-muted sm:aspect-video">
        <CameraOff className="h-6 w-6 text-fg-subtle" aria-hidden="true" />
        {error}
      </div>
    );
  }

  return (
    <div className="relative overflow-hidden rounded-xl bg-black">
      <video ref={videoRef} className="aspect-[4/3] w-full object-cover sm:aspect-video" muted playsInline />
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
        <div className="h-1/2 aspect-square rounded-2xl border-4 border-white/80 shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]" />
      </div>
      <canvas ref={canvasRef} className="hidden" />
    </div>
  );
};

export default QrScanner;
